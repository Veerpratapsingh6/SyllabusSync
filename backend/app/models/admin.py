"""Append-only administrative activity log model (1 table)."""

import uuid
from typing import Any

from sqlalchemy import ForeignKey, Index, String, Text, desc
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import CreatedAtMixin, UUIDPrimaryKeyMixin


class AdminActivityLog(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Immutable audit log — DB trigger blocks all UPDATE and DELETE operations."""

    __tablename__ = "admin_activity_logs"
    __table_args__ = (
        Index("ix_admin_activity_logs_entity", "entity_type", "entity_id"),
        Index("ix_admin_activity_logs_actor_created", "actor_user_id", desc("created_at")),
        Index("ix_admin_activity_logs_created", desc("created_at")),
    )

    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    action: Mapped[str] = mapped_column(String(120), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(80), nullable=False)
    entity_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    before_snapshot_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    after_snapshot_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    ip_address_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(Text, nullable=True)
