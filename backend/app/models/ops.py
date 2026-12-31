"""Operations, durable queue, API cache, quota ledger, and link-check models (4 tables)."""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    desc,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import CreatedAtMixin, TimestampMixin, UUIDPrimaryKeyMixin


class BackgroundJob(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "background_jobs"
    __table_args__ = (
        CheckConstraint(
            "job_type IN ('verify_and_extract_syllabus', 'discover_resources', "
            "'sync_playlist', 'embed_entities', 'analyze_coverage', "
            "'enrich_book', 'check_resource_links', "
            "'generate_subject_resources', 'discover_supplementary_resources')",
            name="ck_background_jobs_type",
        ),
        CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed', 'cancelled')",
            name="ck_background_jobs_status",
        ),
        CheckConstraint("progress_percent BETWEEN 0 AND 100", name="ck_background_jobs_progress"),
        CheckConstraint("max_attempts >= 1", name="ck_background_jobs_max_attempts"),
        CheckConstraint(
            "attempts >= 0 AND attempts <= max_attempts",
            name="ck_background_jobs_attempts_range",
        ),
        Index(
            "ix_background_jobs_queued_poll",
            "status",
            desc("priority"),
            "next_run_at",
            postgresql_where=text("status = 'queued'"),
        ),
    )

    job_type: Mapped[str] = mapped_column(String(60), nullable=False)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'queued'")
    )
    priority: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("3"))
    next_run_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    locked_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    progress_percent: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, server_default=text("0")
    )
    requested_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ApiCache(CreatedAtMixin, Base):
    __tablename__ = "api_cache"
    __table_args__ = (
        CheckConstraint(
            "provider IN ('gemini', 'youtube', 'google_books', 'open_library')",
            name="ck_api_cache_provider",
        ),
        CheckConstraint("hit_count >= 0", name="ck_api_cache_hit_count_nonneg"),
        Index("ix_api_cache_expires_at", "expires_at"),
    )

    cache_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    provider: Mapped[str] = mapped_column(String(30), nullable=False)
    response_json: Mapped[dict[str, Any] | list[Any]] = mapped_column(JSONB, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    hit_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))


class ApiQuotaUsage(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "api_quota_usage"
    __table_args__ = (
        UniqueConstraint("provider", "usage_date", name="uq_api_quota_provider_date"),
        CheckConstraint(
            "provider IN ('youtube_pool', 'youtube_search', 'youtube_general', "
            "'gemini_llm', 'gemini_embed', 'google_books')",
            name="ck_api_quota_provider",
        ),
        CheckConstraint("units_used >= 0", name="ck_api_quota_units_nonneg"),
        CheckConstraint(
            "soft_limit > 0 AND hard_limit >= soft_limit",
            name="ck_api_quota_limits",
        ),
    )

    provider: Mapped[str] = mapped_column(String(30), nullable=False)
    usage_date: Mapped[date] = mapped_column(Date, nullable=False)
    units_used: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    soft_limit: Mapped[int] = mapped_column(Integer, nullable=False)
    hard_limit: Mapped[int] = mapped_column(Integer, nullable=False)


class LinkCheckLog(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "link_check_logs"
    __table_args__ = (
        Index("ix_link_check_logs_resource_checked", "resource_id", desc("checked_at")),
    )

    resource_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("resources.id", ondelete="CASCADE"), nullable=False
    )
    http_status: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    final_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    checked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
