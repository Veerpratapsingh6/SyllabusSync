"""Background job status polling and cancellation endpoints."""

import uuid

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.database import get_db
from app.dependencies import get_current_user, verify_origin_allowed
from app.models.ops import BackgroundJob
from app.models.user import User
from app.schemas.syllabus import BackgroundJobOut
from app.services import job_queue_service

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.get("/{job_id}", response_model=BackgroundJobOut)
def get_job_status(
    job_id: uuid.UUID,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> BackgroundJobOut:
    job = db.get(BackgroundJob, job_id)
    if job is None:
        raise AppError(code="NOT_FOUND", message="Job not found.", status_code=404)
    if user.role != "admin" and job.requested_by_user_id != user.id:
        raise AppError(code="NOT_FOUND", message="Job not found.", status_code=404)
    return BackgroundJobOut.model_validate(job)


@router.post("/{job_id}/cancel", response_model=BackgroundJobOut)
def cancel_user_job(
    job_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> BackgroundJobOut:
    verify_origin_allowed(request)
    job = db.get(BackgroundJob, job_id)
    if job is None:
        raise AppError(code="NOT_FOUND", message="Job not found.", status_code=404)
    if user.role != "admin" and job.requested_by_user_id != user.id:
        raise AppError(code="NOT_FOUND", message="Job not found.", status_code=404)
    updated = job_queue_service.cancel_job(db, job=job)
    return BackgroundJobOut.model_validate(updated)
