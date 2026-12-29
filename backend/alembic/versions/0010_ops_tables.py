"""Operations tables: background_jobs, api_cache, api_quota_usage, link_check_logs.

Revision ID: 0010_ops_tables
Revises: 0009_community_and_governance
Create Date: 2026-12-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0010_ops_tables"
down_revision: str | None = "0009_community_and_governance"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "background_jobs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("job_type", sa.String(length=60), nullable=False),
        sa.Column("payload_json", postgresql.JSONB(), nullable=False),
        sa.Column(
            "status", sa.String(length=20), server_default=sa.text("'queued'"), nullable=False
        ),
        sa.Column("priority", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("attempts", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("max_attempts", sa.Integer(), server_default=sa.text("3"), nullable=False),
        sa.Column(
            "next_run_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("locked_by", sa.String(length=120), nullable=True),
        sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column(
            "progress_percent", sa.SmallInteger(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column("requested_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "job_type IN ('verify_and_extract_syllabus', 'discover_resources', "
            "'sync_playlist', 'embed_entities', 'analyze_coverage', "
            "'enrich_book', 'check_resource_links')",
            name="ck_background_jobs_type",
        ),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed', 'cancelled')",
            name="ck_background_jobs_status",
        ),
        sa.CheckConstraint(
            "progress_percent BETWEEN 0 AND 100", name="ck_background_jobs_progress"
        ),
        sa.CheckConstraint("max_attempts >= 1", name="ck_background_jobs_max_attempts"),
        sa.CheckConstraint(
            "attempts >= 0 AND attempts <= max_attempts",
            name="ck_background_jobs_attempts_range",
        ),
        sa.ForeignKeyConstraint(["requested_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "api_cache",
        sa.Column("cache_key", sa.String(length=64), nullable=False),
        sa.Column("provider", sa.String(length=30), nullable=False),
        sa.Column("response_json", postgresql.JSONB(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("hit_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "provider IN ('gemini', 'youtube', 'google_books', 'open_library')",
            name="ck_api_cache_provider",
        ),
        sa.CheckConstraint("hit_count >= 0", name="ck_api_cache_hit_count_nonneg"),
        sa.PrimaryKeyConstraint("cache_key"),
    )
    op.create_index("ix_api_cache_expires_at", "api_cache", ["expires_at"])

    op.create_table(
        "api_quota_usage",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("provider", sa.String(length=30), nullable=False),
        sa.Column("usage_date", sa.Date(), nullable=False),
        sa.Column("units_used", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("soft_limit", sa.Integer(), nullable=False),
        sa.Column("hard_limit", sa.Integer(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "provider IN ('youtube_search', 'youtube_general', 'gemini_llm', "
            "'gemini_embed', 'google_books')",
            name="ck_api_quota_provider",
        ),
        sa.CheckConstraint("units_used >= 0", name="ck_api_quota_units_nonneg"),
        sa.CheckConstraint(
            "soft_limit > 0 AND hard_limit >= soft_limit", name="ck_api_quota_limits"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("provider", "usage_date", name="uq_api_quota_provider_date"),
    )

    op.create_table(
        "link_check_logs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("resource_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("http_status", sa.SmallInteger(), nullable=True),
        sa.Column("final_url", sa.Text(), nullable=True),
        sa.Column("error_reason", sa.Text(), nullable=True),
        sa.Column(
            "checked_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["resource_id"], ["resources.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_link_check_logs_resource_checked",
        "link_check_logs",
        ["resource_id", sa.text("checked_at DESC")],
    )


def downgrade() -> None:
    op.drop_table("link_check_logs")
    op.drop_table("api_quota_usage")
    op.drop_table("api_cache")
    op.drop_table("background_jobs")
