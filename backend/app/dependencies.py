"""FastAPI dependencies for authentication, backend RBAC, CSRF/Origin checks, and rate limits."""

import uuid
from collections.abc import Callable
from urllib.parse import urlparse

import jwt
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.exceptions import AppError
from app.core.rate_limit import rate_limiter
from app.core.security import (
    CSRF_COOKIE_NAME,
    CSRF_HEADER_NAME,
    decode_access_token,
    verify_csrf_token_constant_time,
)
from app.database import get_db
from app.models.user import User

_bearer_scheme = HTTPBearer(auto_error=False)


def get_client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def check_auth_rate_limit(request: Request, bucket: str = "auth") -> None:
    settings = get_settings()
    if not settings.rate_limit_enabled:
        return
    ip = get_client_ip(request)
    rate_limiter.check(f"{bucket}:{ip}", max_requests=settings.auth_rate_limit_per_minute)


def _extract_origin(request: Request) -> str | None:
    origin = request.headers.get("origin")
    if origin:
        return origin.rstrip("/")
    referer = request.headers.get("referer")
    if referer:
        parsed = urlparse(referer)
        if parsed.scheme and parsed.netloc:
            return f"{parsed.scheme}://{parsed.netloc}"
    return None


def verify_origin_allowed(request: Request) -> None:
    settings = get_settings()
    allowed = {o.rstrip("/") for o in settings.parsed_cors_origins}
    origin = _extract_origin(request)
    if origin is None:
        # Strict Origin enforcement in production; allow missing Origin only for non-browser tests
        if settings.app_env == "production":
            raise AppError(
                code="ORIGIN_REQUIRED",
                message="Request Origin header is required.",
                status_code=403,
            )
        return
    if origin not in allowed:
        raise AppError(
            code="ORIGIN_FORBIDDEN",
            message="Request origin is not allowed.",
            status_code=403,
        )


def verify_csrf_and_origin(request: Request) -> None:
    """Enforce exact Origin check and constant-time HMAC CSRF validation on cookie-auth routes."""
    verify_origin_allowed(request)
    cookie_token = request.cookies.get(CSRF_COOKIE_NAME, "")
    header_token = request.headers.get(CSRF_HEADER_NAME, "")
    if not verify_csrf_token_constant_time(header_token, cookie_token):
        raise AppError(
            code="CSRF_VALIDATION_FAILED",
            message="Missing or invalid CSRF token.",
            status_code=403,
        )


def get_current_user_and_session(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> tuple[User, uuid.UUID | None]:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AppError(
            code="AUTHENTICATION_REQUIRED",
            message="Authentication credentials were not provided.",
            status_code=401,
        )
    try:
        payload = decode_access_token(credentials.credentials)
        user_id = uuid.UUID(str(payload["sub"]))
        sid_raw = payload.get("sid")
        session_id = uuid.UUID(str(sid_raw)) if sid_raw else None
    except (jwt.InvalidTokenError, KeyError, ValueError):
        raise AppError(
            code="INVALID_ACCESS_TOKEN",
            message="Access token is invalid or expired.",
            status_code=401,
        ) from None

    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise AppError(
            code="ACCOUNT_DISABLED",
            message="User account not found or inactive.",
            status_code=401,
        )
    return user, session_id


def get_optional_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> User | None:
    """Return authenticated active user when Bearer JWT is supplied, else None."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        return None
    try:
        payload = decode_access_token(credentials.credentials)
        user_id = uuid.UUID(str(payload["sub"]))
    except (jwt.InvalidTokenError, KeyError, ValueError):
        return None
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        return None
    return user


def get_current_user(
    pair: tuple[User, uuid.UUID | None] = Depends(get_current_user_and_session),  # noqa: B008
) -> User:
    return pair[0]


def require_roles(*allowed_roles: str) -> Callable[..., User]:
    """Backend-enforced RBAC dependency for Student, Contributor, and Administrator roles."""

    def _role_checker(user: User = Depends(get_current_user)) -> User:  # noqa: B008
        if user.role not in allowed_roles:
            raise AppError(
                code="FORBIDDEN",
                message="You do not have permission to perform this action.",
                status_code=403,
            )
        return user

    return _role_checker
