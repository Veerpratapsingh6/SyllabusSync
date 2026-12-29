"""Pydantic v2 schemas for Phase 9: reviews, reports, submissions, and notifications."""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

ModerationStatus = Literal["published", "flagged", "hidden", "removed"]
ReportType = Literal[
    "broken_link",
    "incorrect_content",
    "misleading_coverage",
    "copyright_violation",
    "spam",
    "wrong_language",
    "other",
]
ReportStatus = Literal["open", "in_review", "resolved", "dismissed"]
SubmissionType = Literal[
    "new_resource",
    "missing_topic_resource",
    "metadata_correction",
    "coverage_correction",
    "transcript_submission",
    "syllabus_suggestion",
]
SubmissionStatus = Literal[
    "pending", "under_review", "approved", "rejected", "needs_changes"
]


class ReviewCreateRequest(BaseModel):
    rating: int = Field(ge=1, le=5)
    review_text: str | None = Field(default=None, max_length=2500)
    language_accuracy_rating: int | None = Field(default=None, ge=1, le=5)
    syllabus_relevance_rating: int | None = Field(default=None, ge=1, le=5)
    topic_id: uuid.UUID | None = None


class ReviewUpdateRequest(BaseModel):
    rating: int | None = Field(default=None, ge=1, le=5)
    review_text: str | None = Field(default=None, max_length=2500)
    language_accuracy_rating: int | None = Field(default=None, ge=1, le=5)
    syllabus_relevance_rating: int | None = Field(default=None, ge=1, le=5)


class ReviewModerationRequest(BaseModel):
    moderation_status: ModerationStatus
    note: str | None = Field(default=None, max_length=1000)


class ReviewOut(BaseModel):
    id: uuid.UUID
    resource_id: uuid.UUID
    resource_title: str | None = None
    user_id: uuid.UUID
    reviewer_name: str | None = None
    topic_id: uuid.UUID | None
    rating: int
    review_text: str | None
    language_accuracy_rating: int | None
    syllabus_relevance_rating: int | None
    moderation_status: str
    helpful_count: int
    created_at: datetime
    updated_at: datetime


class ResourceReviewsSummaryOut(BaseModel):
    resource_id: uuid.UUID
    average_rating: float | None
    review_count: int
    rating_distribution: dict[str, int]
    items: list[ReviewOut]
    disclaimer: str = (
        "User-generated reviews reflect personal student opinions and are separate "
        "from verified resource metadata and evidence-based AI coverage."
    )


class ReportCreateRequest(BaseModel):
    report_type: ReportType
    description: str = Field(min_length=10, max_length=2000)
    evidence_url: str | None = Field(default=None, max_length=500)


class ReportResolveRequest(BaseModel):
    status: ReportStatus
    resolution_note: str | None = Field(default=None, max_length=1500)


class ReportOut(BaseModel):
    id: uuid.UUID
    resource_id: uuid.UUID
    resource_title: str | None = None
    reporter_user_id: uuid.UUID | None
    reporter_name: str | None = None
    report_type: str
    description: str
    evidence_url: str | None
    status: str
    resolved_by: uuid.UUID | None
    resolution_note: str | None
    resolved_at: datetime | None
    created_at: datetime
    updated_at: datetime


class SubmissionCreateRequest(BaseModel):
    submission_type: SubmissionType
    target_resource_id: uuid.UUID | None = None
    target_topic_id: uuid.UUID | None = None
    payload_json: dict[str, Any]


class SubmissionUpdateRequest(BaseModel):
    payload_json: dict[str, Any]


class SubmissionReviewRequest(BaseModel):
    status: Literal["under_review", "approved", "rejected", "needs_changes"]
    review_note: str | None = Field(default=None, max_length=1500)


class SubmissionOut(BaseModel):
    id: uuid.UUID
    submitted_by: uuid.UUID | None
    submitter_name: str | None = None
    submission_type: str
    target_resource_id: uuid.UUID | None
    target_topic_id: uuid.UUID | None
    payload_json: dict[str, Any]
    status: str
    reviewer_id: uuid.UUID | None
    review_note: str | None
    reviewed_at: datetime | None
    duplicate_of_submission_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime


class NotificationOut(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    type: str
    title: str
    message: str
    link_path: str | None
    metadata_json: dict[str, Any] | None
    is_read: bool
    read_at: datetime | None
    created_at: datetime

    model_config = {"from_attributes": True}


class NotificationListOut(BaseModel):
    items: list[NotificationOut]
    total: int
    unread_count: int
    page: int
    page_size: int
    has_next: bool


class AdminUserOut(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    role: str
    is_active: bool
    is_email_verified: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class AdminUserRoleUpdateRequest(BaseModel):
    role: Literal["student", "contributor", "admin"]
    is_active: bool | None = None
