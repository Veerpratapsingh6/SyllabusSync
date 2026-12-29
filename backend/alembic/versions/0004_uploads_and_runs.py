"""PDF syllabus uploads and extraction run history tables.

Revision ID: 0004_uploads_and_runs
Revises: 0003_academic_core
Create Date: 2026-12-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004_uploads_and_runs"
down_revision: str | None = "0003_academic_core"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # latest_run_id FK is intentionally added in 0012 to break the cycle cleanly.
    op.create_table(
        "syllabus_uploads",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("target_syllabus_version_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("latest_run_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("object_storage_key", sa.String(length=512), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("declared_mime_type", sa.String(length=120), nullable=False),
        sa.Column("verified_mime_type", sa.String(length=120), nullable=True),
        sa.Column("file_size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256_hash", sa.String(length=64), nullable=True),
        sa.Column("page_count", sa.SmallInteger(), nullable=True),
        sa.Column(
            "detected_language",
            sa.String(length=16),
            server_default=sa.text("'unknown'"),
            nullable=False,
        ),
        sa.Column("used_ocr", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "status",
            sa.String(length=24),
            server_default=sa.text("'awaiting_upload'"),
            nullable=False,
        ),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("raw_extracted_text_key", sa.String(length=512), nullable=True),
        sa.Column("user_confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "detected_language IN ('en', 'hi', 'mixed', 'unknown')",
            name="ck_syllabus_uploads_language",
        ),
        sa.CheckConstraint(
            "status IN ('awaiting_upload', 'uploaded', 'queued', 'extracting', "
            "'ocr_running', 'analyzing', 'needs_review', 'confirmed', 'failed')",
            name="ck_syllabus_uploads_status",
        ),
        sa.CheckConstraint(
            "file_size_bytes > 0 AND file_size_bytes <= 15728640",
            name="ck_syllabus_uploads_size",
        ),
        sa.CheckConstraint(
            "page_count IS NULL OR (page_count > 0 AND page_count <= 50)",
            name="ck_syllabus_uploads_page_count",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["target_syllabus_version_id"], ["syllabus_versions.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("object_storage_key"),
    )
    op.create_index(
        "ix_syllabus_uploads_user_created",
        "syllabus_uploads",
        ["user_id", sa.text("created_at DESC")],
    )
    op.create_index("ix_syllabus_uploads_sha256", "syllabus_uploads", ["sha256_hash"])
    op.create_index("ix_syllabus_uploads_status", "syllabus_uploads", ["status"])

    op.create_table(
        "syllabus_extraction_runs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("syllabus_upload_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("run_number", sa.Integer(), nullable=False),
        sa.Column("extractor_version", sa.String(length=40), nullable=False),
        sa.Column("ocr_engine_used", sa.String(length=80), nullable=True),
        sa.Column("llm_model", sa.String(length=80), nullable=True),
        sa.Column("prompt_version", sa.String(length=40), nullable=True),
        sa.Column("raw_json_output", postgresql.JSONB(), nullable=True),
        sa.Column("validated_json_output", postgresql.JSONB(), nullable=True),
        sa.Column("duplicate_warnings_json", postgresql.JSONB(), nullable=True),
        sa.Column("validation_issues_json", postgresql.JSONB(), nullable=True),
        sa.Column("token_usage_json", postgresql.JSONB(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("error_details", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("run_number >= 1", name="ck_extraction_runs_num_pos"),
        sa.CheckConstraint(
            "status IN ('succeeded', 'partial', 'failed')", name="ck_extraction_runs_status"
        ),
        sa.ForeignKeyConstraint(
            ["syllabus_upload_id"], ["syllabus_uploads.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "syllabus_upload_id", "run_number", name="uq_extraction_runs_upload_num"
        ),
    )


def downgrade() -> None:
    op.drop_table("syllabus_extraction_runs")
    op.drop_table("syllabus_uploads")
