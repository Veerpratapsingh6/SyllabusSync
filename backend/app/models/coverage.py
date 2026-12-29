"""Evidence-based syllabus coverage model with independent AI and human planes (1 table)."""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import TimestampMixin, UUIDPrimaryKeyMixin
from app.models.constants import NIL_UUID


class CoverageEvidence(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "coverage_evidence"
    __table_args__ = (
        ForeignKeyConstraint(
            ["topic_id", "subtopic_id"],
            ["subtopics.topic_id", "subtopics.id"],
            ondelete="RESTRICT",
            name="fk_coverage_evidence_topic_subtopic",
        ),
        CheckConstraint(
            "evidence_tier IN ('tier1_transcript_verified', 'tier1_transcript_unverified', "
            "'official_syllabus_toc', 'tier2_chapters_description', "
            "'tier3_title_metadata_only', 'none_insufficient')",
            name="ck_coverage_evidence_tier",
        ),
        CheckConstraint(
            "ai_coverage_status IN ('fully_covered', 'partially_covered', "
            "'missing', 'unknown_not_verified')",
            name="ck_coverage_ai_status",
        ),
        CheckConstraint(
            "human_verification_status IN ('unverified', 'confirmed', 'corrected', 'disputed')",
            name="ck_coverage_human_status",
        ),
        CheckConstraint(
            "human_corrected_status IS NULL OR human_corrected_status IN "
            "('fully_covered', 'partially_covered', 'missing', 'unknown_not_verified')",
            name="ck_coverage_human_corrected_status_enum",
        ),
        CheckConstraint(
            "ai_confidence_score >= 0 AND ai_confidence_score <= 1",
            name="ck_coverage_ai_confidence",
        ),
        CheckConstraint(
            "semantic_similarity_score IS NULL OR "
            "(semantic_similarity_score >= 0 AND semantic_similarity_score <= 1)",
            name="ck_coverage_semantic_similarity",
        ),
        CheckConstraint(
            "timestamp_end_sec IS NULL OR timestamp_start_sec IS NULL OR "
            "timestamp_end_sec >= timestamp_start_sec",
            name="ck_coverage_timestamp_order",
        ),
        CheckConstraint(
            "superseded_by_id IS DISTINCT FROM id",
            name="ck_coverage_no_self_supersede",
        ),
        # Evidence Ladder DB guardrails (absence of evidence != missing content)
        CheckConstraint(
            "ai_coverage_status <> 'fully_covered' OR evidence_tier IN "
            "('tier1_transcript_verified', 'tier1_transcript_unverified')",
            name="ck_coverage_full_requires_tier1",
        ),
        CheckConstraint(
            "ai_coverage_status <> 'missing' OR evidence_tier IN "
            "('tier1_transcript_verified', 'tier1_transcript_unverified', 'official_syllabus_toc')",
            name="ck_coverage_missing_requires_inspectable",
        ),
        CheckConstraint(
            "ai_coverage_status <> 'partially_covered' OR evidence_tier NOT IN "
            "('tier3_title_metadata_only', 'none_insufficient')",
            name="ck_coverage_partial_blocks_weak_tier",
        ),
        # Human verification consistency guardrails
        CheckConstraint(
            "(human_verification_status = 'corrected') = (human_corrected_status IS NOT NULL)",
            name="ck_coverage_corrected_requires_status",
        ),
        CheckConstraint(
            "(human_verification_status = 'unverified') = (human_verified_at IS NULL)",
            name="ck_coverage_verified_at_matches_status",
        ),
        CheckConstraint(
            "human_verification_status <> 'disputed' OR "
            "(human_correction_note IS NOT NULL AND length(trim(human_correction_note)) > 0)",
            name="ck_coverage_disputed_requires_note",
        ),
        Index(
            "uq_cov_current",
            "topic_id",
            text(f"COALESCE(subtopic_id, '{NIL_UUID}'::uuid)"),
            "resource_id",
            text(f"COALESCE(video_resource_id, '{NIL_UUID}'::uuid)"),
            unique=True,
            postgresql_where=text("is_current = true"),
        ),
        Index(
            "ix_coverage_topic_current_status",
            "topic_id",
            "is_current",
            "ai_coverage_status",
        ),
        Index("ix_coverage_resource_topic_current", "resource_id", "topic_id", "is_current"),
        Index("ix_coverage_human_verification", "human_verification_status"),
    )

    topic_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("topics.id", ondelete="CASCADE"), nullable=False
    )
    subtopic_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    resource_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("resources.id", ondelete="CASCADE"), nullable=False
    )
    video_resource_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("resources.id", ondelete="SET NULL"), nullable=True
    )
    # --- IMMUTABLE AI COVERAGE PLANE (protected by DB trigger) ---
    evidence_tier: Mapped[str] = mapped_column(String(40), nullable=False)
    ai_coverage_status: Mapped[str] = mapped_column(String(30), nullable=False)
    coverage_reason_code: Mapped[str] = mapped_column(String(64), nullable=False)
    ai_confidence_score: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    semantic_similarity_score: Mapped[Decimal | None] = mapped_column(Numeric(4, 3), nullable=True)
    timestamp_start_sec: Mapped[int | None] = mapped_column(Integer, nullable=True)
    timestamp_end_sec: Mapped[int | None] = mapped_column(Integer, nullable=True)
    transcript_excerpt: Mapped[str | None] = mapped_column(Text, nullable=True)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    analysis_model: Mapped[str] = mapped_column(String(80), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(40), nullable=False)
    evidence_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    # --- SUPERSESSION HISTORY ---
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    superseded_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("coverage_evidence.id", ondelete="SET NULL"), nullable=True
    )
    # --- HUMAN VERIFICATION PLANE (never overwrites AI columns) ---
    human_verification_status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'unverified'")
    )
    human_corrected_status: Mapped[str | None] = mapped_column(String(30), nullable=True)
    human_verified_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    human_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    human_correction_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    pending_human_recheck: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )

    @property
    def effective_coverage_status(self) -> str:
        """Read-only display helper combining AI verdict with any human correction."""
        if self.human_verification_status == "corrected" and self.human_corrected_status:
            return self.human_corrected_status
        return self.ai_coverage_status
