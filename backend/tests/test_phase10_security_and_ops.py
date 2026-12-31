"""Phase 10 tests: security headers, prod config guards, worker queue ops, and auth matrix."""

import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.core.rate_limit import rate_limiter
from app.core.security import create_access_token, hash_password
from app.database import engine, get_db
from app.main import create_app
from app.models.ops import BackgroundJob
from app.models.user import User
from app.services import job_queue_service


@pytest.fixture
def db() -> Generator[Session, None, None]:
    connection = engine.connect()
    outer_tx = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        outer_tx.rollback()
        connection.close()


@pytest.fixture
def client(db: Session, monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    rate_limiter.reset()
    monkeypatch.setattr(get_settings(), "rate_limit_enabled", False)
    app = create_app()

    def _override_db() -> Generator[Session, None, None]:
        yield db

    app.dependency_overrides[get_db] = _override_db
    with TestClient(app) as tc:
        yield tc
    app.dependency_overrides.clear()


def _make_user(db: Session, role: str = "student") -> tuple[User, dict[str, str]]:
    user = User(
        email=f"{role}-{uuid.uuid4().hex[:8]}@example.edu",
        full_name=f"P10 {role.title()}",
        password_hash=hash_password("Str0ng!Pass#2026"),
        role=role,
        is_active=True,
    )
    db.add(user)
    db.flush()
    token, _ = create_access_token(user_id=user.id, role=user.role, session_id=uuid.uuid4())
    return user, {"Authorization": f"Bearer {token}", "Origin": "http://localhost:5173"}


def test_security_headers_and_unauth_guards(client: TestClient) -> None:
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    assert r.headers.get("X-Content-Type-Options") == "nosniff"
    assert r.headers.get("X-Frame-Options") == "DENY"
    assert r.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"
    assert r.headers.get("Permissions-Policy") == "camera=(), microphone=(), geolocation=()"
    assert r.headers.get("X-Request-ID")

    # Protected endpoints reject anonymous requests cleanly with 401
    for path in (
        "/api/v1/dashboard",
        "/api/v1/progress",
        "/api/v1/study-plans",
        "/api/v1/bookmarks",
        "/api/v1/comparisons",
        "/api/v1/submissions/me",
        "/api/v1/notifications",
        "/api/v1/admin/stats",
        "/api/v1/admin/reports",
        "/api/v1/admin/reviews",
        "/api/v1/admin/submissions",
        "/api/v1/admin/users",
    ):
        resp = client.get(path)
        assert resp.status_code == 401, f"{path} returned {resp.status_code}"


def test_production_config_enforces_security_guards() -> None:
    # Weak secret rejected in production
    with pytest.raises(ValidationError):
        Settings(
            app_env="production",
            jwt_secret_key="change_me_too_short",
            cookie_secure=True,
            cors_allowed_origins="https://app.example.org",
            debug=False,
        )

    # Insecure cookie rejected in production
    with pytest.raises(ValidationError):
        Settings(
            app_env="production",
            jwt_secret_key="a" * 48,
            cookie_secure=False,
            cors_allowed_origins="https://app.example.org",
            debug=False,
        )

    # Wildcard CORS rejected in production
    with pytest.raises(ValidationError):
        Settings(
            app_env="production",
            jwt_secret_key="b" * 48,
            cookie_secure=True,
            cors_allowed_origins="*",
            debug=False,
        )

    # Debug rejected in production
    with pytest.raises(ValidationError):
        Settings(
            app_env="production",
            jwt_secret_key="c" * 48,
            cookie_secure=True,
            cors_allowed_origins="https://app.example.org",
            debug=True,
        )

    # Strong production config succeeds
    valid = Settings(
        app_env="production",
        jwt_secret_key="z" * 48,
        cookie_secure=True,
        cors_allowed_origins="https://app.example.org",
        debug=False,
    )
    assert valid.app_env == "production"


def test_background_job_queue_dedup_retry_stale_recovery_cancel_and_idor(
    client: TestClient, db: Session
) -> None:
    u1, h1 = _make_user(db, "student")
    _u2, h2 = _make_user(db, "student")

    # Dedup returns same job when queued with matching key
    j1, created1 = job_queue_service.enqueue_job(
        db,
        job_type="analyze_coverage",
        payload={"subject_id": "sub-123"},
        requested_by_user_id=u1.id,
        priority=10_000,
        max_attempts=2,
        dedup_key="subject_id",
        dedup_value="sub-123",
    )
    j2, created2 = job_queue_service.enqueue_job(
        db,
        job_type="analyze_coverage",
        payload={"subject_id": "sub-123"},
        requested_by_user_id=u1.id,
        priority=10_000,
        max_attempts=2,
        dedup_key="subject_id",
        dedup_value="sub-123",
    )
    assert created1 is True
    assert created2 is False
    assert j1.id == j2.id

    # IDOR: u2 cannot inspect or cancel u1's job
    assert client.get(f"/api/v1/jobs/{j1.id}", headers=h2).status_code == 404
    assert client.post(f"/api/v1/jobs/{j1.id}/cancel", headers=h2).status_code == 404

    # Claim -> simulate stale lock -> recover_stale_locks re-queues it
    claimed = job_queue_service.claim_next_job(db, worker_id="test-worker-1")
    assert claimed is not None and claimed.id == j1.id
    claimed.locked_at = datetime.now(UTC) - timedelta(hours=2)
    db.flush()
    recovered = job_queue_service.recover_stale_locks(db)
    assert recovered >= 1
    db.refresh(j1)
    assert j1.status == "queued"

    # Non-retryable failure terminates immediately
    job_queue_service.fail_job(db, job_id=j1.id, error_message="bad input", retryable=False)
    db.refresh(j1)
    assert j1.status == "failed"

    # Owner can cancel a fresh queued job
    j3, _ = job_queue_service.enqueue_job(
        db,
        job_type="embed_entities",
        payload={"scope": "subject", "subject_id": "sub-999"},
        requested_by_user_id=u1.id,
    )
    db.flush()
    cancel_resp = client.post(f"/api/v1/jobs/{j3.id}/cancel", headers=h1)
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["status"] == "cancelled"
    assert db.get(BackgroundJob, j3.id) is not None
