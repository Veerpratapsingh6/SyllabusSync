"""Student personal plane ORM models — decoupled from AI coverage (5 tables)."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import TimestampMixin, UUIDPrimaryKeyMixin
from app.models.constants import NIL_UUID


class UserProgress(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "user_progress"
    __table_args__ = (
        ForeignKeyConstraint(
            ["topic_id", "subtopic_id"],
            ["subtopics.topic_id", "subtopics.id"],
            ondelete="RESTRICT",
            name="fk_user_progress_topic_subtopic",
        ),
        CheckConstraint(
            "status IN ('not_started', 'in_progress', 'completed', 'needs_revision')",
            name="ck_user_progress_status",
        ),
        CheckConstraint(
            "completion_percent BETWEEN 0 AND 100",
            name="ck_user_progress_completion_range",
        ),
        CheckConstraint(
            "confidence_self_rating IS NULL OR confidence_self_rating BETWEEN 1 AND 5",
            name="ck_user_progress_self_rating",
        ),
        CheckConstraint(
            "status <> 'completed' OR completion_percent = 100",
            name="ck_user_progress_completed_100",
        ),
        Index(
            "uq_user_progress",
            "user_id",
            "topic_id",
            text(f"COALESCE(subtopic_id, '{NIL_UUID}'::uuid)"),
            unique=True,
        ),
        Index("ix_user_progress_user_version", "user_id", "syllabus_version_id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    syllabus_version_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("syllabus_versions.id", ondelete="RESTRICT"), nullable=False
    )
    topic_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("topics.id", ondelete="CASCADE"), nullable=False
    )
    subtopic_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, server_default=text("'not_started'")
    )
    completion_percent: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, server_default=text("0")
    )
    confidence_self_rating: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    personal_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_studied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class StudyPlan(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "study_plans"
    __table_args__ = (
        CheckConstraint(
            "preferred_language IN ('en', 'hi', 'both')",
            name="ck_study_plans_language",
        ),
        CheckConstraint(
            "difficulty_preference IN ('beginner', 'balanced', 'intensive')",
            name="ck_study_plans_difficulty",
        ),
        CheckConstraint(
            "status IN ('active', 'paused', 'completed', 'archived')",
            name="ck_study_plans_status",
        ),
        CheckConstraint(
            "target_completion_date >= start_date",
            name="ck_study_plans_date_order",
        ),
        CheckConstraint(
            "daily_study_hours > 0 AND daily_study_hours <= 16",
            name="ck_study_plans_daily_hours",
        ),
        CheckConstraint("version_number >= 1", name="ck_study_plans_version_pos"),
        Index("ix_study_plans_user_status", "user_id", "status"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    syllabus_version_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("syllabus_versions.id", ondelete="RESTRICT"), nullable=False
    )
    subject_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("subjects.id", ondelete="RESTRICT"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    daily_study_hours: Mapped[Decimal] = mapped_column(Numeric(4, 2), nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    target_completion_date: Mapped[date] = mapped_column(Date, nullable=False)
    preferred_language: Mapped[str] = mapped_column(
        String(10), nullable=False, server_default=text("'en'")
    )
    difficulty_preference: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'balanced'")
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'active'"))
    generation_meta_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))


class StudyPlanTask(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "study_plan_tasks"
    __table_args__ = (
        ForeignKeyConstraint(
            ["topic_id", "subtopic_id"],
            ["subtopics.topic_id", "subtopics.id"],
            ondelete="RESTRICT",
            name="fk_study_plan_tasks_topic_subtopic",
        ),
        CheckConstraint(
            "task_type IN ('learn', 'practice', 'revision', 'buffer')",
            name="ck_study_plan_tasks_type",
        ),
        CheckConstraint("estimated_minutes > 0", name="ck_study_plan_tasks_minutes_pos"),
        CheckConstraint("week_number >= 1", name="ck_study_plan_tasks_week_pos"),
        Index("ix_study_plan_tasks_plan_date", "study_plan_id", "scheduled_date"),
        Index("ix_study_plan_tasks_plan_completed", "study_plan_id", "is_completed"),
    )

    study_plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("study_plans.id", ondelete="CASCADE"), nullable=False
    )
    topic_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("topics.id", ondelete="RESTRICT"), nullable=False
    )
    subtopic_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    recommended_resource_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("resources.id", ondelete="SET NULL"), nullable=True
    )
    task_type: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'learn'")
    )
    scheduled_date: Mapped[date] = mapped_column(Date, nullable=False)
    week_number: Mapped[int] = mapped_column(Integer, nullable=False)
    estimated_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    is_completed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class Bookmark(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "bookmarks"
    __table_args__ = (
        Index(
            "uq_bookmarks",
            "user_id",
            "resource_id",
            text(f"COALESCE(topic_id, '{NIL_UUID}'::uuid)"),
            unique=True,
        ),
        Index("ix_bookmarks_user_id", "user_id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    resource_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("resources.id", ondelete="CASCADE"), nullable=False
    )
    topic_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("topics.id", ondelete="SET NULL"), nullable=True
    )
    note: Mapped[str | None] = mapped_column(Text, nullable=True)


class SavedPlaylistComparison(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "saved_playlist_comparisons"
    __table_args__ = (
        CheckConstraint(
            "array_length(playlist_resource_ids, 1) BETWEEN 2 AND 6",
            name="ck_saved_comparisons_count",
        ),
        Index("ix_saved_comparisons_user_subject", "user_id", "subject_id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    subject_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    playlist_resource_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(UUID(as_uuid=True)), nullable=False
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
