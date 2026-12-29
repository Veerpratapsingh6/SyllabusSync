"""Append-only administrative activity log helper."""

import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.core.security import hash_ip_address
from app.models.admin import AdminActivityLog
from app.models.user import User


def record_admin_action(
    db: Session,
    *,
    actor: User,
    action: str,
    entity_type: str,
    entity_id: uuid.UUID | None,
    before_snapshot: dict[str, Any] | None = None,
    after_snapshot: dict[str, Any] | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> AdminActivityLog:
    entry = AdminActivityLog(
        actor_user_id=actor.id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        before_snapshot_json=before_snapshot,
        after_snapshot_json=after_snapshot,
        ip_address_hash=hash_ip_address(ip_address),
        user_agent=user_agent[:512] if user_agent else None,
    )
    db.add(entry)
    db.flush()
    return entry
