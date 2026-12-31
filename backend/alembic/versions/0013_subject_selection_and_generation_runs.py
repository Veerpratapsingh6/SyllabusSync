"""Phase A: user-selected subjects, generation runs, and user-scoped recommendations.

Revision ID: 0013_subject_selection_runs
Revises: 0012_deferred_fks_and_triggers
Create Date: 2026-12-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0013_subject_selection_runs"
down_revision: str | None = "0012_deferred_fks_and_triggers"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "user_selected_subjects",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("syllabus_version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("subject_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("priority_order", sa.Integer(), server_default=sa.text("0"), nullable=False),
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
        sa.CheckConstraint("priority_order >= 0", name="ck_user_selected_subjects_prio_nonneg"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["syllabus_version_id"], ["syllabus_versions.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["subject_id"], ["subjects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id",
            "syllabus_version_id",
            "subject_id",
            name="uq_user_selected_subjects_user_ver_subj",
        ),
    )
    op.create_index(
        "ix_user_selected_subjects_user_version",
        "user_selected_subjects",
        ["user_id", "syllabus_version_id"],
    )

    op.create_table(
        "resource_generation_runs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("syllabus_version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "preferred_language",
            sa.String(length=10),
            server_default=sa.text("'en'"),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.String(length=24),
            server_default=sa.text("'queued'"),
            nullable=False,
        ),
        sa.Column("total_subjects", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("completed_subjects", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("failed_subjects", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "quota_limited_subjects", sa.Integer(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column("youtube_units_used", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("error_summary", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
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
            name="ck_res_gen_runs_language",
        ),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'completed', 'partial', 'failed', 'quota_limited')",
            name="ck_res_gen_runs_status",
        ),
        sa.CheckConstraint(
            "total_subjects >= 0 AND completed_subjects >= 0 AND failed_subjects >= 0 "
            "AND quota_limited_subjects >= 0 AND youtube_units_used >= 0",
            name="ck_res_gen_runs_counts_nonneg",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["syllabus_version_id"], ["syllabus_versions.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_res_gen_runs_user_created",
        "resource_generation_runs",
        ["user_id", sa.text("created_at DESC")],
    )

    op.create_table(
        "resource_generation_subject_items",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("subject_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("background_job_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "status",
            sa.String(length=24),
            server_default=sa.text("'queued'"),
            nullable=False,
        ),
        sa.Column(
            "stage",
            sa.String(length=40),
            server_default=sa.text("'queued'"),
            nullable=False,
        ),
        sa.Column("youtube_units_used", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("primary_playlist_resource_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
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
            "status IN ('queued', 'running', 'completed', 'partial', 'failed', 'quota_limited')",
            name="ck_res_gen_items_status",
        ),
        sa.CheckConstraint(
            "stage IN ('queued', 'discovering_playlists', 'syncing_videos', "
            "'mapping_topics', 'discovering_supplementary', 'checking_links', "
            "'completed', 'interrupted')",
            name="ck_res_gen_items_stage",
        ),
        sa.CheckConstraint("youtube_units_used >= 0", name="ck_res_gen_items_units_nonneg"),
        sa.ForeignKeyConstraint(["run_id"], ["resource_generation_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["subject_id"], ["subjects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["background_job_id"], ["background_jobs.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["primary_playlist_resource_id"], ["resources.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("run_id", "subject_id", name="uq_res_gen_items_run_subject"),
    )
    op.create_index(
        "ix_res_gen_items_run_status",
        "resource_generation_subject_items",
        ["run_id", "status"],
    )

    for tbl in (
        "user_selected_subjects",
        "resource_generation_runs",
        "resource_generation_subject_items",
    ):
        op.execute(
            f"""
            CREATE TRIGGER trg_{tbl}_set_updated_at
                BEFORE UPDATE ON {tbl}
                FOR EACH ROW
                EXECUTE FUNCTION set_updated_at();
            """
        )


def downgrade() -> None:
    for tbl in (
        "resource_generation_subject_items",
        "resource_generation_runs",
        "user_selected_subjects",
    ):
        op.execute(f"DROP TRIGGER IF EXISTS trg_{tbl}_set_updated_at ON {tbl}")

    op.drop_index("ix_res_gen_items_run_status", table_name="resource_generation_subject_items")
    op.drop_table("resource_generation_subject_items")
    op.drop_index("ix_res_gen_runs_user_created", table_name="resource_generation_runs")
    op.drop_table("resource_generation_runs")
    op.drop_index("ix_user_selected_subjects_user_version", table_name="user_selected_subjects")
    op.drop_table("user_selected_subjects")
