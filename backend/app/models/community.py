"""Community reviews, reports, contributor submissions, and notifications (4 tables)."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    desc,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import TimestampMixin, UUIDPrimaryKeyMixin


class ResourceReview(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "resource_reviews"
    __table_args__ = (
        UniqueConstraint("resource_id", "user_id", name="uq_resource_reviews_res_user"),
        CheckConstraint("rating BETWEEN 1 AND 5", name="ck_resource_reviews_rating"),
        CheckConstraint(
            "language_accuracy_rating IS NULL OR language_accuracy_rating BETWEEN 1 AND 5",
            name="ck_resource_reviews_lang_rating",
        ),
        CheckConstraint(
            "syllabus_relevance_rating IS NULL OR syllabus_relevance_rating BETWEEN 1 AND 5",
            name="ck_resource_reviews_rel_rating",
        ),
        CheckConstraint(
            "moderation_status IN ('published', 'flagged', 'hidden', 'removed')",
            name="ck_resource_reviews_mod_status",
        ),
        CheckConstraint("helpful_count >= 0", name="ck_resource_reviews_helpful_nonneg"),
        Index("ix_resource_reviews_resource_mod", "resource_id", "moderation_status"),
    )

    resource_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("resources.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    topic_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("topics.id", ondelete="SET NULL"), nullable=True
    )
    rating: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    review_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    language_accuracy_rating: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    syllabus_relevance_rating: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    moderation_status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'published'")
    )
    helpful_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))


class ResourceReport(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "resource_reports"
    __table_args__ = (
        CheckConstraint(
            "report_type IN ('broken_link', 'incorrect_content', 'misleading_coverage', "
            "'copyright_violation', 'spam', 'wrong_language', 'other')",
            name="ck_resource_reports_type",
        ),
        CheckConstraint(
            "status IN ('open', 'in_review', 'resolved', 'dismissed')",
            name="ck_resource_reports_status",
        ),
        CheckConstraint(
            "evidence_url IS NULL OR evidence_url ~* '^https?://'",
            name="ck_resource_reports_url_scheme",
        ),
        Index("ix_resource_reports_status_created", "status", desc("created_at")),
        Index("ix_resource_reports_resource_id", "resource_id"),
    )

    resource_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("resources.id", ondelete="CASCADE"), nullable=False
    )
    reporter_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    report_type: Mapped[str] = mapped_column(String(30), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'open'"))
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    resolution_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ContributorSubmission(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "contributor_submissions"
    __table_args__ = (
        CheckConstraint(
            "submission_type IN ('new_resource', 'missing_topic_resource', "
            "'metadata_correction', 'coverage_correction', 'transcript_submission', "
            "'syllabus_suggestion')",
            name="ck_contrib_sub_type",
        ),
        CheckConstraint(
            "status IN ('pending', 'under_review', 'approved', 'rejected', 'needs_changes')",
            name="ck_contrib_sub_status",
        ),
        CheckConstraint(
            "duplicate_of_submission_id IS DISTINCT FROM id",
            name="ck_contrib_sub_no_self_dup",
        ),
        Index(
            "ix_contrib_sub_status_type_created",
            "status",
            "submission_type",
            desc("created_at"),
        ),
        Index("ix_contrib_sub_submitted_by", "submitted_by"),
    )

    submitted_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    submission_type: Mapped[str] = mapped_column(String(40), nullable=False)
    target_resource_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("resources.id", ondelete="SET NULL"), nullable=True
    )
    target_topic_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("topics.id", ondelete="SET NULL"), nullable=True
    )
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'pending'")
    )
    reviewer_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duplicate_of_submission_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("contributor_submissions.id", ondelete="SET NULL"),
        nullable=True,
    )


class Notification(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "notifications"
    __table_args__ = (
        Index("ix_notifications_user_read_created", "user_id", "is_read", desc("created_at")),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    type: Mapped[str] = mapped_column(String(60), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    link_path: Mapped[str | None] = mapped_column(String(320), nullable=True)
    metadata_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    is_read: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
