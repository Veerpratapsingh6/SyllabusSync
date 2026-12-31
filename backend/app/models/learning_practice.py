"""Phase G smart learning models: study aids, practice bank, and attempts (3 tables)."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    Text,
    desc,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import TimestampMixin, UUIDPrimaryKeyMixin
from app.models.constants import NIL_UUID


class TopicStudyAid(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "topic_study_aids"
    __table_args__ = (
        CheckConstraint(
            "aid_type IN ('explain', 'notes', 'summary')",
            name="ck_topic_study_aids_type",
        ),
        CheckConstraint(
            "difficulty IN ('beginner', 'intermediate', 'exam_ready')",
            name="ck_topic_study_aids_difficulty",
        ),
        CheckConstraint(
            "language IN ('en', 'hi', 'both')",
            name="ck_topic_study_aids_language",
        ),
        CheckConstraint(
            "grounding_mode IN ('transcript_grounded', 'syllabus_only')",
            name="ck_topic_study_aids_grounding",
        ),
        Index(
            "uq_topic_study_aids_scope",
            "topic_id",
            text(f"COALESCE(owner_user_id, '{NIL_UUID}'::uuid)"),
            "aid_type",
            "difficulty",
            "language",
            unique=True,
        ),
        Index("ix_topic_study_aids_topic_owner", "topic_id", "owner_user_id"),
    )

    topic_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("topics.id", ondelete="CASCADE"), nullable=False
    )
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )
    aid_type: Mapped[str] = mapped_column(String(20), nullable=False)
    difficulty: Mapped[str] = mapped_column(String(20), nullable=False)
    language: Mapped[str] = mapped_column(String(10), nullable=False)
    content_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    grounding_mode: Mapped[str] = mapped_column(String(30), nullable=False)
    grounding_sources_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    model_name: Mapped[str] = mapped_column(String(80), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(40), nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)


class PracticeQuestion(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "practice_questions"
    __table_args__ = (
        CheckConstraint(
            "difficulty IN ('beginner', 'intermediate', 'exam_ready')",
            name="ck_practice_questions_difficulty",
        ),
        CheckConstraint(
            "language IN ('en', 'hi')",
            name="ck_practice_questions_language",
        ),
        CheckConstraint(
            "correct_option_index BETWEEN 0 AND 3",
            name="ck_practice_questions_answer_idx",
        ),
        CheckConstraint(
            "grounding_mode IN ('transcript_grounded', 'syllabus_only')",
            name="ck_practice_questions_grounding",
        ),
        CheckConstraint(
            "jsonb_array_length(options_json) = 4",
            name="ck_practice_questions_four_options",
        ),
        Index(
            "uq_practice_questions_topic_owner_stem",
            "topic_id",
            text(f"COALESCE(owner_user_id, '{NIL_UUID}'::uuid)"),
            "stem_hash",
            unique=True,
        ),
        Index("ix_practice_questions_topic_owner", "topic_id", "owner_user_id"),
    )

    topic_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("topics.id", ondelete="CASCADE"), nullable=False
    )
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )
    difficulty: Mapped[str] = mapped_column(String(20), nullable=False)
    language: Mapped[str] = mapped_column(String(10), nullable=False)
    stem: Mapped[str] = mapped_column(Text, nullable=False)
    stem_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    options_json: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    correct_option_index: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    grounding_mode: Mapped[str] = mapped_column(String(30), nullable=False)
    source_reference: Mapped[str | None] = mapped_column(Text, nullable=True)
    model_name: Mapped[str] = mapped_column(String(80), nullable=False)


class PracticeAttempt(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "practice_attempts"
    __table_args__ = (
        CheckConstraint(
            "total_questions > 0 AND score >= 0 AND score <= total_questions",
            name="ck_practice_attempts_score_range",
        ),
        Index(
            "ix_practice_attempts_user_topic_time",
            "user_id",
            "topic_id",
            desc("submitted_at"),
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    topic_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("topics.id", ondelete="CASCADE"), nullable=False
    )
    score: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    total_questions: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    answers_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
