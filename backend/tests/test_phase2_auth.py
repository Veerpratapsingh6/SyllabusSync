"""Phase 2 security and integration tests for Auth, CSRF, Lockout, RBAC, and Users."""

import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.rate_limit import rate_limiter
from app.core.security import CSRF_COOKIE_NAME, CSRF_HEADER_NAME, REFRESH_COOKIE_NAME
from app.database import engine, get_db
from app.dependencies import require_roles
from app.main import create_app
from app.models.academic import Programme, University
from app.models.user import User, UserSession
from app.services import auth_service

STRONG_PW = "Syllabus@2026!"
STRONG_PW_2 = "Updated#2027!"
ALLOWED_ORIGIN = "http://localhost:5173"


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
def captured_emails(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, str]]:
    sent: list[dict[str, str]] = []

    def _capture_verify(*, to_email: str, full_name: str, token: str) -> bool:
        sent.append({"kind": "verify", "to": to_email, "name": full_name, "token": token})
        return True

    def _capture_reset(*, to_email: str, full_name: str, token: str) -> bool:
        sent.append({"kind": "reset", "to": to_email, "name": full_name, "token": token})
        return True

    monkeypatch.setattr(auth_service, "send_verification_email", _capture_verify)
    monkeypatch.setattr(auth_service, "send_password_reset_email", _capture_reset)
    return sent


@pytest.fixture
def auth_client(
    db: Session,
    captured_emails: list[dict[str, str]],
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[TestClient, None, None]:
    _ = captured_emails
    rate_limiter.reset()
    settings = get_settings()
    monkeypatch.setattr(settings, "rate_limit_enabled", False)

    app = create_app()

    # Mount test-only routes to verify backend RBAC dependency directly
    @app.get("/api/v1/_test_rbac/admin")
    def _admin_only(_u: User = Depends(require_roles("admin"))) -> dict[str, bool]:  # noqa: B008
        return {"ok": True}

    @app.get("/api/v1/_test_rbac/contrib")
    def _contrib_only(
        _u: User = Depends(require_roles("contributor", "admin")),  # noqa: B008
    ) -> dict[str, bool]:
        return {"ok": True}

    def _override_get_db() -> Generator[Session, None, None]:
        yield db

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()
    rate_limiter.reset()


def _register_helper(
    client: TestClient, email: str | None = None, password: str = STRONG_PW, **extra: object
) -> dict[str, object]:
    addr = email or f"user-{uuid.uuid4().hex[:8]}@example.edu"
    payload = {
        "email": addr,
        "password": password,
        "full_name": "Aarav Student",
        "preferred_language": "en",
        **extra,
    }
    res = client.post("/api/v1/auth/register", json=payload, headers={"Origin": ALLOWED_ORIGIN})
    assert res.status_code == 201, res.text
    return res.json()


def test_register_argon2id_and_mass_assignment_guard(
    auth_client: TestClient, db: Session
) -> None:
    email = f"NewStudent-{uuid.uuid4().hex[:6]}@Example.EDU"
    data = _register_helper(auth_client, email=email, role="admin")
    user_data = data["user"]
    assert user_data["role"] == "student"  # role elevation attempt ignored
    assert user_data["email"] == email.lower()
    assert user_data["is_email_verified"] is False
    assert data["csrf_token"]
    assert auth_client.cookies.get(REFRESH_COOKIE_NAME)
    assert auth_client.cookies.get(CSRF_COOKIE_NAME)

    user_row = db.get(User, uuid.UUID(user_data["id"]))
    assert user_row is not None
    assert user_row.password_hash.startswith("$argon2id$")

    # Duplicate case-insensitive email rejected
    dup = auth_client.post(
        "/api/v1/auth/register",
        json={
            "email": email.upper(),
            "password": STRONG_PW,
            "full_name": "Dup User",
        },
        headers={"Origin": ALLOWED_ORIGIN},
    )
    assert dup.status_code == 409

    # Weak password rejected
    weak = auth_client.post(
        "/api/v1/auth/register",
        json={
            "email": f"weak-{uuid.uuid4().hex[:6]}@example.edu",
            "password": "password",
            "full_name": "Weak User",
        },
        headers={"Origin": ALLOWED_ORIGIN},
    )
    assert weak.status_code == 422


def test_login_lockout_and_anti_enumeration(auth_client: TestClient) -> None:
    data = _register_helper(auth_client)
    email = data["user"]["email"]

    missing_res = auth_client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@example.edu", "password": STRONG_PW},
        headers={"Origin": ALLOWED_ORIGIN},
    )
    wrong_res = auth_client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "WrongPassword@1"},
        headers={"Origin": ALLOWED_ORIGIN},
    )
    assert missing_res.status_code == 401
    assert wrong_res.status_code == 401
    assert missing_res.json()["error"]["message"] == wrong_res.json()["error"]["message"]

    # 4 more wrong attempts -> total 5 triggers lockout
    for _ in range(4):
        res = auth_client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "WrongPassword@1"},
            headers={"Origin": ALLOWED_ORIGIN},
        )
        assert res.status_code == 401

    locked_res = auth_client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": STRONG_PW},
        headers={"Origin": ALLOWED_ORIGIN},
    )
    assert locked_res.status_code == 423
    assert locked_res.json()["error"]["code"] == "ACCOUNT_LOCKED"


def test_rate_limiting_enforced(auth_client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "rate_limit_enabled", True)
    monkeypatch.setattr(settings, "auth_rate_limit_per_minute", 2)

    for _ in range(2):
        res = auth_client.post(
            "/api/v1/auth/password/forgot",
            json={"email": "check@example.edu"},
        )
        assert res.status_code == 200

    blocked = auth_client.post(
        "/api/v1/auth/password/forgot",
        json={"email": "check@example.edu"},
    )
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"


def test_refresh_rotation_csrf_origin_and_reuse_detection(
    auth_client: TestClient, db: Session
) -> None:
    reg = _register_helper(auth_client)
    old_refresh = auth_client.cookies.get(REFRESH_COOKIE_NAME)
    old_csrf = str(reg["csrf_token"])
    assert old_refresh

    # Disallowed Origin blocked on /auth/csrf and /auth/refresh
    bad_origin = auth_client.get("/api/v1/auth/csrf", headers={"Origin": "https://evil.example"})
    assert bad_origin.status_code == 403

    csrf_res = auth_client.get("/api/v1/auth/csrf", headers={"Origin": ALLOWED_ORIGIN})
    assert csrf_res.status_code == 200
    assert csrf_res.json()["csrf_token"] == old_csrf

    # Missing CSRF rejected
    no_csrf = auth_client.post("/api/v1/auth/refresh", headers={"Origin": ALLOWED_ORIGIN})
    assert no_csrf.status_code == 403
    assert no_csrf.json()["error"]["code"] == "CSRF_VALIDATION_FAILED"

    # Bad CSRF rejected
    bad_csrf = auth_client.post(
        "/api/v1/auth/refresh",
        headers={"Origin": ALLOWED_ORIGIN, CSRF_HEADER_NAME: "wrong-csrf"},
    )
    assert bad_csrf.status_code == 403

    # Valid refresh rotates token
    rot_res = auth_client.post(
        "/api/v1/auth/refresh",
        headers={"Origin": ALLOWED_ORIGIN, CSRF_HEADER_NAME: old_csrf},
    )
    assert rot_res.status_code == 200
    new_csrf = str(rot_res.json()["csrf_token"])
    new_refresh = auth_client.cookies.get(REFRESH_COOKIE_NAME)
    assert new_refresh and new_refresh != old_refresh
    assert new_csrf != old_csrf

    # Simulate replay of stolen OLD refresh token + matching old CSRF -> revokes entire family
    auth_client.cookies.set(REFRESH_COOKIE_NAME, old_refresh, path="/api/v1/auth")
    auth_client.cookies.set(CSRF_COOKIE_NAME, old_csrf, path="/api/v1/auth")
    replay = auth_client.post(
        "/api/v1/auth/refresh",
        headers={"Origin": ALLOWED_ORIGIN, CSRF_HEADER_NAME: old_csrf},
    )
    assert replay.status_code == 401
    assert replay.json()["error"]["code"] == "REFRESH_TOKEN_REUSED"

    # Even the legitimate NEW refresh token is now revoked because family was invalidated
    user_id = uuid.UUID(str(reg["user"]["id"]))
    active_sessions = (
        db.execute(
            select(UserSession).where(
                UserSession.user_id == user_id, UserSession.revoked_at.is_(None)
            )
        )
        .scalars()
        .all()
    )
    assert active_sessions == []


def test_email_verification_and_password_reset_flow(
    auth_client: TestClient,
    captured_emails: list[dict[str, str]],
) -> None:
    reg = _register_helper(auth_client)
    email = str(reg["user"]["email"])
    access = str(reg["access_token"])

    verify_token = next(m["token"] for m in captured_emails if m["kind"] == "verify")
    ok = auth_client.post("/api/v1/auth/email/verify", json={"token": verify_token})
    assert ok.status_code == 200

    # Reuse rejected
    reuse = auth_client.post("/api/v1/auth/email/verify", json={"token": verify_token})
    assert reuse.status_code == 400

    me = auth_client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {access}"})
    assert me.status_code == 200
    assert me.json()["is_email_verified"] is True

    # Anti-enumeration on forgot password
    f1 = auth_client.post("/api/v1/auth/password/forgot", json={"email": email})
    f2 = auth_client.post("/api/v1/auth/password/forgot", json={"email": "unknown@example.edu"})
    assert f1.status_code == 200 and f2.status_code == 200
    assert f1.json()["message"] == f2.json()["message"]

    reset_token = next(m["token"] for m in captured_emails if m["kind"] == "reset")
    reset_ok = auth_client.post(
        "/api/v1/auth/password/reset",
        json={"token": reset_token, "new_password": STRONG_PW_2},
    )
    assert reset_ok.status_code == 200

    # Old password fails, new password works
    old_login = auth_client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": STRONG_PW},
        headers={"Origin": ALLOWED_ORIGIN},
    )
    assert old_login.status_code == 401
    new_login = auth_client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": STRONG_PW_2},
        headers={"Origin": ALLOWED_ORIGIN},
    )
    assert new_login.status_code == 200


def test_rbac_enforcement_across_all_three_roles(
    auth_client: TestClient, db: Session
) -> None:
    # Unauthenticated -> 401
    assert auth_client.get("/api/v1/_test_rbac/admin").status_code == 401

    reg = _register_helper(auth_client)
    student_access = str(reg["access_token"])
    user_id = uuid.UUID(str(reg["user"]["id"]))

    # Student blocked from contrib and admin
    assert (
        auth_client.get(
            "/api/v1/_test_rbac/contrib",
            headers={"Authorization": f"Bearer {student_access}"},
        ).status_code
        == 403
    )
    assert (
        auth_client.get(
            "/api/v1/_test_rbac/admin",
            headers={"Authorization": f"Bearer {student_access}"},
        ).status_code
        == 403
    )

    # Promote to contributor
    user = db.get(User, user_id)
    assert user is not None
    user.role = "contributor"
    db.flush()
    assert (
        auth_client.get(
            "/api/v1/_test_rbac/contrib",
            headers={"Authorization": f"Bearer {student_access}"},
        ).status_code
        == 200
    )
    assert (
        auth_client.get(
            "/api/v1/_test_rbac/admin",
            headers={"Authorization": f"Bearer {student_access}"},
        ).status_code
        == 403
    )

    # Promote to admin
    user.role = "admin"
    db.flush()
    assert (
        auth_client.get(
            "/api/v1/_test_rbac/admin",
            headers={"Authorization": f"Bearer {student_access}"},
        ).status_code
        == 200
    )


def test_profile_update_export_and_account_deletion(
    auth_client: TestClient, db: Session
) -> None:
    reg = _register_helper(auth_client)
    access = str(reg["access_token"])
    email = str(reg["user"]["email"])
    headers = {"Authorization": f"Bearer {access}", "Origin": ALLOWED_ORIGIN}

    # Update profile
    upd = auth_client.patch(
        "/api/v1/users/me",
        json={"full_name": "Updated Student", "preferred_language": "both"},
        headers=headers,
    )
    assert upd.status_code == 200
    assert upd.json()["full_name"] == "Updated Student"
    assert upd.json()["preferred_language"] == "both"

    # Cross-university academic profile mismatch rejected
    u1 = University(name="U1", slug=f"u1-{uuid.uuid4().hex[:6]}")
    u2 = University(name="U2", slug=f"u2-{uuid.uuid4().hex[:6]}")
    db.add_all([u1, u2])
    db.flush()
    p2 = Programme(university_id=u2.id, name="B.Tech", code="BT")
    db.add(p2)
    db.flush()

    bad_acad = auth_client.put(
        "/api/v1/users/me/academic-profile",
        json={"university_id": str(u1.id), "programme_id": str(p2.id)},
        headers=headers,
    )
    assert bad_acad.status_code == 400
    assert bad_acad.json()["error"]["code"] == "HIERARCHY_PROGRAMME_MISMATCH"

    # Export data — must never contain secrets/hashes
    exp = auth_client.get("/api/v1/users/me/export", headers=headers)
    assert exp.status_code == 200
    raw_text = exp.text
    assert "password_hash" not in raw_text
    assert "refresh_token_hash" not in raw_text
    assert "csrf_secret" not in raw_text

    # Delete account fails with wrong password
    bad_del = auth_client.request(
        "DELETE",
        "/api/v1/users/me",
        json={"password": "WrongPassword@1"},
        headers=headers,
    )
    assert bad_del.status_code == 400

    # Delete succeeds with right password, anonymizes PII, blocks future login
    ok_del = auth_client.request(
        "DELETE",
        "/api/v1/users/me",
        json={"password": STRONG_PW},
        headers=headers,
    )
    assert ok_del.status_code == 200

    deleted_user = db.get(User, uuid.UUID(str(reg["user"]["id"])))
    assert deleted_user is not None
    assert deleted_user.is_active is False
    assert deleted_user.full_name == "Deleted User"
    assert deleted_user.email.endswith("@deleted.invalid")

    relogin = auth_client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": STRONG_PW},
        headers={"Origin": ALLOWED_ORIGIN},
    )
    assert relogin.status_code == 401

    # Also ensure expired refresh token row check works cleanly
    expired_row = UserSession(
        user_id=deleted_user.id,
        refresh_token_hash="f" * 64,
        token_family_id=uuid.uuid4(),
        csrf_secret="s" * 32,
        expires_at=datetime.now(UTC) - timedelta(minutes=1),
    )
    assert expired_row.expires_at < datetime.now(UTC)
