"""Community reviews, reports, contributor submissions, notifications, and audit logs.

Revision ID: 0009_community_and_governance
Revises: 0008_student_plane
Create Date: 2026-12-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0009_community_and_governance"
down_revision: str | None = "0008_student_plane"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "resource_reviews",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("resource_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("topic_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("rating", sa.SmallInteger(), nullable=False),
        sa.Column("review_text", sa.Text(), nullable=True),
        sa.Column("language_accuracy_rating", sa.SmallInteger(), nullable=True),
        sa.Column("syllabus_relevance_rating", sa.SmallInteger(), nullable=True),
        sa.Column(
            "moderation_status",
            sa.String(length=20),
            server_default=sa.text("'published'"),
            nullable=False,
        ),
        sa.Column("helpful_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("rating BETWEEN 1 AND 5", name="ck_resource_reviews_rating"),
        sa.CheckConstraint(
            "language_accuracy_rating IS NULL OR language_accuracy_rating BETWEEN 1 AND 5",
            name="ck_resource_reviews_lang_rating",
        ),
        sa.CheckConstraint(
            "syllabus_relevance_rating IS NULL OR syllabus_relevance_rating BETWEEN 1 AND 5",
            name="ck_resource_reviews_rel_rating",
        ),
        sa.CheckConstraint(
            "moderation_status IN ('published', 'flagged', 'hidden', 'removed')",
            name="ck_resource_reviews_mod_status",
        ),
        sa.CheckConstraint("helpful_count >= 0", name="ck_resource_reviews_helpful_nonneg"),
        sa.ForeignKeyConstraint(["resource_id"], ["resources.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["topic_id"], ["topics.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("resource_id", "user_id", name="uq_resource_reviews_res_user"),
    )
    op.create_index(
        "ix_resource_reviews_resource_mod",
        "resource_reviews",
        ["resource_id", "moderation_status"],
    )

    op.create_table(
        "resource_reports",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("resource_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("reporter_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("report_type", sa.String(length=30), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("evidence_url", sa.Text(), nullable=True),
        sa.Column(
            "status", sa.String(length=20), server_default=sa.text("'open'"), nullable=False
        ),
        sa.Column("resolved_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("resolution_note", sa.Text(), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "report_type IN ('broken_link', 'incorrect_content', 'misleading_coverage', "
            "'copyright_violation', 'spam', 'wrong_language', 'other')",
            name="ck_resource_reports_type",
        ),
        sa.CheckConstraint(
            "status IN ('open', 'in_review', 'resolved', 'dismissed')",
            name="ck_resource_reports_status",
        ),
        sa.CheckConstraint(
            "evidence_url IS NULL OR evidence_url ~* '^https?://'",
            name="ck_resource_reports_url_scheme",
        ),
        sa.ForeignKeyConstraint(["resource_id"], ["resources.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["reporter_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["resolved_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_resource_reports_status_created",
        "resource_reports",
        ["status", sa.text("created_at DESC")],
    )
    op.create_index("ix_resource_reports_resource_id", "resource_reports", ["resource_id"])

    op.create_table(
        "contributor_submissions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("submitted_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("submission_type", sa.String(length=40), nullable=False),
        sa.Column("target_resource_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("target_topic_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("payload_json", postgresql.JSONB(), nullable=False),
        sa.Column(
            "status", sa.String(length=20), server_default=sa.text("'pending'"), nullable=False
        ),
        sa.Column("reviewer_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("review_note", sa.Text(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duplicate_of_submission_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "submission_type IN ('new_resource', 'missing_topic_resource', "
            "'metadata_correction', 'coverage_correction', 'transcript_submission', "
            "'syllabus_suggestion')",
            name="ck_contrib_sub_type",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'under_review', 'approved', 'rejected', 'needs_changes')",
            name="ck_contrib_sub_status",
        ),
        sa.CheckConstraint(
            "duplicate_of_submission_id IS DISTINCT FROM id",
            name="ck_contrib_sub_no_self_dup",
        ),
        sa.ForeignKeyConstraint(["submitted_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["target_resource_id"], ["resources.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["target_topic_id"], ["topics.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["reviewer_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["duplicate_of_submission_id"], ["contributor_submissions.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_contrib_sub_status_type_created",
        "contributor_submissions",
        ["status", "submission_type", sa.text("created_at DESC")],
    )
    op.create_index(
        "ix_contrib_sub_submitted_by", "contributor_submissions", ["submitted_by"]
    )

    op.create_table(
        "notifications",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("type", sa.String(length=60), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("link_path", sa.String(length=320), nullable=True),
        sa.Column("metadata_json", postgresql.JSONB(), nullable=True),
        sa.Column("is_read", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_notifications_user_read_created",
        "notifications",
        ["user_id", "is_read", sa.text("created_at DESC")],
    )

    # Append-only audit log (no updated_at; UPDATE/DELETE blocked by trigger in 0012)
    op.create_table(
        "admin_activity_logs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("actor_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("action", sa.String(length=120), nullable=False),
        sa.Column("entity_type", sa.String(length=80), nullable=False),
        sa.Column("entity_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("before_snapshot_json", postgresql.JSONB(), nullable=True),
        sa.Column("after_snapshot_json", postgresql.JSONB(), nullable=True),
        sa.Column("ip_address_hash", sa.String(length=64), nullable=True),
        sa.Column("user_agent", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_admin_activity_logs_entity", "admin_activity_logs", ["entity_type", "entity_id"]
    )
    op.create_index(
        "ix_admin_activity_logs_actor_created",
        "admin_activity_logs",
        ["actor_user_id", sa.text("created_at DESC")],
    )
    op.create_index(
        "ix_admin_activity_logs_created", "admin_activity_logs", [sa.text("created_at DESC")]
    )


def downgrade() -> None:
    op.drop_table("admin_activity_logs")
    op.drop_table("notifications")
    op.drop_table("contributor_submissions")
    op.drop_table("resource_reports")
    op.drop_table("resource_reviews")
