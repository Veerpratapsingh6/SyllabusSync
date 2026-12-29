"""Password hashing (Argon2id), JWT access tokens, opaque tokens, HMAC CSRF, and cookies."""

import hashlib
import hmac
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import Response

from app.config import get_settings

REFRESH_COOKIE_NAME = "ss_refresh"
CSRF_COOKIE_NAME = "ss_csrf"
CSRF_HEADER_NAME = "X-CSRF-Token"

_ph = PasswordHasher()  # Argon2id defaults (memory_cost=65536, time_cost=3, parallelism=4)
_DUMMY_HASH = _ph.hash("dummy-anti-enumeration-password-value")


def hash_password(password: str) -> str:
    return _ph.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _ph.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def verify_dummy_password(password: str) -> None:
    """Constant-time dummy verify so non-existent emails match real login latency."""
    verify_password(password, _DUMMY_HASH)


def password_needs_rehash(password_hash: str) -> bool:
    return _ph.check_needs_rehash(password_hash)


def generate_opaque_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def hash_ip_address(ip_address: str | None) -> str | None:
    if not ip_address:
        return None
    salt = get_settings().jwt_secret_key
    return hmac.new(salt.encode("utf-8"), ip_address.encode("utf-8"), hashlib.sha256).hexdigest()


def create_access_token(*, user_id: uuid.UUID, role: str, session_id: uuid.UUID) -> tuple[str, int]:
    settings = get_settings()
    expires_in = settings.access_token_expire_minutes * 60
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "role": role,
        "sid": str(session_id),
        "type": "access",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=expires_in)).timestamp()),
    }
    token = jwt.encode(payload, settings.jwt_secret_key, algorithm="HS256")
    return token, expires_in


def decode_access_token(token: str) -> dict[str, Any]:
    settings = get_settings()
    payload = jwt.decode(token, settings.jwt_secret_key, algorithms=["HS256"])
    if payload.get("type") != "access":
        raise jwt.InvalidTokenError("Invalid token type")
    return payload


def generate_csrf_secret() -> str:
    return secrets.token_hex(32)


def compute_csrf_token(*, session_id: uuid.UUID, csrf_secret: str) -> str:
    """Compute session-bound HMAC-SHA256 CSRF token."""
    key = get_settings().jwt_secret_key.encode("utf-8")
    msg = f"{session_id}:{csrf_secret}".encode()
    return hmac.new(key, msg, hashlib.sha256).hexdigest()


def verify_csrf_token_constant_time(presented: str, expected: str) -> bool:
    if not presented or not expected:
        return False
    return hmac.compare_digest(presented.encode("utf-8"), expected.encode("utf-8"))


def set_auth_cookies(response: Response, *, refresh_token: str, csrf_token: str) -> None:
    settings = get_settings()
    max_age = settings.refresh_token_expire_days * 24 * 60 * 60
    auth_path = f"{settings.api_v1_prefix}/auth"
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=refresh_token,
        max_age=max_age,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        path=auth_path,
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        max_age=max_age,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        path=auth_path,
    )


def clear_auth_cookies(response: Response) -> None:
    settings = get_settings()
    auth_path = f"{settings.api_v1_prefix}/auth"
    response.delete_cookie(key=REFRESH_COOKIE_NAME, path=auth_path)
    response.delete_cookie(key=CSRF_COOKIE_NAME, path=auth_path)
