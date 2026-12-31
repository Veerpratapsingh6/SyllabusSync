"""Phase G: additive tables for topic study aids, practice questions, and attempts.

Revision ID: 0017_phase_g_smart_learning
Revises: 0016_tighten_missing_rule
Create Date: 2026-12-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0017_phase_g_smart_learning"
down_revision: str | None = "0016_tighten_missing_rule"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_NIL_UUID = "00000000-0000-0000-0000-000000000000"


def upgrade() -> None:
    op.create_table(
        "topic_study_aids",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("topic_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("owner_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("aid_type", sa.String(length=20), nullable=False),
        sa.Column("difficulty", sa.String(length=20), nullable=False),
        sa.Column("language", sa.String(length=10), nullable=False),
        sa.Column("content_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("grounding_mode", sa.String(length=30), nullable=False),
        sa.Column(
            "grounding_sources_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column("model_name", sa.String(length=80), nullable=False),
        sa.Column("prompt_version", sa.String(length=40), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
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
            "aid_type IN ('explain', 'notes', 'summary')",
            name="ck_topic_study_aids_type",
        ),
        sa.CheckConstraint(
            "difficulty IN ('beginner', 'intermediate', 'exam_ready')",
            name="ck_topic_study_aids_difficulty",
        ),
        sa.CheckConstraint(
            "language IN ('en', 'hi', 'both')",
            name="ck_topic_study_aids_language",
        ),
        sa.CheckConstraint(
            "grounding_mode IN ('transcript_grounded', 'syllabus_only')",
            name="ck_topic_study_aids_grounding",
        ),
        sa.ForeignKeyConstraint(["topic_id"], ["topics.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["owner_user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "uq_topic_study_aids_scope",
        "topic_study_aids",
        [
            "topic_id",
            sa.text(f"COALESCE(owner_user_id, '{_NIL_UUID}'::uuid)"),
            "aid_type",
            "difficulty",
            "language",
        ],
        unique=True,
    )
    op.create_index(
        "ix_topic_study_aids_topic_owner",
        "topic_study_aids",
        ["topic_id", "owner_user_id"],
    )

    op.create_table(
        "practice_questions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("topic_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("owner_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("difficulty", sa.String(length=20), nullable=False),
        sa.Column("language", sa.String(length=10), nullable=False),
        sa.Column("stem", sa.Text(), nullable=False),
        sa.Column("stem_hash", sa.String(length=64), nullable=False),
        sa.Column("options_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("correct_option_index", sa.SmallInteger(), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("grounding_mode", sa.String(length=30), nullable=False),
        sa.Column("source_reference", sa.Text(), nullable=True),
        sa.Column("model_name", sa.String(length=80), nullable=False),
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
            "difficulty IN ('beginner', 'intermediate', 'exam_ready')",
            name="ck_practice_questions_difficulty",
        ),
        sa.CheckConstraint(
            "language IN ('en', 'hi')",
            name="ck_practice_questions_language",
        ),
        sa.CheckConstraint(
            "correct_option_index BETWEEN 0 AND 3",
            name="ck_practice_questions_answer_idx",
        ),
        sa.CheckConstraint(
            "grounding_mode IN ('transcript_grounded', 'syllabus_only')",
            name="ck_practice_questions_grounding",
        ),
        sa.CheckConstraint(
            "jsonb_array_length(options_json) = 4",
            name="ck_practice_questions_four_options",
        ),
        sa.ForeignKeyConstraint(["topic_id"], ["topics.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["owner_user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "uq_practice_questions_topic_owner_stem",
        "practice_questions",
        [
            "topic_id",
            sa.text(f"COALESCE(owner_user_id, '{_NIL_UUID}'::uuid)"),
            "stem_hash",
        ],
        unique=True,
    )
    op.create_index(
        "ix_practice_questions_topic_owner",
        "practice_questions",
        ["topic_id", "owner_user_id"],
    )

    op.create_table(
        "practice_attempts",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("topic_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("score", sa.SmallInteger(), nullable=False),
        sa.Column("total_questions", sa.SmallInteger(), nullable=False),
        sa.Column("answers_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "submitted_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "total_questions > 0 AND score >= 0 AND score <= total_questions",
            name="ck_practice_attempts_score_range",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["topic_id"], ["topics.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_practice_attempts_user_topic_time",
        "practice_attempts",
        ["user_id", "topic_id", sa.text("submitted_at DESC")],
    )


def downgrade() -> None:
    op.drop_index("ix_practice_attempts_user_topic_time", table_name="practice_attempts")
    op.drop_table("practice_attempts")
    op.drop_index("ix_practice_questions_topic_owner", table_name="practice_questions")
    op.drop_index("uq_practice_questions_topic_owner_stem", table_name="practice_questions")
    op.drop_table("practice_questions")
    op.drop_index("ix_topic_study_aids_topic_owner", table_name="topic_study_aids")
    op.drop_index("uq_topic_study_aids_scope", table_name="topic_study_aids")
    op.drop_table("topic_study_aids")
