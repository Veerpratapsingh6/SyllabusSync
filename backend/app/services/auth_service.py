"""Authentication business logic: Argon2id, rotation w/ reuse detection, lockout, tokens."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.auth_lockout import clear_failed_logins, is_account_locked, record_failed_login
from app.core.exceptions import AppError
from app.core.security import (
    compute_csrf_token,
    create_access_token,
    generate_csrf_secret,
    generate_opaque_token,
    hash_ip_address,
    hash_password,
    password_needs_rehash,
    sha256_hex,
    verify_csrf_token_constant_time,
    verify_dummy_password,
    verify_password,
)
from app.integrations.email_client import send_password_reset_email, send_verification_email
from app.models.user import EmailVerificationToken, PasswordResetToken, User, UserSession


def _issue_session_tokens(
    db: Session,
    *,
    user: User,
    token_family_id: uuid.UUID | None = None,
    user_agent: str | None = None,
    ip_address: str | None = None,
) -> tuple[str, int, str, str, UserSession]:
    settings = get_settings()
    now = datetime.now(UTC)
    refresh_raw = generate_opaque_token(48)
    csrf_secret = generate_csrf_secret()
    family_id = token_family_id or uuid.uuid4()

    session_row = UserSession(
        user_id=user.id,
        refresh_token_hash=sha256_hex(refresh_raw),
        token_family_id=family_id,
        csrf_secret=csrf_secret,
        user_agent=user_agent[:512] if user_agent else None,
        ip_address_hash=hash_ip_address(ip_address),
        expires_at=now + timedelta(days=settings.refresh_token_expire_days),
    )
    db.add(session_row)
    db.flush()

    access_token, expires_in = create_access_token(
        user_id=user.id, role=user.role, session_id=session_row.id
    )
    csrf_token = compute_csrf_token(session_id=session_row.id, csrf_secret=csrf_secret)
    return access_token, expires_in, refresh_raw, csrf_token, session_row


def _create_email_verification_token(db: Session, user: User) -> str:
    settings = get_settings()
    now = datetime.now(UTC)
    # Invalidate prior unused tokens for this user
    db.execute(
        update(EmailVerificationToken)
        .where(
            EmailVerificationToken.user_id == user.id,
            EmailVerificationToken.used_at.is_(None),
        )
        .values(used_at=now)
    )
    raw = generate_opaque_token(32)
    db.add(
        EmailVerificationToken(
            user_id=user.id,
            token_hash=sha256_hex(raw),
            expires_at=now + timedelta(hours=settings.email_verification_expire_hours),
        )
    )
    db.flush()
    return raw


def _create_password_reset_token(db: Session, user: User) -> str:
    settings = get_settings()
    now = datetime.now(UTC)
    db.execute(
        update(PasswordResetToken)
        .where(
            PasswordResetToken.user_id == user.id,
            PasswordResetToken.used_at.is_(None),
        )
        .values(used_at=now)
    )
    raw = generate_opaque_token(32)
    db.add(
        PasswordResetToken(
            user_id=user.id,
            token_hash=sha256_hex(raw),
            expires_at=now + timedelta(minutes=settings.password_reset_expire_minutes),
        )
    )
    db.flush()
    return raw


def register_student(
    db: Session,
    *,
    email: str,
    password: str,
    full_name: str,
    preferred_language: str,
    user_agent: str | None = None,
    ip_address: str | None = None,
) -> tuple[User, str, int, str, str]:
    normalized_email = email.strip().lower()
    existing = db.execute(
        select(User).where(func.lower(User.email) == normalized_email)
    ).scalar_one_or_none()
    if existing is not None:
        raise AppError(
            code="EMAIL_ALREADY_EXISTS",
            message="An account with this email address already exists.",
            status_code=409,
        )

    # Always force 'student' role regardless of any client payload (mass-assignment protection)
    user = User(
        email=normalized_email,
        password_hash=hash_password(password),
        full_name=full_name,
        role="student",
        preferred_language=preferred_language,
        is_active=True,
        is_email_verified=False,
        last_login_at=datetime.now(UTC),
    )
    db.add(user)
    db.flush()

    verify_token = _create_email_verification_token(db, user)
    access_token, expires_in, refresh_raw, csrf_token, _sess = _issue_session_tokens(
        db, user=user, user_agent=user_agent, ip_address=ip_address
    )
    db.commit()
    db.refresh(user)

    send_verification_email(to_email=user.email, full_name=user.full_name, token=verify_token)
    return user, access_token, expires_in, refresh_raw, csrf_token


def login_user(
    db: Session,
    *,
    email: str,
    password: str,
    user_agent: str | None = None,
    ip_address: str | None = None,
) -> tuple[User, str, int, str, str]:
    normalized_email = email.strip().lower()
    user = db.execute(
        select(User).where(func.lower(User.email) == normalized_email)
    ).scalar_one_or_none()

    if user is None:
        verify_dummy_password(password)
        raise AppError(
            code="INVALID_CREDENTIALS",
            message="Invalid email or password.",
            status_code=401,
        )

    now = datetime.now(UTC)
    if is_account_locked(user, now):
        retry_seconds = max(1, int((user.locked_until - now).total_seconds()))  # type: ignore[operator]
        raise AppError(
            code="ACCOUNT_LOCKED",
            message="Account temporarily locked due to repeated failed sign-in attempts.",
            status_code=423,
            details={"retry_after_seconds": retry_seconds},
        )

    if not verify_password(password, user.password_hash):
        record_failed_login(user, now)
        db.commit()
        raise AppError(
            code="INVALID_CREDENTIALS",
            message="Invalid email or password.",
            status_code=401,
        )

    if not user.is_active:
        raise AppError(
            code="ACCOUNT_DISABLED",
            message="This account is inactive. Please contact support.",
            status_code=403,
        )

    clear_failed_logins(user)
    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    user.last_login_at = now

    access_token, expires_in, refresh_raw, csrf_token, _sess = _issue_session_tokens(
        db, user=user, user_agent=user_agent, ip_address=ip_address
    )
    db.commit()
    db.refresh(user)
    return user, access_token, expires_in, refresh_raw, csrf_token


def refresh_session_tokens(
    db: Session,
    *,
    refresh_raw: str,
    presented_csrf_token: str | None = None,
    user_agent: str | None = None,
    ip_address: str | None = None,
) -> tuple[User, str, int, str, str]:
    now = datetime.now(UTC)
    token_hash = sha256_hex(refresh_raw)
    session_row = db.execute(
        select(UserSession).where(UserSession.refresh_token_hash == token_hash)
    ).scalar_one_or_none()

    if session_row is None:
        raise AppError(
            code="INVALID_REFRESH_TOKEN",
            message="Refresh session is invalid or expired.",
            status_code=401,
        )

    if presented_csrf_token is not None:
        expected_csrf = compute_csrf_token(
            session_id=session_row.id, csrf_secret=session_row.csrf_secret
        )
        if not verify_csrf_token_constant_time(presented_csrf_token, expected_csrf):
            raise AppError(
                code="CSRF_VALIDATION_FAILED",
                message="CSRF token does not match the active session.",
                status_code=403,
            )

    # Reuse detection: if an already-revoked token is replayed, revoke the ENTIRE token family.
    if session_row.revoked_at is not None:
        db.execute(
            update(UserSession)
            .where(
                UserSession.token_family_id == session_row.token_family_id,
                UserSession.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        db.commit()
        raise AppError(
            code="REFRESH_TOKEN_REUSED",
            message="Session invalidated for security reasons. Please sign in again.",
            status_code=401,
        )

    if session_row.expires_at <= now:
        session_row.revoked_at = now
        db.commit()
        raise AppError(
            code="REFRESH_TOKEN_EXPIRED",
            message="Session has expired. Please sign in again.",
            status_code=401,
        )

    user = db.get(User, session_row.user_id)
    if user is None or not user.is_active:
        session_row.revoked_at = now
        db.commit()
        raise AppError(
            code="ACCOUNT_DISABLED",
            message="Account is no longer active.",
            status_code=401,
        )

    session_row.revoked_at = now
    access_token, expires_in, new_refresh_raw, csrf_token, _new_sess = _issue_session_tokens(
        db,
        user=user,
        token_family_id=session_row.token_family_id,
        user_agent=user_agent,
        ip_address=ip_address,
    )
    db.commit()
    return user, access_token, expires_in, new_refresh_raw, csrf_token


def revoke_session_by_refresh_token(db: Session, *, refresh_raw: str | None) -> None:
    if not refresh_raw:
        return
    token_hash = sha256_hex(refresh_raw)
    db.execute(
        update(UserSession)
        .where(UserSession.refresh_token_hash == token_hash, UserSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
    db.commit()


def revoke_all_user_sessions(
    db: Session, *, user_id: uuid.UUID, except_session_id: uuid.UUID | None = None
) -> None:
    stmt = update(UserSession).where(
        UserSession.user_id == user_id, UserSession.revoked_at.is_(None)
    )
    if except_session_id is not None:
        stmt = stmt.where(UserSession.id != except_session_id)
    db.execute(stmt.values(revoked_at=datetime.now(UTC)))
    db.commit()


def change_password(
    db: Session,
    *,
    user: User,
    current_password: str,
    new_password: str,
    current_session_id: uuid.UUID | None = None,
) -> None:
    if not verify_password(current_password, user.password_hash):
        raise AppError(
            code="INVALID_CURRENT_PASSWORD",
            message="Current password is incorrect.",
            status_code=400,
        )
    if current_password == new_password:
        raise AppError(
            code="PASSWORD_UNCHANGED",
            message="New password must be different from your current password.",
            status_code=400,
        )
    user.password_hash = hash_password(new_password)
    clear_failed_logins(user)
    db.flush()
    revoke_all_user_sessions(db, user_id=user.id, except_session_id=current_session_id)


def request_password_reset(db: Session, *, email: str) -> None:
    """Anti-enumeration: silently succeeds even when no matching account exists."""
    normalized = email.strip().lower()
    user = db.execute(
        select(User).where(func.lower(User.email) == normalized, User.is_active.is_(True))
    ).scalar_one_or_none()
    if user is None:
        return
    token = _create_password_reset_token(db, user)
    db.commit()
    send_password_reset_email(to_email=user.email, full_name=user.full_name, token=token)


def reset_password(db: Session, *, token: str, new_password: str) -> None:
    now = datetime.now(UTC)
    row = db.execute(
        select(PasswordResetToken).where(PasswordResetToken.token_hash == sha256_hex(token))
    ).scalar_one_or_none()
    if row is None or row.used_at is not None or row.expires_at <= now:
        raise AppError(
            code="INVALID_RESET_TOKEN",
            message="Password reset link is invalid or has expired.",
            status_code=400,
        )
    user = db.get(User, row.user_id)
    if user is None or not user.is_active:
        raise AppError(
            code="INVALID_RESET_TOKEN",
            message="Password reset link is invalid or has expired.",
            status_code=400,
        )
    row.used_at = now
    user.password_hash = hash_password(new_password)
    clear_failed_logins(user)
    db.execute(
        update(UserSession)
        .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    db.commit()


def verify_email_token(db: Session, *, token: str) -> None:
    now = datetime.now(UTC)
    row = db.execute(
        select(EmailVerificationToken).where(
            EmailVerificationToken.token_hash == sha256_hex(token)
        )
    ).scalar_one_or_none()
    if row is None or row.used_at is not None or row.expires_at <= now:
        raise AppError(
            code="INVALID_VERIFICATION_TOKEN",
            message="Email verification link is invalid or has expired.",
            status_code=400,
        )
    user = db.get(User, row.user_id)
    if user is None:
        raise AppError(
            code="INVALID_VERIFICATION_TOKEN",
            message="Email verification link is invalid or has expired.",
            status_code=400,
        )
    row.used_at = now
    user.is_email_verified = True
    db.commit()


def resend_verification_email(db: Session, *, user: User) -> bool:
    if user.is_email_verified:
        return False
    token = _create_email_verification_token(db, user)
    db.commit()
    send_verification_email(to_email=user.email, full_name=user.full_name, token=token)
    return True
