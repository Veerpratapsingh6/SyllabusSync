"""Phase A: multi-subject study plans, weekly hours, 3-state task status, video binding.

Revision ID: 0015_multisubject_weekly_study_planner
Revises: 0014_user_scoped_recommendations_and_link_checks
Create Date: 2026-12-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0015_multisubject_planner"
down_revision: str | None = "0014_scoped_recs_and_links"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Join table for multi-subject plans (keeps study_plans.subject_id intact)
    op.create_table(
        "study_plan_subjects",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("study_plan_id", postgresql.UUID(as_uuid=True), nullable=False),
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
        sa.CheckConstraint("priority_order >= 0", name="ck_study_plan_subjects_prio_nonneg"),
        sa.ForeignKeyConstraint(["study_plan_id"], ["study_plans.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["subject_id"], ["subjects.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("study_plan_id", "subject_id", name="uq_study_plan_subjects_pair"),
    )
    op.create_index(
        "ix_study_plan_subjects_plan_id", "study_plan_subjects", ["study_plan_id"]
    )
    # Backfill join row for any existing single-subject study plan
    op.execute(
        """
        INSERT INTO study_plan_subjects (study_plan_id, subject_id, priority_order)
        SELECT id, subject_id, 0
        FROM study_plans
        WHERE subject_id IS NOT NULL
        ON CONFLICT (study_plan_id, subject_id) DO NOTHING;
        """
    )

    # 2. Additive weekly-hours columns on study_plans
    op.add_column(
        "study_plans",
        sa.Column(
            "hours_mode",
            sa.String(length=10),
            server_default=sa.text("'daily'"),
            nullable=False,
        ),
    )
    op.add_column(
        "study_plans",
        sa.Column("weekly_study_hours", sa.Numeric(precision=5, scale=2), nullable=True),
    )
    op.add_column(
        "study_plans",
        sa.Column("study_days_of_week", postgresql.ARRAY(sa.SmallInteger()), nullable=True),
    )
    op.create_check_constraint(
        "ck_study_plans_hours_mode", "study_plans", "hours_mode IN ('daily', 'weekly')"
    )
    op.create_check_constraint(
        "ck_study_plans_weekly_hours",
        "study_plans",
        "weekly_study_hours IS NULL OR (weekly_study_hours > 0 AND weekly_study_hours <= 112)",
    )

    # 3. Additive 3-state task_status & video/role binding on study_plan_tasks
    op.add_column(
        "study_plan_tasks",
        sa.Column(
            "task_status",
            sa.String(length=20),
            server_default=sa.text("'pending'"),
            nullable=False,
        ),
    )
    op.execute(
        """
        UPDATE study_plan_tasks
        SET task_status = CASE WHEN is_completed THEN 'completed' ELSE 'pending' END;
        """
    )
    op.add_column(
        "study_plan_tasks",
        sa.Column("recommended_video_resource_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        "study_plan_tasks",
        sa.Column("recommended_timestamp_sec", sa.Integer(), nullable=True),
    )
    op.add_column(
        "study_plan_tasks",
        sa.Column("resource_role", sa.String(length=20), nullable=True),
    )
    op.create_foreign_key(
        "fk_study_plan_tasks_rec_video",
        "study_plan_tasks",
        "resources",
        ["recommended_video_resource_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_check_constraint(
        "ck_study_plan_tasks_task_status",
        "study_plan_tasks",
        "task_status IN ('pending', 'in_progress', 'completed')",
    )
    op.create_check_constraint(
        "ck_study_plan_tasks_timestamp_nonneg",
        "study_plan_tasks",
        "recommended_timestamp_sec IS NULL OR recommended_timestamp_sec >= 0",
    )
    op.create_check_constraint(
        "ck_study_plan_tasks_resource_role",
        "study_plan_tasks",
        "resource_role IS NULL OR resource_role IN ('primary', 'supplementary')",
    )

    # Sync trigger keeping legacy boolean is_completed and new 3-state task_status consistent
    op.execute(
        """
        CREATE OR REPLACE FUNCTION sync_study_plan_task_status()
        RETURNS TRIGGER AS $$
        BEGIN
            IF TG_OP = 'INSERT' THEN
                IF NEW.is_completed IS TRUE AND NEW.task_status <> 'completed' THEN
                    NEW.task_status := 'completed';
                ELSIF NEW.task_status = 'completed' AND NEW.is_completed IS NOT TRUE THEN
                    NEW.is_completed := TRUE;
                END IF;
            ELSE
                IF NEW.task_status IS DISTINCT FROM OLD.task_status THEN
                    NEW.is_completed := (NEW.task_status = 'completed');
                ELSIF NEW.is_completed IS DISTINCT FROM OLD.is_completed THEN
                    IF NEW.is_completed IS TRUE THEN
                        NEW.task_status := 'completed';
                    ELSIF OLD.task_status = 'completed' THEN
                        NEW.task_status := 'pending';
                    END IF;
                END IF;
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_study_plan_tasks_sync_status
            BEFORE INSERT OR UPDATE OF is_completed, task_status
            ON study_plan_tasks
            FOR EACH ROW
            EXECUTE FUNCTION sync_study_plan_task_status();
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_study_plan_subjects_set_updated_at
            BEFORE UPDATE ON study_plan_subjects
            FOR EACH ROW
            EXECUTE FUNCTION set_updated_at();
        """
    )


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS trg_study_plan_subjects_set_updated_at ON study_plan_subjects"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS trg_study_plan_tasks_sync_status ON study_plan_tasks"
    )
    op.execute("DROP FUNCTION IF EXISTS sync_study_plan_task_status()")

    op.drop_constraint("ck_study_plan_tasks_resource_role", "study_plan_tasks", type_="check")
    op.drop_constraint("ck_study_plan_tasks_timestamp_nonneg", "study_plan_tasks", type_="check")
    op.drop_constraint("ck_study_plan_tasks_task_status", "study_plan_tasks", type_="check")
    op.drop_constraint("fk_study_plan_tasks_rec_video", "study_plan_tasks", type_="foreignkey")
    op.drop_column("study_plan_tasks", "resource_role")
    op.drop_column("study_plan_tasks", "recommended_timestamp_sec")
    op.drop_column("study_plan_tasks", "recommended_video_resource_id")
    op.drop_column("study_plan_tasks", "task_status")

    op.drop_constraint("ck_study_plans_weekly_hours", "study_plans", type_="check")
    op.drop_constraint("ck_study_plans_hours_mode", "study_plans", type_="check")
    op.drop_column("study_plans", "study_days_of_week")
    op.drop_column("study_plans", "weekly_study_hours")
    op.drop_column("study_plans", "hours_mode")

    op.drop_index("ix_study_plan_subjects_plan_id", table_name="study_plan_subjects")
    op.drop_table("study_plan_subjects")
