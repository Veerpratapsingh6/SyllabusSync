"""PDF syllabus upload and AI extraction history ORM models (2 tables)."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    desc,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import TimestampMixin, UUIDPrimaryKeyMixin
from app.models.constants import MAX_PDF_PAGES, MAX_PDF_UPLOAD_BYTES


class SyllabusUpload(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "syllabus_uploads"
    __table_args__ = (
        CheckConstraint(
            "detected_language IN ('en', 'hi', 'mixed', 'unknown')",
            name="ck_syllabus_uploads_language",
        ),
        CheckConstraint(
            "status IN ('awaiting_upload', 'uploaded', 'queued', 'extracting', "
            "'ocr_running', 'analyzing', 'needs_review', 'confirmed', 'failed')",
            name="ck_syllabus_uploads_status",
        ),
        CheckConstraint(
            f"file_size_bytes > 0 AND file_size_bytes <= {MAX_PDF_UPLOAD_BYTES}",
            name="ck_syllabus_uploads_size",
        ),
        CheckConstraint(
            f"page_count IS NULL OR (page_count > 0 AND page_count <= {MAX_PDF_PAGES})",
            name="ck_syllabus_uploads_page_count",
        ),
        Index("ix_syllabus_uploads_user_created", "user_id", desc("created_at")),
        Index("ix_syllabus_uploads_sha256", "sha256_hash"),
        Index("ix_syllabus_uploads_status", "status"),
    )

    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    target_syllabus_version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("syllabus_versions.id", ondelete="SET NULL"), nullable=True
    )
    latest_run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "syllabus_extraction_runs.id",
            ondelete="SET NULL",
            use_alter=True,
            name="fk_syllabus_uploads_latest_run",
        ),
        nullable=True,
    )
    object_storage_key: Mapped[str] = mapped_column(String(512), nullable=False, unique=True)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    declared_mime_type: Mapped[str] = mapped_column(String(120), nullable=False)
    verified_mime_type: Mapped[str | None] = mapped_column(String(120), nullable=True)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    page_count: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    detected_language: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=text("'unknown'")
    )
    used_ocr: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, server_default=text("'awaiting_upload'")
    )
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    raw_extracted_text_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    user_confirmed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class SyllabusExtractionRun(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "syllabus_extraction_runs"
    __table_args__ = (
        UniqueConstraint("syllabus_upload_id", "run_number", name="uq_extraction_runs_upload_num"),
        CheckConstraint("run_number >= 1", name="ck_extraction_runs_num_pos"),
        CheckConstraint(
            "status IN ('succeeded', 'partial', 'failed')",
            name="ck_extraction_runs_status",
        ),
    )

    syllabus_upload_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("syllabus_uploads.id", ondelete="CASCADE"), nullable=False
    )
    run_number: Mapped[int] = mapped_column(Integer, nullable=False)
    extractor_version: Mapped[str] = mapped_column(String(40), nullable=False)
    ocr_engine_used: Mapped[str | None] = mapped_column(String(80), nullable=True)
    llm_model: Mapped[str | None] = mapped_column(String(80), nullable=True)
    prompt_version: Mapped[str | None] = mapped_column(String(40), nullable=True)
    raw_json_output: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    validated_json_output: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    duplicate_warnings_json: Mapped[list[Any] | None] = mapped_column(JSONB, nullable=True)
    validation_issues_json: Mapped[list[Any] | None] = mapped_column(JSONB, nullable=True)
    token_usage_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    error_details: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
