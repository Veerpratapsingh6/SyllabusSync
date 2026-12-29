"""Student personal plane tables: progress, study plans, bookmarks, saved comparisons.

Revision ID: 0008_student_plane
Revises: 0007_coverage_evidence
Create Date: 2026-12-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0008_student_plane"
down_revision: str | None = "0007_coverage_evidence"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_NIL_UUID = "00000000-0000-0000-0000-000000000000"


def upgrade() -> None:
    op.create_table(
        "user_progress",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("syllabus_version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("topic_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("subtopic_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "status",
            sa.String(length=24),
            server_default=sa.text("'not_started'"),
            nullable=False,
        ),
        sa.Column(
            "completion_percent", sa.SmallInteger(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column("confidence_self_rating", sa.SmallInteger(), nullable=True),
        sa.Column("personal_notes", sa.Text(), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_studied_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "status IN ('not_started', 'in_progress', 'completed', 'needs_revision')",
            name="ck_user_progress_status",
        ),
        sa.CheckConstraint(
            "completion_percent BETWEEN 0 AND 100", name="ck_user_progress_completion_range"
        ),
        sa.CheckConstraint(
            "confidence_self_rating IS NULL OR confidence_self_rating BETWEEN 1 AND 5",
            name="ck_user_progress_self_rating",
        ),
        sa.CheckConstraint(
            "status <> 'completed' OR completion_percent = 100",
            name="ck_user_progress_completed_100",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["syllabus_version_id"], ["syllabus_versions.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["topic_id"], ["topics.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["topic_id", "subtopic_id"],
            ["subtopics.topic_id", "subtopics.id"],
            ondelete="RESTRICT",
            name="fk_user_progress_topic_subtopic",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "uq_user_progress",
        "user_progress",
        ["user_id", "topic_id", sa.text(f"COALESCE(subtopic_id, '{_NIL_UUID}'::uuid)")],
        unique=True,
    )
    op.create_index(
        "ix_user_progress_user_version", "user_progress", ["user_id", "syllabus_version_id"]
    )

    op.create_table(
        "study_plans",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("syllabus_version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("subject_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("daily_study_hours", sa.Numeric(4, 2), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("target_completion_date", sa.Date(), nullable=False),
        sa.Column(
            "preferred_language",
            sa.String(length=10),
            server_default=sa.text("'en'"),
            nullable=False,
        ),
        sa.Column(
            "difficulty_preference",
            sa.String(length=20),
            server_default=sa.text("'balanced'"),
            nullable=False,
        ),
        sa.Column(
            "status", sa.String(length=20), server_default=sa.text("'active'"), nullable=False
        ),
        sa.Column("generation_meta_json", postgresql.JSONB(), nullable=True),
        sa.Column("version_number", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "preferred_language IN ('en', 'hi', 'both')", name="ck_study_plans_language"
        ),
        sa.CheckConstraint(
            "difficulty_preference IN ('beginner', 'balanced', 'intensive')",
            name="ck_study_plans_difficulty",
        ),
        sa.CheckConstraint(
            "status IN ('active', 'paused', 'completed', 'archived')", name="ck_study_plans_status"
        ),
        sa.CheckConstraint(
            "target_completion_date >= start_date", name="ck_study_plans_date_order"
        ),
        sa.CheckConstraint(
            "daily_study_hours > 0 AND daily_study_hours <= 16", name="ck_study_plans_daily_hours"
        ),
        sa.CheckConstraint("version_number >= 1", name="ck_study_plans_version_pos"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["syllabus_version_id"], ["syllabus_versions.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["subject_id"], ["subjects.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_study_plans_user_status", "study_plans", ["user_id", "status"])

    op.create_table(
        "study_plan_tasks",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("study_plan_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("topic_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("subtopic_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("recommended_resource_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "task_type", sa.String(length=20), server_default=sa.text("'learn'"), nullable=False
        ),
        sa.Column("scheduled_date", sa.Date(), nullable=False),
        sa.Column("week_number", sa.Integer(), nullable=False),
        sa.Column("estimated_minutes", sa.Integer(), nullable=False),
        sa.Column("is_completed", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("display_order", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "task_type IN ('learn', 'practice', 'revision', 'buffer')",
            name="ck_study_plan_tasks_type",
        ),
        sa.CheckConstraint("estimated_minutes > 0", name="ck_study_plan_tasks_minutes_pos"),
        sa.CheckConstraint("week_number >= 1", name="ck_study_plan_tasks_week_pos"),
        sa.ForeignKeyConstraint(["study_plan_id"], ["study_plans.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["topic_id"], ["topics.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["topic_id", "subtopic_id"],
            ["subtopics.topic_id", "subtopics.id"],
            ondelete="RESTRICT",
            name="fk_study_plan_tasks_topic_subtopic",
        ),
        sa.ForeignKeyConstraint(["recommended_resource_id"], ["resources.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_study_plan_tasks_plan_date", "study_plan_tasks", ["study_plan_id", "scheduled_date"]
    )
    op.create_index(
        "ix_study_plan_tasks_plan_completed", "study_plan_tasks", ["study_plan_id", "is_completed"]
    )

    op.create_table(
        "bookmarks",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("resource_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("topic_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["resource_id"], ["resources.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["topic_id"], ["topics.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "uq_bookmarks",
        "bookmarks",
        ["user_id", "resource_id", sa.text(f"COALESCE(topic_id, '{_NIL_UUID}'::uuid)")],
        unique=True,
    )
    op.create_index("ix_bookmarks_user_id", "bookmarks", ["user_id"])

    op.create_table(
        "saved_playlist_comparisons",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("subject_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column(
            "playlist_resource_ids",
            postgresql.ARRAY(postgresql.UUID(as_uuid=True)),
            nullable=False,
        ),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "array_length(playlist_resource_ids, 1) BETWEEN 2 AND 6",
            name="ck_saved_comparisons_count",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["subject_id"], ["subjects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_saved_comparisons_user_subject",
        "saved_playlist_comparisons",
        ["user_id", "subject_id"],
    )


def downgrade() -> None:
    op.drop_table("saved_playlist_comparisons")
    op.drop_table("bookmarks")
    op.drop_table("study_plan_tasks")
    op.drop_table("study_plans")
    op.drop_table("user_progress")
