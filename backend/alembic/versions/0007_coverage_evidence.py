"""Evidence-based coverage_evidence table with strict AI/human CHECK guardrails.

Revision ID: 0007_coverage_evidence
Revises: 0006_embeddings
Create Date: 2026-12-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0007_coverage_evidence"
down_revision: str | None = "0006_embeddings"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_NIL_UUID = "00000000-0000-0000-0000-000000000000"


def upgrade() -> None:
    op.create_table(
        "coverage_evidence",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("topic_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("subtopic_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("resource_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("video_resource_id", postgresql.UUID(as_uuid=True), nullable=True),
        # Immutable AI coverage plane (enforced by DB trigger in 0012)
        sa.Column("evidence_tier", sa.String(length=40), nullable=False),
        sa.Column("ai_coverage_status", sa.String(length=30), nullable=False),
        sa.Column("coverage_reason_code", sa.String(length=64), nullable=False),
        sa.Column("ai_confidence_score", sa.Numeric(4, 3), nullable=False),
        sa.Column("semantic_similarity_score", sa.Numeric(4, 3), nullable=True),
        sa.Column("timestamp_start_sec", sa.Integer(), nullable=True),
        sa.Column("timestamp_end_sec", sa.Integer(), nullable=True),
        sa.Column("transcript_excerpt", sa.Text(), nullable=True),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("analysis_model", sa.String(length=80), nullable=False),
        sa.Column("prompt_version", sa.String(length=40), nullable=False),
        sa.Column("evidence_hash", sa.String(length=64), nullable=False),
        # Supersession history
        sa.Column("is_current", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("superseded_by_id", postgresql.UUID(as_uuid=True), nullable=True),
        # Human verification plane (independent of AI columns)
        sa.Column(
            "human_verification_status",
            sa.String(length=20),
            server_default=sa.text("'unverified'"),
            nullable=False,
        ),
        sa.Column("human_corrected_status", sa.String(length=30), nullable=True),
        sa.Column("human_verified_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("human_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("human_correction_note", sa.Text(), nullable=True),
        sa.Column(
            "pending_human_recheck", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "evidence_tier IN ('tier1_transcript_verified', 'tier1_transcript_unverified', "
            "'official_syllabus_toc', 'tier2_chapters_description', "
            "'tier3_title_metadata_only', 'none_insufficient')",
            name="ck_coverage_evidence_tier",
        ),
        sa.CheckConstraint(
            "ai_coverage_status IN ('fully_covered', 'partially_covered', "
            "'missing', 'unknown_not_verified')",
            name="ck_coverage_ai_status",
        ),
        sa.CheckConstraint(
            "human_verification_status IN ('unverified', 'confirmed', 'corrected', 'disputed')",
            name="ck_coverage_human_status",
        ),
        sa.CheckConstraint(
            "human_corrected_status IS NULL OR human_corrected_status IN "
            "('fully_covered', 'partially_covered', 'missing', 'unknown_not_verified')",
            name="ck_coverage_human_corrected_status_enum",
        ),
        sa.CheckConstraint(
            "ai_confidence_score >= 0 AND ai_confidence_score <= 1",
            name="ck_coverage_ai_confidence",
        ),
        sa.CheckConstraint(
            "semantic_similarity_score IS NULL OR "
            "(semantic_similarity_score >= 0 AND semantic_similarity_score <= 1)",
            name="ck_coverage_semantic_similarity",
        ),
        sa.CheckConstraint(
            "timestamp_end_sec IS NULL OR timestamp_start_sec IS NULL OR "
            "timestamp_end_sec >= timestamp_start_sec",
            name="ck_coverage_timestamp_order",
        ),
        sa.CheckConstraint(
            "superseded_by_id IS DISTINCT FROM id",
            name="ck_coverage_no_self_supersede",
        ),
        sa.CheckConstraint(
            "ai_coverage_status <> 'fully_covered' OR evidence_tier IN "
            "('tier1_transcript_verified', 'tier1_transcript_unverified')",
            name="ck_coverage_full_requires_tier1",
        ),
        sa.CheckConstraint(
            "ai_coverage_status <> 'missing' OR evidence_tier IN "
            "('tier1_transcript_verified', 'tier1_transcript_unverified', 'official_syllabus_toc')",
            name="ck_coverage_missing_requires_inspectable",
        ),
        sa.CheckConstraint(
            "ai_coverage_status <> 'partially_covered' OR evidence_tier NOT IN "
            "('tier3_title_metadata_only', 'none_insufficient')",
            name="ck_coverage_partial_blocks_weak_tier",
        ),
        sa.CheckConstraint(
            "(human_verification_status = 'corrected') = (human_corrected_status IS NOT NULL)",
            name="ck_coverage_corrected_requires_status",
        ),
        sa.CheckConstraint(
            "(human_verification_status = 'unverified') = (human_verified_at IS NULL)",
            name="ck_coverage_verified_at_matches_status",
        ),
        sa.CheckConstraint(
            "human_verification_status <> 'disputed' OR "
            "(human_correction_note IS NOT NULL AND length(trim(human_correction_note)) > 0)",
            name="ck_coverage_disputed_requires_note",
        ),
        sa.ForeignKeyConstraint(["topic_id"], ["topics.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["topic_id", "subtopic_id"],
            ["subtopics.topic_id", "subtopics.id"],
            ondelete="RESTRICT",
            name="fk_coverage_evidence_topic_subtopic",
        ),
        sa.ForeignKeyConstraint(["resource_id"], ["resources.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["video_resource_id"], ["resources.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["superseded_by_id"], ["coverage_evidence.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["human_verified_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "uq_cov_current",
        "coverage_evidence",
        [
            "topic_id",
            sa.text(f"COALESCE(subtopic_id, '{_NIL_UUID}'::uuid)"),
            "resource_id",
            sa.text(f"COALESCE(video_resource_id, '{_NIL_UUID}'::uuid)"),
        ],
        unique=True,
        postgresql_where=sa.text("is_current = true"),
    )
    op.create_index(
        "ix_coverage_topic_current_status",
        "coverage_evidence",
        ["topic_id", "is_current", "ai_coverage_status"],
    )
    op.create_index(
        "ix_coverage_resource_topic_current",
        "coverage_evidence",
        ["resource_id", "topic_id", "is_current"],
    )
    op.create_index(
        "ix_coverage_human_verification", "coverage_evidence", ["human_verification_status"]
    )


def downgrade() -> None:
    op.drop_table("coverage_evidence")
