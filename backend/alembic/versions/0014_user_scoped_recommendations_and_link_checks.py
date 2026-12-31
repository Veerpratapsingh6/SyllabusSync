"""Phase A: user-scoped playlist candidates, 4-state recommendations, link availability, quota pool.

Revision ID: 0014_scoped_recs_and_links
Revises: 0013_subject_selection_runs
Create Date: 2026-12-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0014_scoped_recs_and_links"
down_revision: str | None = "0013_subject_selection_runs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Additive link availability columns on shared resources table (preserves original url!)
    op.add_column(
        "resources",
        sa.Column(
            "availability_status",
            sa.String(length=20),
            server_default=sa.text("'unchecked'"),
            nullable=False,
        ),
    )
    op.add_column("resources", sa.Column("availability_reason", sa.Text(), nullable=True))
    op.create_check_constraint(
        "ck_resources_availability_status",
        "resources",
        "availability_status IN ('unchecked', 'available', 'unavailable', 'unverified')",
    )

    # 2. Expand api_quota_usage.provider CHECK to add single shared 'youtube_pool'
    op.drop_constraint("ck_api_quota_provider", "api_quota_usage", type_="check")
    op.create_check_constraint(
        "ck_api_quota_provider",
        "api_quota_usage",
        "provider IN ('youtube_pool', 'youtube_search', 'youtube_general', "
        "'gemini_llm', 'gemini_embed', 'google_books')",
    )

    # 3. Expand background_jobs.job_type CHECK for future Phase C pipeline jobs
    op.drop_constraint("ck_background_jobs_type", "background_jobs", type_="check")
    op.create_check_constraint(
        "ck_background_jobs_type",
        "background_jobs",
        "job_type IN ('verify_and_extract_syllabus', 'discover_resources', "
        "'sync_playlist', 'embed_entities', 'analyze_coverage', "
        "'enrich_book', 'check_resource_links', "
        "'generate_subject_resources', 'discover_supplementary_resources')",
    )

    # 4. User- & language-scoped candidate playlists (NO global single primary playlist!)
    op.create_table(
        "subject_playlist_candidates",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("syllabus_version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("subject_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "preferred_language",
            sa.String(length=10),
            server_default=sa.text("'en'"),
            nullable=False,
        ),
        sa.Column("generation_run_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("playlist_resource_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("is_primary", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("rank_position", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column(
            "verified_topic_count", sa.Integer(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column(
            "candidate_topic_count", sa.Integer(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column("total_topics", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "coverage_score",
            sa.Numeric(precision=5, scale=2),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("language_match", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("selection_reason", sa.Text(), nullable=True),
        sa.Column(
            "evaluated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "preferred_language IN ('en', 'hi', 'both')",
            name="ck_subj_pl_cand_language",
        ),
        sa.CheckConstraint("rank_position >= 1", name="ck_subj_pl_cand_rank_pos"),
        sa.CheckConstraint(
            "verified_topic_count >= 0 AND candidate_topic_count >= 0 AND total_topics >= 0",
            name="ck_subj_pl_cand_counts_nonneg",
        ),
        sa.CheckConstraint(
            "coverage_score >= 0 AND coverage_score <= 100",
            name="ck_subj_pl_cand_score_range",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["syllabus_version_id"], ["syllabus_versions.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["subject_id"], ["subjects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["generation_run_id"], ["resource_generation_runs.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["playlist_resource_id"], ["resources.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id",
            "subject_id",
            "preferred_language",
            "playlist_resource_id",
            name="uq_subj_pl_cand_ctx_playlist",
        ),
    )
    op.create_index(
        "uq_subject_playlist_primary_per_ctx",
        "subject_playlist_candidates",
        ["user_id", "subject_id", "preferred_language"],
        unique=True,
        postgresql_where=sa.text("is_primary = true"),
    )
    op.create_index(
        "ix_subj_pl_cand_lookup",
        "subject_playlist_candidates",
        ["user_id", "subject_id", "preferred_language", "rank_position"],
    )

    # 5. User- & language-scoped topic resource recommendations (strict 4-state model)
    op.create_table(
        "topic_resource_recommendations",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("syllabus_version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("subject_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("topic_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "preferred_language",
            sa.String(length=10),
            server_default=sa.text("'en'"),
            nullable=False,
        ),
        sa.Column("generation_run_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "role",
            sa.String(length=20),
            server_default=sa.text("'primary'"),
            nullable=False,
        ),
        sa.Column(
            "discovery_status",
            sa.String(length=32),
            server_default=sa.text("'not_searched'"),
            nullable=False,
        ),
        sa.Column("resource_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("video_resource_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("coverage_evidence_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("timestamp_start_sec", sa.Integer(), nullable=True),
        sa.Column("match_score", sa.Numeric(precision=4, scale=3), nullable=True),
        sa.Column("match_reason", sa.Text(), nullable=True),
        sa.Column("search_attempted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rank_order", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "preferred_language IN ('en', 'hi', 'both')",
            name="ck_trr_language",
        ),
        sa.CheckConstraint("role IN ('primary', 'supplementary')", name="ck_trr_role"),
        sa.CheckConstraint(
            "discovery_status IN ('not_searched', 'candidate_found_unverified', "
            "'verified', 'no_reliable_resource_found')",
            name="ck_trr_discovery_status",
        ),
        # Safeguard #2: strict DB guardrails on the 4-state discovery model
        sa.CheckConstraint(
            "discovery_status <> 'verified' OR "
            "(resource_id IS NOT NULL AND coverage_evidence_id IS NOT NULL)",
            name="ck_trr_verified_requires_evidence",
        ),
        sa.CheckConstraint(
            "discovery_status <> 'candidate_found_unverified' OR resource_id IS NOT NULL",
            name="ck_trr_candidate_requires_resource",
        ),
        # Safeguard #1: no_reliable_resource_found only after an actual completed search
        sa.CheckConstraint(
            "discovery_status <> 'no_reliable_resource_found' OR "
            "(resource_id IS NULL AND search_attempted_at IS NOT NULL)",
            name="ck_trr_not_found_requires_attempt",
        ),
        sa.CheckConstraint(
            "discovery_status <> 'not_searched' OR resource_id IS NULL",
            name="ck_trr_not_searched_empty",
        ),
        sa.CheckConstraint(
            "timestamp_start_sec IS NULL OR timestamp_start_sec >= 0",
            name="ck_trr_timestamp_nonneg",
        ),
        sa.CheckConstraint(
            "match_score IS NULL OR (match_score >= 0 AND match_score <= 1)",
            name="ck_trr_match_score_range",
        ),
        sa.CheckConstraint("rank_order >= 0", name="ck_trr_rank_nonneg"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["syllabus_version_id"], ["syllabus_versions.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["subject_id"], ["subjects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["topic_id"], ["topics.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["generation_run_id"], ["resource_generation_runs.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["resource_id"], ["resources.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["video_resource_id"], ["resources.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["coverage_evidence_id"], ["coverage_evidence.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_trr_user_subject_lang_topic",
        "topic_resource_recommendations",
        ["user_id", "subject_id", "preferred_language", "topic_id"],
    )
    op.create_index(
        "ix_trr_discovery_status",
        "topic_resource_recommendations",
        ["discovery_status"],
    )

    # DB-level trigger enforcing Safeguard #2: verified requires Tier-1 transcript OR human review
    op.execute(
        """
        CREATE OR REPLACE FUNCTION enforce_trr_verified_backing()
        RETURNS TRIGGER AS $$
        DECLARE
            ev_tier TEXT;
            ev_human TEXT;
        BEGIN
            IF NEW.discovery_status = 'verified' THEN
                SELECT evidence_tier, human_verification_status
                INTO ev_tier, ev_human
                FROM coverage_evidence
                WHERE id = NEW.coverage_evidence_id;

                IF ev_tier IS NULL THEN
                    RAISE EXCEPTION
                        'verified recommendation requires an existing coverage_evidence row';
                END IF;

                IF ev_tier NOT IN ('tier1_transcript_verified', 'tier1_transcript_unverified')
                   AND ev_human NOT IN ('confirmed', 'corrected') THEN
                    RAISE EXCEPTION
                        'verified coverage requires Tier-1 transcript evidence or human \
verification (got tier=%, human=%)',
                        ev_tier, ev_human;
                END IF;
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_trr_enforce_verified_backing
            BEFORE INSERT OR UPDATE OF discovery_status, coverage_evidence_id
            ON topic_resource_recommendations
            FOR EACH ROW
            EXECUTE FUNCTION enforce_trr_verified_backing();
        """
    )

    for tbl in ("subject_playlist_candidates", "topic_resource_recommendations"):
        op.execute(
            f"""
            CREATE TRIGGER trg_{tbl}_set_updated_at
                BEFORE UPDATE ON {tbl}
                FOR EACH ROW
                EXECUTE FUNCTION set_updated_at();
            """
        )


def downgrade() -> None:
    for tbl in ("topic_resource_recommendations", "subject_playlist_candidates"):
        op.execute(f"DROP TRIGGER IF EXISTS trg_{tbl}_set_updated_at ON {tbl}")

    op.execute(
        "DROP TRIGGER IF EXISTS trg_trr_enforce_verified_backing "
        "ON topic_resource_recommendations"
    )
    op.execute("DROP FUNCTION IF EXISTS enforce_trr_verified_backing()")

    op.drop_index("ix_trr_discovery_status", table_name="topic_resource_recommendations")
    op.drop_index("ix_trr_user_subject_lang_topic", table_name="topic_resource_recommendations")
    op.drop_table("topic_resource_recommendations")

    op.drop_index("ix_subj_pl_cand_lookup", table_name="subject_playlist_candidates")
    op.drop_index(
        "uq_subject_playlist_primary_per_ctx", table_name="subject_playlist_candidates"
    )
    op.drop_table("subject_playlist_candidates")

    op.drop_constraint("ck_background_jobs_type", "background_jobs", type_="check")
    op.create_check_constraint(
        "ck_background_jobs_type",
        "background_jobs",
        "job_type IN ('verify_and_extract_syllabus', 'discover_resources', "
        "'sync_playlist', 'embed_entities', 'analyze_coverage', "
        "'enrich_book', 'check_resource_links')",
    )

    op.drop_constraint("ck_api_quota_provider", "api_quota_usage", type_="check")
    op.create_check_constraint(
        "ck_api_quota_provider",
        "api_quota_usage",
        "provider IN ('youtube_search', 'youtube_general', 'gemini_llm', "
        "'gemini_embed', 'google_books')",
    )

    op.drop_constraint("ck_resources_availability_status", "resources", type_="check")
    op.drop_column("resources", "availability_reason")
    op.drop_column("resources", "availability_status")
