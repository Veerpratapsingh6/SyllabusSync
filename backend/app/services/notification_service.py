"""Database-backed user notification service with strict ownership isolation."""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import desc, func, select, update
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.models.community import Notification
from app.models.user import User


def create_notification(
    db: Session,
    *,
    user_id: uuid.UUID | None,
    notif_type: str,
    title: str,
    message: str,
    link_path: str | None = None,
    metadata_json: dict[str, Any] | None = None,
) -> Notification | None:
    """Create a notification row inside the caller's transaction (no commit)."""
    if user_id is None:
        return None
    row = Notification(
        user_id=user_id,
        type=notif_type[:60],
        title=title[:200],
        message=message,
        link_path=link_path[:320] if link_path else None,
        metadata_json=metadata_json,
        is_read=False,
    )
    db.add(row)
    db.flush()
    return row


def list_notifications(
    db: Session,
    *,
    user: User,
    unread_only: bool = False,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[Notification], int, int]:
    base = select(Notification).where(Notification.user_id == user.id)
    if unread_only:
        base = base.where(Notification.is_read.is_(False))

    total = int(db.execute(select(func.count()).select_from(base.subquery())).scalar_one())
    unread_count = int(
        db.execute(
            select(func.count())
            .select_from(Notification)
            .where(Notification.user_id == user.id, Notification.is_read.is_(False))
        ).scalar_one()
    )
    items = list(
        db.execute(
            base.order_by(desc(Notification.created_at))
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .scalars()
        .all()
    )
    return items, total, unread_count


def mark_read(db: Session, *, user: User, notification_id: uuid.UUID) -> Notification:
    row = db.get(Notification, notification_id)
    if row is None or row.user_id != user.id:
        raise AppError(code="NOT_FOUND", message="Notification not found.", status_code=404)
    if not row.is_read:
        row.is_read = True
        row.read_at = datetime.now(UTC)
        db.commit()
        db.refresh(row)
    return row


def mark_all_read(db: Session, *, user: User) -> int:
    result = db.execute(
        update(Notification)
        .where(Notification.user_id == user.id, Notification.is_read.is_(False))
        .values(is_read=True, read_at=datetime.now(UTC))
    )
    db.commit()
    return int(result.rowcount or 0)
