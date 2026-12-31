"""Authentication REST endpoints (/api/v1/auth/*)."""

import uuid

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.core.security import (
    CSRF_COOKIE_NAME,
    CSRF_HEADER_NAME,
    REFRESH_COOKIE_NAME,
    clear_auth_cookies,
    set_auth_cookies,
)
from app.database import get_db
from app.dependencies import (
    check_auth_rate_limit,
    get_client_ip,
    get_current_user,
    get_current_user_and_session,
    verify_csrf_and_origin,
    verify_origin_allowed,
)
from app.models.user import User
from app.schemas.auth import (
    AuthUserSummary,
    EmailVerifyRequest,
    LoginRequest,
    MessageResponse,
    PasswordChangeRequest,
    PasswordForgotRequest,
    PasswordResetRequest,
    RegisterRequest,
    TokenResponse,
)
from app.services import auth_service

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=TokenResponse, status_code=201)
def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),  # noqa: B008
) -> TokenResponse:
    check_auth_rate_limit(request, bucket="auth_register")
    verify_origin_allowed(request)
    user, access_token, expires_in, refresh_raw, csrf_token = auth_service.register_student(
        db,
        email=payload.email,
        password=payload.password,
        full_name=payload.full_name,
        preferred_language=payload.preferred_language,
        user_agent=request.headers.get("user-agent"),
        ip_address=get_client_ip(request),
    )
    set_auth_cookies(response, refresh_token=refresh_raw, csrf_token=csrf_token)
    return TokenResponse(
        access_token=access_token,
        expires_in=expires_in,
        csrf_token=csrf_token,
        user=AuthUserSummary.model_validate(user),
    )


@router.post("/login", response_model=TokenResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),  # noqa: B008
) -> TokenResponse:
    check_auth_rate_limit(request, bucket="auth_login")
    verify_origin_allowed(request)
    user, access_token, expires_in, refresh_raw, csrf_token = auth_service.login_user(
        db,
        email=payload.email,
        password=payload.password,
        user_agent=request.headers.get("user-agent"),
        ip_address=get_client_ip(request),
    )
    set_auth_cookies(response, refresh_token=refresh_raw, csrf_token=csrf_token)
    return TokenResponse(
        access_token=access_token,
        expires_in=expires_in,
        csrf_token=csrf_token,
        user=AuthUserSummary.model_validate(user),
    )


@router.get("/csrf")
def get_csrf_token(request: Request) -> dict[str, str | None]:
    """Return current session CSRF token to allowlisted frontend origin (CORS-protected)."""
    verify_origin_allowed(request)
    token = request.cookies.get(CSRF_COOKIE_NAME)
    return {"csrf_token": token if token else None}


@router.post("/refresh", response_model=TokenResponse)
def refresh(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),  # noqa: B008
) -> TokenResponse:
    check_auth_rate_limit(request, bucket="auth_refresh")
    verify_csrf_and_origin(request)
    refresh_raw = request.cookies.get(REFRESH_COOKIE_NAME)
    if not refresh_raw:
        clear_auth_cookies(response)
        raise AppError(
            code="MISSING_REFRESH_TOKEN",
            message="No refresh session cookie found.",
            status_code=401,
        )
    try:
        user, access_token, expires_in, new_refresh_raw, csrf_token = (
            auth_service.refresh_session_tokens(
                db,
                refresh_raw=refresh_raw,
                presented_csrf_token=request.headers.get(CSRF_HEADER_NAME, ""),
                user_agent=request.headers.get("user-agent"),
                ip_address=get_client_ip(request),
            )
        )
    except AppError as exc:
        if exc.status_code == 401:
            clear_auth_cookies(response)
        raise
    set_auth_cookies(response, refresh_token=new_refresh_raw, csrf_token=csrf_token)
    return TokenResponse(
        access_token=access_token,
        expires_in=expires_in,
        csrf_token=csrf_token,
        user=AuthUserSummary.model_validate(user),
    )


@router.post("/logout", response_model=MessageResponse)
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),  # noqa: B008
) -> MessageResponse:
    verify_csrf_and_origin(request)
    auth_service.revoke_session_by_refresh_token(
        db, refresh_raw=request.cookies.get(REFRESH_COOKIE_NAME)
    )
    clear_auth_cookies(response)
    return MessageResponse(message="Signed out successfully.")


@router.post("/logout-all", response_model=MessageResponse)
def logout_all(
    request: Request,
    response: Response,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> MessageResponse:
    verify_origin_allowed(request)
    auth_service.revoke_all_user_sessions(db, user_id=user.id)
    clear_auth_cookies(response)
    return MessageResponse(message="Signed out from all devices.")


@router.post("/password/change", response_model=MessageResponse)
def password_change(
    payload: PasswordChangeRequest,
    request: Request,
    pair: tuple[User, uuid.UUID | None] = Depends(get_current_user_and_session),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> MessageResponse:
    verify_origin_allowed(request)
    user, session_id = pair
    auth_service.change_password(
        db,
        user=user,
        current_password=payload.current_password,
        new_password=payload.new_password,
        current_session_id=session_id,
    )
    return MessageResponse(message="Password updated. Other active sessions were signed out.")


@router.post("/password/forgot", response_model=MessageResponse)
def password_forgot(
    payload: PasswordForgotRequest,
    request: Request,
    db: Session = Depends(get_db),  # noqa: B008
) -> MessageResponse:
    check_auth_rate_limit(request, bucket="auth_forgot")
    auth_service.request_password_reset(db, email=payload.email)
    return MessageResponse(
        message="If an account matches that email, a password reset link has been sent."
    )


@router.post("/password/reset", response_model=MessageResponse)
def password_reset(
    payload: PasswordResetRequest,
    request: Request,
    db: Session = Depends(get_db),  # noqa: B008
) -> MessageResponse:
    check_auth_rate_limit(request, bucket="auth_reset")
    auth_service.reset_password(db, token=payload.token, new_password=payload.new_password)
    return MessageResponse(message="Password reset successfully. Please sign in.")


@router.post("/email/verify", response_model=MessageResponse)
def email_verify(
    payload: EmailVerifyRequest,
    request: Request,
    db: Session = Depends(get_db),  # noqa: B008
) -> MessageResponse:
    check_auth_rate_limit(request, bucket="auth_verify")
    auth_service.verify_email_token(db, token=payload.token)
    return MessageResponse(message="Email address verified successfully.")


@router.post("/email/resend-verification", response_model=MessageResponse)
def email_resend_verification(
    request: Request,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> MessageResponse:
    verify_origin_allowed(request)
    check_auth_rate_limit(request, bucket="auth_resend_verify")
    sent = auth_service.resend_verification_email(db, user=user)
    if not sent:
        return MessageResponse(message="Your email address is already verified.")
    return MessageResponse(message="Verification email sent.")
