"""Secure syllabus PDF upload, AI extraction, draft review, and confirmation endpoints."""

import uuid

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.exceptions import AppError
from app.database import get_db
from app.dependencies import get_current_user, verify_origin_allowed
from app.models.syllabus_upload import SyllabusExtractionRun, SyllabusUpload
from app.models.user import User
from app.schemas.syllabus import (
    ConfirmUploadRequest,
    ConfirmUploadResponse,
    DraftUpdateRequest,
    ExtractionRunOut,
    SyllabusUploadDetailOut,
    SyllabusUploadOut,
    UploadAnalyzeResponse,
    UploadInitiateRequest,
    UploadInitiateResponse,
)
from app.services import syllabus_workflow_service
from app.workers.embedded import wake_worker

router = APIRouter(prefix="/syllabi", tags=["syllabi"])


@router.post("/uploads/initiate", response_model=UploadInitiateResponse, status_code=201)
def initiate_upload(
    payload: UploadInitiateRequest,
    request: Request,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> UploadInitiateResponse:
    verify_origin_allowed(request)
    result = syllabus_workflow_service.initiate_presigned_upload(
        db,
        user=user,
        original_filename=payload.original_filename,
        declared_mime_type=payload.declared_mime_type,
        file_size_bytes=payload.file_size_bytes,
        sha256_hash=payload.sha256_hash,
    )
    return UploadInitiateResponse(**result)


@router.post("/uploads/{upload_id}/complete", response_model=UploadAnalyzeResponse)
def complete_upload(
    upload_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> UploadAnalyzeResponse:
    verify_origin_allowed(request)
    upload, job, reused = syllabus_workflow_service.complete_presigned_upload(
        db, user=user, upload_id=upload_id
    )
    wake_worker()
    return UploadAnalyzeResponse(
        upload_id=upload.id,
        job_id=job.id,
        status=upload.status,
        reused_existing_job=reused,
    )


@router.post("/uploads", response_model=UploadAnalyzeResponse, status_code=201)
async def direct_upload(
    request: Request,
    file: UploadFile = File(...),  # noqa: B008
    upload_id: uuid.UUID | None = Form(default=None),  # noqa: B008
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> UploadAnalyzeResponse:
    verify_origin_allowed(request)
    settings = get_settings()
    # Read capped bytes (+1 byte sentinel to reject oversized payloads safely)
    file_bytes = await file.read(settings.max_pdf_upload_bytes + 1)
    if len(file_bytes) > settings.max_pdf_upload_bytes:
        raise AppError(
            code="INVALID_FILE_SIZE",
            message="PDF exceeds maximum allowed upload size.",
            status_code=400,
        )
    upload, job = syllabus_workflow_service.store_direct_pdf_upload(
        db,
        user=user,
        filename=file.filename or "syllabus.pdf",
        content_type=file.content_type or "application/pdf",
        file_bytes=file_bytes,
        existing_upload_id=upload_id,
    )
    wake_worker()
    return UploadAnalyzeResponse(
        upload_id=upload.id,
        job_id=job.id,
        status=upload.status,
        reused_existing_job=False,
    )


@router.get("/uploads", response_model=list[SyllabusUploadOut])
def list_uploads(
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> list[SyllabusUploadOut]:
    rows = syllabus_workflow_service.list_user_uploads(db, user=user)
    return [SyllabusUploadOut.model_validate(r) for r in rows]


@router.get("/uploads/{upload_id}", response_model=SyllabusUploadDetailOut)
def get_upload(
    upload_id: uuid.UUID,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> SyllabusUploadDetailOut:
    data = syllabus_workflow_service.get_upload_detail(db, user=user, upload_id=upload_id)
    return SyllabusUploadDetailOut(**data)


@router.post("/uploads/{upload_id}/analyze", response_model=UploadAnalyzeResponse)
def analyze_upload(
    upload_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> UploadAnalyzeResponse:
    verify_origin_allowed(request)
    upload, job, reused = syllabus_workflow_service.enqueue_reanalysis(
        db, user=user, upload_id=upload_id
    )
    wake_worker()
    return UploadAnalyzeResponse(
        upload_id=upload.id,
        job_id=job.id,
        status=upload.status,
        reused_existing_job=reused,
    )


@router.get("/uploads/{upload_id}/runs/{run_id}", response_model=ExtractionRunOut)
def get_extraction_run(
    upload_id: uuid.UUID,
    run_id: uuid.UUID,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> ExtractionRunOut:
    upload = db.get(SyllabusUpload, upload_id)
    if upload is None:
        raise AppError(code="NOT_FOUND", message="Upload not found.", status_code=404)
    if user.role != "admin" and upload.user_id != user.id:
        raise AppError(code="NOT_FOUND", message="Upload not found.", status_code=404)
    run = db.get(SyllabusExtractionRun, run_id)
    if run is None or run.syllabus_upload_id != upload.id:
        raise AppError(code="NOT_FOUND", message="Extraction run not found.", status_code=404)
    return ExtractionRunOut.model_validate(run)


@router.patch("/uploads/{upload_id}/draft", response_model=ExtractionRunOut)
def update_draft(
    upload_id: uuid.UUID,
    payload: DraftUpdateRequest,
    request: Request,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> ExtractionRunOut:
    verify_origin_allowed(request)
    run = syllabus_workflow_service.save_draft_edits(
        db, user=user, upload_id=upload_id, payload=payload.payload
    )
    return ExtractionRunOut.model_validate(run)


@router.post("/uploads/{upload_id}/confirm", response_model=ConfirmUploadResponse)
def confirm_upload(
    upload_id: uuid.UUID,
    payload: ConfirmUploadRequest,
    request: Request,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> ConfirmUploadResponse:
    verify_origin_allowed(request)
    result = syllabus_workflow_service.confirm_upload_to_syllabus_version(
        db,
        user=user,
        upload_id=upload_id,
        version_label=payload.version_label,
        effective_year=payload.effective_year,
        academic_regulation_id=payload.academic_regulation_id,
        visibility=payload.visibility,
        confirmed_payload=payload.confirmed_payload,
    )
    return ConfirmUploadResponse(**result)


@router.delete("/uploads/{upload_id}", status_code=204)
def delete_upload(
    upload_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> None:
    verify_origin_allowed(request)
    syllabus_workflow_service.delete_draft_upload(db, user=user, upload_id=upload_id)
