"""Compliant transcript endpoints (/api/v1/resources/{id}/transcripts, /transcripts/{id})."""

import uuid

from fastapi import APIRouter, Depends, Request
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.database import get_db
from app.dependencies import (
    check_auth_rate_limit,
    get_current_user,
    require_roles,
    verify_origin_allowed,
)
from app.models.resource import Resource, ResourceTranscript
from app.models.user import User
from app.schemas.coverage import (
    TranscriptOut,
    TranscriptSubmitRequest,
    TranscriptVerifyRequest,
)
from app.schemas.syllabus import BackgroundJobOut
from app.services import job_queue_service, transcript_service

router = APIRouter(tags=["transcripts"])


@router.get("/resources/{resource_id}/transcripts", response_model=list[TranscriptOut])
def list_resource_transcripts(
    resource_id: uuid.UUID,
    db: Session = Depends(get_db),  # noqa: B008
) -> list[TranscriptOut]:
    res = db.get(Resource, resource_id)
    if res is None or not res.is_active:
        raise AppError(code="NOT_FOUND", message="Resource not found.", status_code=404)
    rows = list(
        db.execute(
            select(ResourceTranscript)
            .where(ResourceTranscript.resource_id == resource_id)
            .order_by(desc(ResourceTranscript.created_at))
        )
        .scalars()
        .all()
    )
    return [TranscriptOut(**transcript_service.serialize_transcript(r)) for r in rows]


@router.post("/resources/{resource_id}/transcripts", response_model=TranscriptOut, status_code=201)
def submit_resource_transcript(
    resource_id: uuid.UUID,
    payload: TranscriptSubmitRequest,
    request: Request,
    actor: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> TranscriptOut:
    check_auth_rate_limit(request, bucket="transcript_submit")
    verify_origin_allowed(request)
    row = transcript_service.submit_transcript(
        db,
        resource_id=resource_id,
        actor=actor,
        source_type=payload.source_type,
        fmt=payload.format,
        language=payload.language,
        content=payload.content,
        license_note=payload.license_note,
    )
    return TranscriptOut(**transcript_service.serialize_transcript(row))


@router.post(
    "/resources/{resource_id}/transcripts/from-description",
    response_model=TranscriptOut,
    status_code=201,
)
def extract_description_chapters(
    resource_id: uuid.UUID,
    request: Request,
    actor: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> TranscriptOut:
    verify_origin_allowed(request)
    row = transcript_service.extract_chapters_from_resource_description(
        db, resource_id=resource_id, actor=actor
    )
    return TranscriptOut(**transcript_service.serialize_transcript(row))


@router.post("/transcripts/{transcript_id}/verify", response_model=TranscriptOut)
def verify_resource_transcript(
    transcript_id: uuid.UUID,
    payload: TranscriptVerifyRequest,
    request: Request,
    _actor: User = Depends(require_roles("contributor", "admin")),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> TranscriptOut:
    verify_origin_allowed(request)
    row = transcript_service.verify_transcript(
        db,
        transcript_id=transcript_id,
        verification_status=payload.verification_status,
        license_note=payload.license_note,
    )
    return TranscriptOut(**transcript_service.serialize_transcript(row))


@router.post("/transcripts/{transcript_id}/embed", response_model=BackgroundJobOut, status_code=202)
def enqueue_transcript_embedding(
    transcript_id: uuid.UUID,
    request: Request,
    actor: User = Depends(require_roles("contributor", "admin")),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> BackgroundJobOut:
    verify_origin_allowed(request)
    tx = db.get(ResourceTranscript, transcript_id)
    if tx is None:
        raise AppError(code="NOT_FOUND", message="Transcript not found.", status_code=404)
    if tx.verification_status == "rejected":
        raise AppError(
            code="TRANSCRIPT_REJECTED",
            message="Rejected transcripts cannot be embedded.",
            status_code=400,
        )
    job, _created = job_queue_service.enqueue_job(
        db,
        job_type="embed_entities",
        payload={"scope": "transcript", "transcript_id": str(tx.id)},
        requested_by_user_id=actor.id,
        dedup_key="transcript_id",
        dedup_value=str(tx.id),
    )
    db.commit()
    db.refresh(job)
    return BackgroundJobOut.model_validate(job)
