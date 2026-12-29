"""Durable PostgreSQL-backed job queue using FOR UPDATE SKIP LOCKED."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.exceptions import AppError
from app.models.ops import BackgroundJob


def enqueue_job(
    db: Session,
    *,
    job_type: str,
    payload: dict[str, Any],
    requested_by_user_id: uuid.UUID | None,
    priority: int = 0,
    max_attempts: int = 3,
    dedup_key: str | None = None,
    dedup_value: str | None = None,
) -> tuple[BackgroundJob, bool]:
    """Enqueue a job; if an identical queued/running job exists, return it instead."""
    if dedup_key and dedup_value:
        active = db.execute(
            select(BackgroundJob)
            .where(
                BackgroundJob.job_type == job_type,
                BackgroundJob.status.in_(("queued", "running")),
                BackgroundJob.payload_json[dedup_key].astext == dedup_value,
            )
            .order_by(BackgroundJob.created_at.desc())
        ).scalars().first()
        if active is not None:
            return active, False

    job = BackgroundJob(
        job_type=job_type,
        payload_json=payload,
        status="queued",
        priority=priority,
        attempts=0,
        max_attempts=max_attempts,
        requested_by_user_id=requested_by_user_id,
    )
    db.add(job)
    db.flush()
    return job, True


def recover_stale_locks(db: Session) -> int:
    """Re-queue jobs stuck in 'running' past worker_stale_lock_seconds after a crash."""
    settings = get_settings()
    now = datetime.now(UTC)
    cutoff = now - timedelta(seconds=settings.worker_stale_lock_seconds)
    stale_jobs = (
        db.execute(
            select(BackgroundJob).where(
                BackgroundJob.status == "running",
                BackgroundJob.locked_at.is_not(None),
                BackgroundJob.locked_at < cutoff,
            )
        )
        .scalars()
        .all()
    )
    recovered = 0
    for job in stale_jobs:
        if job.attempts < job.max_attempts:
            job.status = "queued"
            job.locked_by = None
            job.locked_at = None
            job.next_run_at = now
            job.last_error = "Recovered after stale worker lock."
        else:
            job.status = "failed"
            job.locked_by = None
            job.locked_at = None
            job.completed_at = now
            job.last_error = "Max attempts reached after worker lock expired."
        recovered += 1
    if recovered:
        db.commit()
    return recovered


def claim_next_job(db: Session, *, worker_id: str) -> BackgroundJob | None:
    """Atomically claim the highest-priority due job using SKIP LOCKED."""
    now = datetime.now(UTC)
    job = db.execute(
        select(BackgroundJob)
        .where(BackgroundJob.status == "queued", BackgroundJob.next_run_at <= func.now())
        .order_by(BackgroundJob.priority.desc(), BackgroundJob.next_run_at.asc())
        .with_for_update(skip_locked=True)
        .limit(1)
    ).scalar_one_or_none()
    if job is None:
        return None
    job.status = "running"
    job.locked_by = worker_id
    job.locked_at = now
    job.attempts += 1
    db.commit()
    db.refresh(job)
    return job


def update_job_progress(db: Session, *, job_id: uuid.UUID, progress_percent: int) -> None:
    clamped = max(0, min(100, progress_percent))
    db.execute(
        update(BackgroundJob)
        .where(BackgroundJob.id == job_id)
        .values(progress_percent=clamped)
    )
    db.commit()


def complete_job(db: Session, *, job_id: uuid.UUID) -> None:
    db.execute(
        update(BackgroundJob)
        .where(BackgroundJob.id == job_id)
        .values(
            status="succeeded",
            progress_percent=100,
            locked_by=None,
            locked_at=None,
            completed_at=datetime.now(UTC),
            last_error=None,
        )
    )
    db.commit()


def fail_job(db: Session, *, job_id: uuid.UUID, error_message: str, retryable: bool = True) -> None:
    job = db.get(BackgroundJob, job_id)
    if job is None:
        return
    now = datetime.now(UTC)
    truncated = error_message[:2000]
    if retryable and job.attempts < job.max_attempts:
        backoff_seconds = min(300, 15 * (2 ** (job.attempts - 1)))
        job.status = "queued"
        job.next_run_at = now + timedelta(seconds=backoff_seconds)
        job.locked_by = None
        job.locked_at = None
        job.last_error = truncated
    else:
        job.status = "failed"
        job.locked_by = None
        job.locked_at = None
        job.completed_at = now
        job.last_error = truncated
    db.commit()


def cancel_job(db: Session, *, job: BackgroundJob) -> BackgroundJob:
    if job.status not in {"queued"}:
        raise AppError(
            code="JOB_NOT_CANCELLABLE",
            message=f"Cannot cancel a job in '{job.status}' status.",
            status_code=409,
        )
    job.status = "cancelled"
    job.completed_at = datetime.now(UTC)
    db.commit()
    db.refresh(job)
    return job
