"""Optional in-process wakeable worker thread backed by PostgreSQL SKIP LOCKED.

Ensures queued syllabus extraction and background jobs start within milliseconds when
running the API server standalone (development / single-process staging), while staying
100% safe alongside dedicated worker processes because claiming uses `FOR UPDATE SKIP LOCKED`.
"""

import logging
import os
import socket
import threading

from app.config import get_settings
from app.workers.runner import process_one_job

logger = logging.getLogger(__name__)

_stop_event = threading.Event()
_wake_event = threading.Event()
_worker_thread: threading.Thread | None = None
_lock = threading.Lock()


def wake_worker() -> None:
    """Signal the embedded worker thread to claim queued jobs immediately."""
    _wake_event.set()


def _loop(worker_id: str, poll_seconds: float) -> None:
    logger.info(
        "Embedded background worker loop started",
        extra={"extra_data": {"worker_id": worker_id}},
    )
    while not _stop_event.is_set():
        worked = False
        try:
            worked = process_one_job(worker_id=worker_id)
        except Exception:  # noqa: BLE001
            logger.exception("Embedded worker iteration failed")
        if worked:
            # Drain back-to-back queued jobs without sleeping.
            continue
        _wake_event.wait(timeout=poll_seconds)
        _wake_event.clear()
    logger.info("Embedded background worker loop stopped")


def start_embedded_worker() -> None:
    """Start the embedded worker thread if enabled for the current environment."""
    global _worker_thread
    settings = get_settings()
    if not settings.embedded_worker_enabled or settings.app_env == "test":
        return
    with _lock:
        if _worker_thread is not None and _worker_thread.is_alive():
            return
        _stop_event.clear()
        _wake_event.clear()
        worker_id = f"embedded-{socket.gethostname()}-{os.getpid()}"
        _worker_thread = threading.Thread(
            target=_loop,
            args=(worker_id, max(0.25, float(settings.worker_poll_seconds))),
            name="syllabussync-embedded-worker",
            daemon=True,
        )
        _worker_thread.start()


def stop_embedded_worker(timeout: float = 5.0) -> None:
    """Signal the embedded worker thread to stop gracefully."""
    global _worker_thread
    with _lock:
        thread = _worker_thread
        if thread is None:
            return
        _stop_event.set()
        _wake_event.set()
        _worker_thread = None
    thread.join(timeout=timeout)
