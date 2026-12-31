"""User-scoped subject selections, generation runs, and 4-state recommendations (5 tables)."""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    desc,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import TimestampMixin, UUIDPrimaryKeyMixin


class UserSelectedSubject(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "user_selected_subjects"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "syllabus_version_id",
            "subject_id",
            name="uq_user_selected_subjects_user_ver_subj",
        ),
        CheckConstraint("priority_order >= 0", name="ck_user_selected_subjects_prio_nonneg"),
        Index("ix_user_selected_subjects_user_version", "user_id", "syllabus_version_id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    syllabus_version_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("syllabus_versions.id", ondelete="CASCADE"), nullable=False
    )
    subject_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False
    )
    priority_order: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )


class ResourceGenerationRun(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "resource_generation_runs"
    __table_args__ = (
        CheckConstraint(
            "preferred_language IN ('en', 'hi', 'both')",
            name="ck_res_gen_runs_language",
        ),
        CheckConstraint(
            "status IN ('queued', 'running', 'completed', 'partial', 'failed', 'quota_limited')",
            name="ck_res_gen_runs_status",
        ),
        CheckConstraint(
            "total_subjects >= 0 AND completed_subjects >= 0 AND failed_subjects >= 0 "
            "AND quota_limited_subjects >= 0 AND youtube_units_used >= 0",
            name="ck_res_gen_runs_counts_nonneg",
        ),
        Index("ix_res_gen_runs_user_created", "user_id", desc("created_at")),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    syllabus_version_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("syllabus_versions.id", ondelete="CASCADE"), nullable=False
    )
    preferred_language: Mapped[str] = mapped_column(
        String(10), nullable=False, server_default=text("'en'")
    )
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, server_default=text("'queued'")
    )
    total_subjects: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    completed_subjects: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    failed_subjects: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    quota_limited_subjects: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    youtube_units_used: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    error_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ResourceGenerationSubjectItem(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "resource_generation_subject_items"
    __table_args__ = (
        UniqueConstraint("run_id", "subject_id", name="uq_res_gen_items_run_subject"),
        CheckConstraint(
            "status IN ('queued', 'running', 'completed', 'partial', 'failed', 'quota_limited')",
            name="ck_res_gen_items_status",
        ),
        CheckConstraint(
            "stage IN ('queued', 'discovering_playlists', 'syncing_videos', "
            "'mapping_topics', 'discovering_supplementary', 'checking_links', "
            "'completed', 'interrupted')",
            name="ck_res_gen_items_stage",
        ),
        CheckConstraint("youtube_units_used >= 0", name="ck_res_gen_items_units_nonneg"),
        Index("ix_res_gen_items_run_status", "run_id", "status"),
    )

    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("resource_generation_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    subject_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False
    )
    background_job_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("background_jobs.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, server_default=text("'queued'")
    )
    stage: Mapped[str] = mapped_column(
        String(40), nullable=False, server_default=text("'queued'")
    )
    youtube_units_used: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    primary_playlist_resource_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("resources.id", ondelete="SET NULL"), nullable=True
    )
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SubjectPlaylistCandidate(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "subject_playlist_candidates"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "subject_id",
            "preferred_language",
            "playlist_resource_id",
            name="uq_subj_pl_cand_ctx_playlist",
        ),
        CheckConstraint(
            "preferred_language IN ('en', 'hi', 'both')",
            name="ck_subj_pl_cand_language",
        ),
        CheckConstraint("rank_position >= 1", name="ck_subj_pl_cand_rank_pos"),
        CheckConstraint(
            "verified_topic_count >= 0 AND candidate_topic_count >= 0 AND total_topics >= 0",
            name="ck_subj_pl_cand_counts_nonneg",
        ),
        CheckConstraint(
            "coverage_score >= 0 AND coverage_score <= 100",
            name="ck_subj_pl_cand_score_range",
        ),
        Index(
            "uq_subject_playlist_primary_per_ctx",
            "user_id",
            "subject_id",
            "preferred_language",
            unique=True,
            postgresql_where=text("is_primary = true"),
        ),
        Index(
            "ix_subj_pl_cand_lookup",
            "user_id",
            "subject_id",
            "preferred_language",
            "rank_position",
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    syllabus_version_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("syllabus_versions.id", ondelete="CASCADE"), nullable=False
    )
    subject_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False
    )
    preferred_language: Mapped[str] = mapped_column(
        String(10), nullable=False, server_default=text("'en'")
    )
    generation_run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("resource_generation_runs.id", ondelete="SET NULL"),
        nullable=True,
    )
    playlist_resource_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("resources.id", ondelete="CASCADE"), nullable=False
    )
    is_primary: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    rank_position: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("1")
    )
    verified_topic_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    candidate_topic_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    total_topics: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    coverage_score: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, server_default=text("0")
    )
    language_match: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    selection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    evaluated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class TopicResourceRecommendation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "topic_resource_recommendations"
    __table_args__ = (
        CheckConstraint(
            "preferred_language IN ('en', 'hi', 'both')",
            name="ck_trr_language",
        ),
        CheckConstraint("role IN ('primary', 'supplementary')", name="ck_trr_role"),
        CheckConstraint(
            "discovery_status IN ('not_searched', 'candidate_found_unverified', "
            "'verified', 'no_reliable_resource_found')",
            name="ck_trr_discovery_status",
        ),
        CheckConstraint(
            "discovery_status <> 'verified' OR "
            "(resource_id IS NOT NULL AND coverage_evidence_id IS NOT NULL)",
            name="ck_trr_verified_requires_evidence",
        ),
        CheckConstraint(
            "discovery_status <> 'candidate_found_unverified' OR resource_id IS NOT NULL",
            name="ck_trr_candidate_requires_resource",
        ),
        CheckConstraint(
            "discovery_status <> 'no_reliable_resource_found' OR "
            "(resource_id IS NULL AND search_attempted_at IS NOT NULL)",
            name="ck_trr_not_found_requires_attempt",
        ),
        CheckConstraint(
            "discovery_status <> 'not_searched' OR resource_id IS NULL",
            name="ck_trr_not_searched_empty",
        ),
        CheckConstraint(
            "timestamp_start_sec IS NULL OR timestamp_start_sec >= 0",
            name="ck_trr_timestamp_nonneg",
        ),
        CheckConstraint(
            "match_score IS NULL OR (match_score >= 0 AND match_score <= 1)",
            name="ck_trr_match_score_range",
        ),
        CheckConstraint("rank_order >= 0", name="ck_trr_rank_nonneg"),
        Index(
            "ix_trr_user_subject_lang_topic",
            "user_id",
            "subject_id",
            "preferred_language",
            "topic_id",
        ),
        Index("ix_trr_discovery_status", "discovery_status"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    syllabus_version_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("syllabus_versions.id", ondelete="CASCADE"), nullable=False
    )
    subject_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False
    )
    topic_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("topics.id", ondelete="CASCADE"), nullable=False
    )
    preferred_language: Mapped[str] = mapped_column(
        String(10), nullable=False, server_default=text("'en'")
    )
    generation_run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("resource_generation_runs.id", ondelete="SET NULL"),
        nullable=True,
    )
    role: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'primary'")
    )
    discovery_status: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default=text("'not_searched'")
    )
    resource_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("resources.id", ondelete="CASCADE"), nullable=True
    )
    video_resource_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("resources.id", ondelete="SET NULL"), nullable=True
    )
    coverage_evidence_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("coverage_evidence.id", ondelete="RESTRICT"),
        nullable=True,
    )
    timestamp_start_sec: Mapped[int | None] = mapped_column(Integer, nullable=True)
    match_score: Mapped[Decimal | None] = mapped_column(Numeric(4, 3), nullable=True)
    match_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    search_attempted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    rank_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
