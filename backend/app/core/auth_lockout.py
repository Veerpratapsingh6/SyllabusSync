"""Progressive brute-force account lockout helpers."""

from datetime import UTC, datetime, timedelta

from app.config import get_settings
from app.models.user import User


def is_account_locked(user: User, now: datetime | None = None) -> bool:
    current = now or datetime.now(UTC)
    return user.locked_until is not None and user.locked_until > current


def record_failed_login(user: User, now: datetime | None = None) -> None:
    settings = get_settings()
    current = now or datetime.now(UTC)
    user.failed_login_attempts = (user.failed_login_attempts or 0) + 1
    if user.failed_login_attempts >= settings.lockout_threshold:
        multiplier = 4 if user.failed_login_attempts >= settings.lockout_threshold + 3 else 1
        user.locked_until = current + timedelta(minutes=settings.lockout_minutes * multiplier)


def clear_failed_logins(user: User) -> None:
    user.failed_login_attempts = 0
    user.locked_until = None
