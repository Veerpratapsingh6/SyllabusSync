"""Dedicated background worker consuming PostgreSQL background_jobs via SKIP LOCKED."""

import logging
import os
import signal
import socket
import time
from types import FrameType

from app.config import get_settings
from app.core.exceptions import AppError
from app.core.logging import configure_logging
from app.database import SessionLocal, check_database_and_pgvector
from app.services import job_queue_service
from app.workers.handlers import dispatch_job, is_retryable_error

logger = logging.getLogger(__name__)
_running = True


def _handle_stop(signum: int, _frame: FrameType | None) -> None:
    global _running
    logger.info("Worker received shutdown signal", extra={"extra_data": {"signal": signum}})
    _running = False


def process_one_job(*, worker_id: str) -> bool:
    """Claim and process a single queued job. Returns True if a job was handled."""
    db = SessionLocal()
    job = None
    try:
        job_queue_service.recover_stale_locks(db)
        job = job_queue_service.claim_next_job(db, worker_id=worker_id)
        if job is None:
            return False
        logger.info(
            "Processing background job",
            extra={"extra_data": {"job_id": str(job.id), "job_type": job.job_type}},
        )
        dispatch_job(db, job)
        job_queue_service.complete_job(db, job_id=job.id)
        logger.info(
            "Completed background job",
            extra={"extra_data": {"job_id": str(job.id), "job_type": job.job_type}},
        )
        return True
    except Exception as exc:
        logger.exception("Background job failed", exc_info=exc)
        if job is not None:
            safe_msg = (
                exc.message
                if isinstance(exc, AppError)
                else f"Worker error ({type(exc).__name__})."
            )
            job_queue_service.fail_job(
                db,
                job_id=job.id,
                error_message=safe_msg,
                retryable=is_retryable_error(exc),
            )
        return True
    finally:
        db.close()


def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)

    signal.signal(signal.SIGINT, _handle_stop)
    signal.signal(signal.SIGTERM, _handle_stop)

    db_status = check_database_and_pgvector()
    logger.info("Worker startup readiness check", extra={"extra_data": db_status})
    if not db_status["database_connected"]:
        logger.error("Worker cannot connect to PostgreSQL; exiting.")
        raise SystemExit(1)

    worker_id = f"{socket.gethostname()}-{os.getpid()}"
    logger.info("SyllabusSync worker started", extra={"extra_data": {"worker_id": worker_id}})

    while _running:
        worked = process_one_job(worker_id=worker_id)
        if not worked:
            time.sleep(settings.worker_poll_seconds)

    logger.info("Worker stopped cleanly.")


if __name__ == "__main__":
    main()
