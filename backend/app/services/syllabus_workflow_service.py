"""Syllabus upload, background extraction workflow, draft editing, and promotion service."""

import hashlib
import tempfile
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.exceptions import AppError
from app.core.pdf_security import validate_declared_upload, verify_pdf_file
from app.models.academic import (
    AcademicRegulation,
    Semester,
    Subject,
    Subtopic,
    SyllabusTextbook,
    SyllabusVersion,
    Topic,
    Unit,
)
from app.models.ops import BackgroundJob
from app.models.syllabus_upload import SyllabusExtractionRun, SyllabusUpload
from app.models.user import User
from app.schemas.ai_outputs import ExtractedSyllabusPayload
from app.services import job_queue_service, storage_service
from app.services.ai.syllabus_extraction_service import (
    EXTRACTOR_VERSION,
    PROMPT_VERSION,
    extract_structured_syllabus,
    extract_text_from_pdf,
)
from app.services.ai.syllabus_validation_service import (
    normalize_label,
    validate_extracted_syllabus,
)


def _assert_upload_access(upload: SyllabusUpload, user: User) -> None:
    if user.role == "admin":
        return
    if upload.user_id != user.id:
        raise AppError(code="NOT_FOUND", message="Syllabus upload not found.", status_code=404)


def _enforce_daily_upload_limit(db: Session, user: User) -> None:
    if user.role == "admin":
        return
    settings = get_settings()
    cutoff = datetime.now(UTC) - timedelta(hours=24)
    count = db.execute(
        select(func.count(SyllabusUpload.id)).where(
            SyllabusUpload.user_id == user.id,
            SyllabusUpload.created_at >= cutoff,
        )
    ).scalar_one()
    if count >= settings.upload_daily_limit_per_user:
        raise AppError(
            code="UPLOAD_QUOTA_EXCEEDED",
            message=(
                f"Daily upload limit ({settings.upload_daily_limit_per_user}) reached. "
                "Please try again tomorrow."
            ),
            status_code=429,
        )


def initiate_presigned_upload(
    db: Session,
    *,
    user: User,
    original_filename: str,
    declared_mime_type: str,
    file_size_bytes: int,
    sha256_hash: str | None = None,
) -> dict[str, Any]:
    _enforce_daily_upload_limit(db, user)
    safe_name, normalized_mime = validate_declared_upload(
        filename=original_filename,
        declared_mime=declared_mime_type,
        file_size_bytes=file_size_bytes,
    )
    settings = get_settings()
    upload_id = uuid.uuid4()
    storage_key = f"syllabi/{user.id}/{upload_id}.pdf"
    storage_mode = storage_service.get_storage_mode()

    presigned_url = None
    required_headers: dict[str, str] = {}
    if storage_mode == "r2":
        presigned_url, required_headers = storage_service.create_presigned_put_url(
            storage_key=storage_key,
            content_type=normalized_mime,
            content_length=file_size_bytes,
        )

    upload = SyllabusUpload(
        id=upload_id,
        user_id=user.id,
        object_storage_key=storage_key,
        original_filename=safe_name,
        declared_mime_type=normalized_mime,
        file_size_bytes=file_size_bytes,
        sha256_hash=sha256_hash,
        status="awaiting_upload",
    )
    db.add(upload)
    db.commit()

    return {
        "upload_id": upload.id,
        "storage_mode": storage_mode,
        "presigned_put_url": presigned_url,
        "required_headers": required_headers,
        "object_storage_key": storage_key,
        "expires_in_seconds": settings.presigned_url_expire_seconds,
    }


def complete_presigned_upload(
    db: Session, *, user: User, upload_id: uuid.UUID
) -> tuple[SyllabusUpload, BackgroundJob, bool]:
    upload = db.get(SyllabusUpload, upload_id)
    if upload is None:
        raise AppError(code="NOT_FOUND", message="Syllabus upload not found.", status_code=404)
    _assert_upload_access(upload, user)

    if upload.status not in {"awaiting_upload", "uploaded", "failed"}:
        raise AppError(
            code="INVALID_UPLOAD_STATE",
            message=f"Upload cannot be completed from status '{upload.status}'.",
            status_code=409,
        )

    if not storage_service.object_exists(upload.object_storage_key):
        raise AppError(
            code="UPLOAD_OBJECT_MISSING",
            message="No file found in storage for this upload. Please complete the upload first.",
            status_code=400,
        )

    upload.status = "queued"
    upload.error_code = None
    upload.error_message = None
    job, created = job_queue_service.enqueue_job(
        db,
        job_type="verify_and_extract_syllabus",
        payload={"upload_id": str(upload.id)},
        requested_by_user_id=user.id,
        dedup_key="upload_id",
        dedup_value=str(upload.id),
    )
    db.commit()
    db.refresh(upload)
    return upload, job, not created


def store_direct_pdf_upload(
    db: Session,
    *,
    user: User,
    filename: str,
    content_type: str,
    file_bytes: bytes,
    existing_upload_id: uuid.UUID | None = None,
) -> tuple[SyllabusUpload, BackgroundJob]:
    """Store & security-verify multipart PDF upload and enqueue extraction job.

    When `existing_upload_id` is supplied (e.g. local_dev fallback after `/uploads/initiate`),
    the existing `awaiting_upload` row is reused so one logical upload yields one DB record.
    """
    existing_upload: SyllabusUpload | None = None
    if existing_upload_id is not None:
        existing_upload = db.get(SyllabusUpload, existing_upload_id)
        if existing_upload is None:
            raise AppError(code="NOT_FOUND", message="Syllabus upload not found.", status_code=404)
        _assert_upload_access(existing_upload, user)
        if existing_upload.status != "awaiting_upload":
            raise AppError(
                code="INVALID_UPLOAD_STATE",
                message=f"Upload cannot accept file from status '{existing_upload.status}'.",
                status_code=409,
            )
    else:
        _enforce_daily_upload_limit(db, user)

    safe_name, normalized_mime = validate_declared_upload(
        filename=filename,
        declared_mime=content_type or "application/pdf",
        file_size_bytes=len(file_bytes),
    )

    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
        tmp.write(file_bytes)
        tmp_path = Path(tmp.name)

    try:
        verified = verify_pdf_file(tmp_path)
        if existing_upload is not None:
            upload_id = existing_upload.id
            storage_key = existing_upload.object_storage_key
        else:
            upload_id = uuid.uuid4()
            storage_key = f"syllabi/{user.id}/{upload_id}.pdf"
        storage_service.put_file(
            storage_key=storage_key, local_file=tmp_path, content_type="application/pdf"
        )
    finally:
        if tmp_path.exists():
            tmp_path.unlink()

    if existing_upload is not None:
        upload = existing_upload
        upload.original_filename = safe_name
        upload.declared_mime_type = normalized_mime
        upload.verified_mime_type = verified.verified_mime_type
        upload.file_size_bytes = verified.file_size_bytes
        upload.sha256_hash = verified.sha256_hash
        upload.page_count = verified.page_count
        upload.status = "queued"
        upload.error_code = None
        upload.error_message = None
    else:
        upload = SyllabusUpload(
            id=upload_id,
            user_id=user.id,
            object_storage_key=storage_key,
            original_filename=safe_name,
            declared_mime_type=normalized_mime,
            verified_mime_type=verified.verified_mime_type,
            file_size_bytes=verified.file_size_bytes,
            sha256_hash=verified.sha256_hash,
            page_count=verified.page_count,
            status="queued",
        )
        db.add(upload)
    db.flush()

    job, _ = job_queue_service.enqueue_job(
        db,
        job_type="verify_and_extract_syllabus",
        payload={"upload_id": str(upload.id)},
        requested_by_user_id=user.id,
        dedup_key="upload_id",
        dedup_value=str(upload.id),
    )
    db.commit()
    db.refresh(upload)
    return upload, job


def enqueue_reanalysis(
    db: Session, *, user: User, upload_id: uuid.UUID
) -> tuple[SyllabusUpload, BackgroundJob, bool]:
    upload = db.get(SyllabusUpload, upload_id)
    if upload is None:
        raise AppError(code="NOT_FOUND", message="Syllabus upload not found.", status_code=404)
    _assert_upload_access(upload, user)

    if upload.status == "confirmed":
        raise AppError(
            code="ALREADY_CONFIRMED",
            message="This upload has already been confirmed into a syllabus version.",
            status_code=409,
        )
    if upload.status == "awaiting_upload":
        raise AppError(
            code="UPLOAD_INCOMPLETE",
            message="Please finish uploading the PDF before starting analysis.",
            status_code=409,
        )

    job, created = job_queue_service.enqueue_job(
        db,
        job_type="verify_and_extract_syllabus",
        payload={"upload_id": str(upload.id)},
        requested_by_user_id=user.id,
        dedup_key="upload_id",
        dedup_value=str(upload.id),
    )
    upload.status = "queued"
    upload.error_code = None
    upload.error_message = None
    db.commit()
    db.refresh(upload)
    return upload, job, not created


def execute_extraction_job(db: Session, *, job: BackgroundJob) -> None:
    """Worker handler: security-check PDF, run PyMuPDF/OCR, call Gemini, validate, save run."""
    upload_id_raw = job.payload_json.get("upload_id")
    if not upload_id_raw:
        raise AppError(code="INVALID_JOB_PAYLOAD", message="Missing upload_id.", status_code=400)

    upload = db.get(SyllabusUpload, uuid.UUID(str(upload_id_raw)))
    if upload is None:
        raise AppError(code="NOT_FOUND", message="Upload no longer exists.", status_code=404)

    next_run_number = (
        db.execute(
            select(func.coalesce(func.max(SyllabusExtractionRun.run_number), 0)).where(
                SyllabusExtractionRun.syllabus_upload_id == upload.id
            )
        ).scalar_one()
        + 1
    )
    run = SyllabusExtractionRun(
        syllabus_upload_id=upload.id,
        run_number=int(next_run_number),
        extractor_version=EXTRACTOR_VERSION,
        prompt_version=PROMPT_VERSION,
        status="failed",
        started_at=datetime.now(UTC),
    )
    db.add(run)
    upload.status = "extracting"
    upload.error_code = None
    upload.error_message = None
    db.commit()
    db.refresh(run)

    tmp_path: Path | None = None
    tmp_text_path: Path | None = None
    try:
        job_queue_service.update_job_progress(db, job_id=job.id, progress_percent=10)

        # Reuse previously extracted text on re-analysis when a non-empty text dump already exists.
        reused_full_text: str | None = None
        if upload.raw_extracted_text_key and upload.verified_mime_type == "application/pdf":
            try:
                if storage_service.object_exists(upload.raw_extracted_text_key):
                    with tempfile.NamedTemporaryFile(suffix=".txt", delete=False) as tf:
                        tmp_text_path = Path(tf.name)
                    storage_service.download_to_file(
                        storage_key=upload.raw_extracted_text_key, dest_path=tmp_text_path
                    )
                    decoded = tmp_text_path.read_text(encoding="utf-8", errors="replace")
                    if decoded.strip():
                        reused_full_text = decoded
            except Exception:  # noqa: BLE001
                reused_full_text = None

        doc_text = None
        if reused_full_text is not None:
            full_text = reused_full_text
            job_queue_service.update_job_progress(db, job_id=job.id, progress_percent=50)
        else:
            with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
                tmp_path = Path(tmp.name)
            storage_service.download_to_file(
                storage_key=upload.object_storage_key, dest_path=tmp_path
            )

            # Skip redundant deep PDF verification when upload already verified this exact SHA-256.
            file_sha256 = hashlib.sha256(tmp_path.read_bytes()).hexdigest()
            already_verified = (
                upload.verified_mime_type == "application/pdf"
                and upload.sha256_hash
                and upload.sha256_hash == file_sha256
                and upload.page_count
            )
            if not already_verified:
                verified = verify_pdf_file(tmp_path)
                upload.verified_mime_type = verified.verified_mime_type
                upload.file_size_bytes = verified.file_size_bytes
                upload.sha256_hash = verified.sha256_hash
                upload.page_count = verified.page_count
                db.commit()

            job_queue_service.update_job_progress(db, job_id=job.id, progress_percent=25)
            upload.status = "ocr_running"
            db.commit()

            doc_text = extract_text_from_pdf(tmp_path)
            upload.used_ocr = doc_text.used_ocr
            upload.detected_language = doc_text.detected_language
            raw_text_key = f"syllabi-text/{upload.id}/run-{run.run_number}.txt"
            storage_service.put_bytes(
                storage_key=raw_text_key,
                data=doc_text.full_text.encode("utf-8"),
                content_type="text/plain; charset=utf-8",
            )
            upload.raw_extracted_text_key = raw_text_key
            run.ocr_engine_used = doc_text.ocr_engine_used
            db.commit()
            full_text = doc_text.full_text

        if not full_text.strip():
            raise AppError(
                code="EMPTY_DOCUMENT_TEXT",
                message="No readable text could be extracted from this PDF even with OCR.",
                status_code=422,
            )

        job_queue_service.update_job_progress(db, job_id=job.id, progress_percent=60)
        upload.status = "analyzing"
        db.commit()

        extracted, usage = extract_structured_syllabus(db, raw_text=full_text)
        report = validate_extracted_syllabus(extracted)

        merged_usage = dict(usage)
        if reused_full_text is not None:
            merged_usage["reused_extracted_text"] = True
        if doc_text is not None:
            if doc_text.ocr_failed_pages:
                merged_usage["ocr_failed_pages"] = list(doc_text.ocr_failed_pages)
            if doc_text.empty_pages:
                merged_usage["empty_pages"] = list(doc_text.empty_pages)
            if doc_text.warnings:
                merged_usage["text_warnings"] = list(doc_text.warnings)

        extra_issues: list[dict[str, Any]] = []
        if doc_text is not None:
            for warn_msg in doc_text.warnings:
                extra_issues.append(
                    {
                        "severity": "warning",
                        "code": "PDF_TEXT_WARNING",
                        "message": warn_msg,
                        "path": "document",
                    }
                )
        if usage.get("partial_extraction"):
            for fc in usage.get("failed_chunks", []):
                extra_issues.append(
                    {
                        "severity": "error",
                        "code": "PARTIAL_CHUNK_FAILURE",
                        "message": (
                            f"Pages {fc['page_start']}-{fc['page_end']} could not be extracted "
                            f"({fc['error_code']}). Please review carefully and add any missing "
                            "subjects or topics before confirming."
                        ),
                        "path": f"pages.{fc['page_start']}-{fc['page_end']}",
                    }
                )

        run.llm_model = str(usage.get("model", ""))
        run.token_usage_json = merged_usage
        run.raw_json_output = extracted.model_dump(mode="json")
        run.validated_json_output = report.validated_payload.model_dump(mode="json")
        run.duplicate_warnings_json = report.duplicate_warnings
        run.validation_issues_json = (
            report.validation_issues
            + extra_issues
            + [
                {
                    "severity": "info",
                    "code": "LOW_CONFIDENCE_ITEM",
                    "message": f"Low confidence ({item['confidence']:.2f}): {item['label']}",
                    "path": item["kind"],
                }
                for item in report.low_confidence_items
            ]
        )
        has_incomplete = bool(usage.get("partial_extraction")) or bool(
            doc_text.ocr_failed_pages if doc_text is not None else False
        )
        run.status = "partial" if has_incomplete else report.status
        run.completed_at = datetime.now(UTC)

        upload.latest_run_id = run.id
        upload.status = "needs_review"
        db.commit()
    except AppError as exc:
        run.status = "failed"
        run.error_details = f"{exc.code}: {exc.message}"
        run.completed_at = datetime.now(UTC)
        upload.latest_run_id = run.id
        upload.status = "failed"
        upload.error_code = exc.code
        upload.error_message = exc.message
        db.commit()
        raise
    except Exception as exc:
        run.status = "failed"
        run.error_details = str(exc)[:1500]
        run.completed_at = datetime.now(UTC)
        upload.latest_run_id = run.id
        upload.status = "failed"
        upload.error_code = "EXTRACTION_ERROR"
        upload.error_message = "An unexpected error occurred during syllabus analysis."
        db.commit()
        raise
    finally:
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink()
        if tmp_text_path is not None and tmp_text_path.exists():
            tmp_text_path.unlink()


def list_user_uploads(db: Session, *, user: User) -> list[SyllabusUpload]:
    stmt = select(SyllabusUpload)
    if user.role != "admin":
        stmt = stmt.where(SyllabusUpload.user_id == user.id)
    return list(db.execute(stmt.order_by(SyllabusUpload.created_at.desc())).scalars().all())


def get_upload_detail(db: Session, *, user: User, upload_id: uuid.UUID) -> dict[str, Any]:
    upload = db.get(SyllabusUpload, upload_id)
    if upload is None:
        raise AppError(code="NOT_FOUND", message="Syllabus upload not found.", status_code=404)
    _assert_upload_access(upload, user)

    runs = list(
        db.execute(
            select(SyllabusExtractionRun)
            .where(SyllabusExtractionRun.syllabus_upload_id == upload.id)
            .order_by(SyllabusExtractionRun.run_number.desc())
        )
        .scalars()
        .all()
    )
    active_job_row = (
        db.execute(
            select(BackgroundJob)
            .where(
                BackgroundJob.job_type == "verify_and_extract_syllabus",
                BackgroundJob.payload_json["upload_id"].astext == str(upload.id),
            )
            .order_by(BackgroundJob.created_at.desc())
            .limit(1)
        )
        .scalars()
        .first()
    )
    active_job = (
        {
            "id": str(active_job_row.id),
            "status": active_job_row.status,
            "progress_percent": active_job_row.progress_percent,
            "attempts": active_job_row.attempts,
            "max_attempts": active_job_row.max_attempts,
            "last_error": active_job_row.last_error,
        }
        if active_job_row is not None
        else None
    )

    signed_url = storage_service.create_presigned_get_url(
        storage_key=upload.object_storage_key,
        download_filename=upload.original_filename,
    )
    return {
        "id": upload.id,
        "user_id": upload.user_id,
        "target_syllabus_version_id": upload.target_syllabus_version_id,
        "latest_run_id": upload.latest_run_id,
        "original_filename": upload.original_filename,
        "declared_mime_type": upload.declared_mime_type,
        "verified_mime_type": upload.verified_mime_type,
        "file_size_bytes": upload.file_size_bytes,
        "sha256_hash": upload.sha256_hash,
        "page_count": upload.page_count,
        "detected_language": upload.detected_language,
        "used_ocr": upload.used_ocr,
        "status": upload.status,
        "error_code": upload.error_code,
        "error_message": upload.error_message,
        "user_confirmed_at": upload.user_confirmed_at,
        "created_at": upload.created_at,
        "updated_at": upload.updated_at,
        "signed_download_url": signed_url,
        "storage_mode": storage_service.get_storage_mode(),
        "runs": runs,
        "active_job": active_job,
    }


def save_draft_edits(
    db: Session,
    *,
    user: User,
    upload_id: uuid.UUID,
    payload: ExtractedSyllabusPayload,
) -> SyllabusExtractionRun:
    upload = db.get(SyllabusUpload, upload_id)
    if upload is None:
        raise AppError(code="NOT_FOUND", message="Syllabus upload not found.", status_code=404)
    _assert_upload_access(upload, user)
    if upload.status == "confirmed":
        raise AppError(
            code="ALREADY_CONFIRMED",
            message="Confirmed uploads cannot be edited. Clone a new syllabus revision instead.",
            status_code=409,
        )
    if upload.latest_run_id is None:
        raise AppError(
            code="NO_EXTRACTION_RUN",
            message="No extraction run exists yet to save edits against.",
            status_code=400,
        )
    run = db.get(SyllabusExtractionRun, upload.latest_run_id)
    if run is None:
        raise AppError(
            code="NOT_FOUND", message="Latest extraction run not found.", status_code=404
        )

    report = validate_extracted_syllabus(payload)
    # Preserve run.raw_json_output untouched so original AI output stays auditable!
    # Also preserve source PDF/chunk warnings so incomplete-extraction notices stay visible.
    preserved_source_issues = [
        item
        for item in (run.validation_issues_json or [])
        if isinstance(item, dict)
        and item.get("code") in {"PDF_TEXT_WARNING", "PARTIAL_CHUNK_FAILURE"}
    ]
    run.validated_json_output = report.validated_payload.model_dump(mode="json")
    run.duplicate_warnings_json = report.duplicate_warnings
    run.validation_issues_json = report.validation_issues + preserved_source_issues
    upload.status = "needs_review"
    db.commit()
    db.refresh(run)
    return run


def confirm_upload_to_syllabus_version(
    db: Session,
    *,
    user: User,
    upload_id: uuid.UUID,
    version_label: str,
    effective_year: int | None,
    academic_regulation_id: uuid.UUID | None,
    visibility: str,
    confirmed_payload: ExtractedSyllabusPayload | None = None,
) -> dict[str, Any]:
    """Transactionally promote human-reviewed syllabus into a versioned hierarchy."""
    upload = db.get(SyllabusUpload, upload_id)
    if upload is None:
        raise AppError(code="NOT_FOUND", message="Syllabus upload not found.", status_code=404)
    _assert_upload_access(upload, user)

    if upload.status == "confirmed":
        raise AppError(
            code="ALREADY_CONFIRMED",
            message="This upload has already been confirmed.",
            status_code=409,
        )

    if confirmed_payload is not None:
        payload = confirmed_payload
    else:
        if upload.latest_run_id is None:
            raise AppError(
                code="NO_EXTRACTION_RUN",
                message="Run syllabus analysis or provide structured payload before confirming.",
                status_code=400,
            )
        run = db.get(SyllabusExtractionRun, upload.latest_run_id)
        if run is None or not run.validated_json_output:
            raise AppError(
                code="NO_VALIDATED_DATA",
                message="No validated syllabus draft is available to confirm.",
                status_code=400,
            )
        payload = ExtractedSyllabusPayload.model_validate(run.validated_json_output)

    report = validate_extracted_syllabus(payload)
    if report.summary["subjects"] == 0:
        raise AppError(
            code="EMPTY_SYLLABUS",
            message="Cannot confirm a syllabus with zero subjects.",
            status_code=400,
        )

    if academic_regulation_id is not None:
        reg = db.get(AcademicRegulation, academic_regulation_id)
        if reg is None:
            raise AppError(
                code="NOT_FOUND", message="Academic regulation not found.", status_code=404
            )

    sv = SyllabusVersion(
        academic_regulation_id=academic_regulation_id,
        owner_user_id=user.id,
        visibility=visibility,  # private_user or community_pending (admin must approve public!)
        version_label=version_label,
        effective_year=effective_year,
        source_upload_id=upload.id,
        approval_status="draft" if visibility == "private_user" else "pending_review",
    )
    db.add(sv)
    db.flush()

    counts = {
        "semesters": 0,
        "subjects": 0,
        "units": 0,
        "topics": 0,
        "subtopics": 0,
        "textbooks": 0,
    }
    seen_sem_nums: set[int] = set()
    for sem_data in payload.semesters:
        if sem_data.semester_number in seen_sem_nums:
            continue
        seen_sem_nums.add(sem_data.semester_number)
        sem = Semester(
            syllabus_version_id=sv.id,
            semester_number=sem_data.semester_number,
            label=sem_data.label,
            display_order=sem_data.semester_number,
        )
        db.add(sem)
        db.flush()
        counts["semesters"] += 1

        seen_codes: set[str] = set()
        for subj_data in sem_data.subjects:
            code_key = subj_data.code.strip().lower()
            if code_key in seen_codes:
                continue
            seen_codes.add(code_key)
            subj = Subject(
                semester_id=sem.id,
                code=subj_data.code.strip(),
                title=subj_data.title.strip(),
                credits=Decimal(str(subj_data.credits)),
                subject_type=subj_data.subject_type,
                description=subj_data.description,
            )
            db.add(subj)
            db.flush()
            counts["subjects"] += 1

            for tb in subj_data.textbooks:
                db.add(
                    SyllabusTextbook(
                        subject_id=subj.id,
                        raw_citation_text=tb.raw_citation_text,
                        extracted_title=tb.extracted_title,
                        extracted_author=tb.extracted_author,
                        extracted_publisher=tb.extracted_publisher,
                        extracted_edition=tb.extracted_edition,
                        book_role=tb.book_role,
                        relevant_chapters_text=tb.relevant_chapters_text,
                        is_chapter_mapping_verified=False,  # human must verify chapters
                        extraction_confidence=Decimal(str(round(tb.confidence, 3))),
                        source_page_number=tb.source_page_number,
                    )
                )
                counts["textbooks"] += 1

            seen_unit_nums: set[int] = set()
            for unit_data in subj_data.units:
                if unit_data.unit_number in seen_unit_nums:
                    continue
                seen_unit_nums.add(unit_data.unit_number)
                unit = Unit(
                    subject_id=subj.id,
                    unit_number=unit_data.unit_number,
                    title=unit_data.title.strip(),
                    summary=unit_data.summary,
                    recommended_hours=(
                        Decimal(str(unit_data.recommended_hours))
                        if unit_data.recommended_hours is not None
                        else None
                    ),
                    display_order=unit_data.unit_number,
                )
                db.add(unit)
                db.flush()
                counts["units"] += 1

                for idx, t_data in enumerate(unit_data.topics):
                    topic = Topic(
                        unit_id=unit.id,
                        title=t_data.title.strip(),
                        canonical_title=normalize_label(t_data.title),
                        description=t_data.description,
                        difficulty_level=t_data.difficulty_level,
                        estimated_minutes=t_data.estimated_minutes,
                        display_order=idx,
                        keywords_json=t_data.keywords or None,
                        # Structure confirmed by student; admin approval sets official verification
                        is_verified_structure=False,
                    )
                    db.add(topic)
                    db.flush()
                    counts["topics"] += 1

                    for s_idx, st_data in enumerate(t_data.subtopics):
                        db.add(
                            Subtopic(
                                topic_id=topic.id,
                                title=st_data.title.strip(),
                                canonical_title=normalize_label(st_data.title),
                                description=st_data.description,
                                display_order=s_idx,
                            )
                        )
                        counts["subtopics"] += 1

    upload.target_syllabus_version_id = sv.id
    upload.status = "confirmed"
    upload.user_confirmed_at = datetime.now(UTC)
    db.commit()

    return {
        "upload_id": upload.id,
        "syllabus_version_id": sv.id,
        "visibility": sv.visibility,
        "approval_status": sv.approval_status,
        "counts": counts,
    }


def delete_draft_upload(db: Session, *, user: User, upload_id: uuid.UUID) -> None:
    upload = db.get(SyllabusUpload, upload_id)
    if upload is None:
        raise AppError(code="NOT_FOUND", message="Syllabus upload not found.", status_code=404)
    _assert_upload_access(upload, user)
    if upload.status == "confirmed":
        raise AppError(
            code="CANNOT_DELETE_CONFIRMED",
            message="Confirmed syllabus uploads cannot be deleted.",
            status_code=409,
        )
    pdf_key = upload.object_storage_key
    txt_key = upload.raw_extracted_text_key
    db.delete(upload)
    db.commit()
    storage_service.delete_object(pdf_key)
    if txt_key:
        storage_service.delete_object(txt_key)
