"""Background job handler registry."""

import uuid

from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.models.ops import BackgroundJob
from app.models.resource import ResourceTranscript
from app.models.user import User
from app.services import playlist_service, syllabus_workflow_service
from app.services.ai import coverage_analysis_service, embedding_service

_NON_RETRYABLE_CODES = {
    "INVALID_FILE_TYPE",
    "INVALID_FILE_SIZE",
    "INVALID_PDF_SIGNATURE",
    "UNSAFE_PDF_CONTENT",
    "CORRUPTED_PDF",
    "ENCRYPTED_PDF",
    "INVALID_PAGE_COUNT",
    "PDF_PAGE_TOO_LARGE",
    "EMPTY_DOCUMENT_TEXT",
    "GEMINI_NOT_CONFIGURED",
    "EMBEDDING_PROFILE_CONFIG_MISMATCH",
    "EMBEDDING_DIMENSION_MISMATCH",
    "EMBEDDING_ZERO_NORM",
    "EMBEDDING_NORM_INVALID",
    "UPLOAD_OBJECT_MISSING",
    "STORAGE_OBJECT_MISSING",
    "NOT_FOUND",
    "INVALID_JOB_PAYLOAD",
    "TARGET_REQUIRED",
}


def dispatch_job(db: Session, job: BackgroundJob) -> tuple[bool, str | None]:
    """Execute claimed job. Returns (succeeded, error_message_if_failed)."""
    if job.job_type == "verify_and_extract_syllabus":
        syllabus_workflow_service.execute_extraction_job(db, job=job)
        return True, None

    if job.job_type == "sync_playlist":
        payload = job.payload_json or {}
        raw_actor = payload.get("actor_id") or (
            str(job.requested_by_user_id) if job.requested_by_user_id else None
        )
        actor = db.get(User, uuid.UUID(str(raw_actor))) if raw_actor else None
        if actor is None:
            raise AppError(
                code="INVALID_JOB_PAYLOAD",
                message="sync_playlist job missing valid actor_id.",
                status_code=400,
            )
        raw_pid = payload.get("playlist_resource_id")
        playlist_service.sync_playlist_from_youtube(
            db,
            actor=actor,
            playlist_resource_id=uuid.UUID(str(raw_pid)) if raw_pid else None,
            playlist_url=payload.get("playlist_url"),
            max_pages=int(payload.get("max_pages", 3)),
        )
        return True, None

    if job.job_type == "embed_entities":
        payload = job.payload_json or {}
        scope = payload.get("scope")
        if scope == "transcript":
            raw_tid = payload.get("transcript_id")
            if not raw_tid:
                raise AppError(
                    code="INVALID_JOB_PAYLOAD",
                    message="embed_entities transcript job missing transcript_id.",
                    status_code=400,
                )
            tx = db.get(ResourceTranscript, uuid.UUID(str(raw_tid)))
            if tx is None:
                raise AppError(code="NOT_FOUND", message="Transcript not found.", status_code=404)
            embedding_service.embed_transcript_chunks(db, transcript=tx)
            return True, None
        if scope == "subject":
            raw_sid = payload.get("subject_id")
            if not raw_sid:
                raise AppError(
                    code="INVALID_JOB_PAYLOAD",
                    message="embed_entities subject job missing subject_id.",
                    status_code=400,
                )
            embedding_service.embed_subject_entities(db, subject_id=uuid.UUID(str(raw_sid)))
            return True, None
        raise AppError(
            code="INVALID_JOB_PAYLOAD",
            message=f"Unsupported embed_entities scope '{scope}'.",
            status_code=400,
        )

    if job.job_type == "analyze_coverage":
        payload = job.payload_json or {}
        raw_sid = payload.get("subject_id")
        raw_tids = payload.get("topic_ids") or []
        raw_rids = payload.get("resource_ids") or []
        coverage_analysis_service.analyze_batch(
            db,
            subject_id=uuid.UUID(str(raw_sid)) if raw_sid else None,
            topic_ids=[uuid.UUID(str(t)) for t in raw_tids] if raw_tids else None,
            resource_ids=[uuid.UUID(str(r)) for r in raw_rids] if raw_rids else None,
            force=bool(payload.get("force", False)),
        )
        return True, None

    raise AppError(
        code="UNKNOWN_JOB_TYPE",
        message=f"No handler registered for job type '{job.job_type}'.",
        status_code=400,
    )


def is_retryable_error(exc: Exception) -> bool:
    if isinstance(exc, AppError):
        return exc.code not in _NON_RETRYABLE_CODES
    return True
