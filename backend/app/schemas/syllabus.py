"""Pydantic schemas for syllabus uploads, extraction runs, jobs, drafts, and confirmation."""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.ai_outputs import ExtractedSyllabusPayload


class UploadInitiateRequest(BaseModel):
    original_filename: str = Field(min_length=1, max_length=255)
    declared_mime_type: str = Field(default="application/pdf", max_length=120)
    file_size_bytes: int = Field(gt=0)
    sha256_hash: str | None = Field(default=None, min_length=64, max_length=64)


class UploadInitiateResponse(BaseModel):
    upload_id: uuid.UUID
    storage_mode: Literal["r2", "local_dev"]
    presigned_put_url: str | None = None
    required_headers: dict[str, str] = Field(default_factory=dict)
    object_storage_key: str
    expires_in_seconds: int


class UploadAnalyzeResponse(BaseModel):
    upload_id: uuid.UUID
    job_id: uuid.UUID
    status: str
    reused_existing_job: bool = False


class ExtractionRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    syllabus_upload_id: uuid.UUID
    run_number: int
    extractor_version: str
    ocr_engine_used: str | None
    llm_model: str | None
    prompt_version: str | None
    raw_json_output: dict[str, Any] | None
    validated_json_output: dict[str, Any] | None
    duplicate_warnings_json: list[Any] | None
    validation_issues_json: list[Any] | None
    token_usage_json: dict[str, Any] | None
    status: str
    error_details: str | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime


class SyllabusUploadOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID | None
    target_syllabus_version_id: uuid.UUID | None
    latest_run_id: uuid.UUID | None
    original_filename: str
    declared_mime_type: str
    verified_mime_type: str | None
    file_size_bytes: int
    sha256_hash: str | None
    page_count: int | None
    detected_language: str
    used_ocr: bool
    status: str
    error_code: str | None
    error_message: str | None
    user_confirmed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class SyllabusUploadDetailOut(SyllabusUploadOut):
    signed_download_url: str | None = None
    storage_mode: str = "local_dev"
    runs: list[ExtractionRunOut] = Field(default_factory=list)
    active_job: dict[str, Any] | None = None


class DraftUpdateRequest(BaseModel):
    payload: ExtractedSyllabusPayload


class ConfirmUploadRequest(BaseModel):
    version_label: str = Field(min_length=1, max_length=80)
    effective_year: int | None = Field(default=None, ge=1950, le=2100)
    academic_regulation_id: uuid.UUID | None = None
    visibility: Literal["private_user", "community_pending"] = "private_user"
    custom_university_name: str | None = Field(default=None, max_length=240)
    confirmed_payload: ExtractedSyllabusPayload | None = None


class ConfirmUploadResponse(BaseModel):
    upload_id: uuid.UUID
    syllabus_version_id: uuid.UUID
    visibility: str
    approval_status: str
    counts: dict[str, int]


class BackgroundJobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    job_type: str
    status: str
    priority: int
    attempts: int
    max_attempts: int
    progress_percent: int
    last_error: str | None
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime
