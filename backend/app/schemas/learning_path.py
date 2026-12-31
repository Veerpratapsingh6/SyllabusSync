"""Pydantic schemas for Phase C automated multi-subject resource generation & learning paths."""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

LanguagePref = Literal["en", "hi", "both"]
DiscoveryStatus = Literal[
    "not_searched",
    "candidate_found_unverified",
    "verified",
    "no_reliable_resource_found",
]


class GenerateLearningPathsRequest(BaseModel):
    syllabus_version_id: uuid.UUID
    subject_ids: list[uuid.UUID] | None = Field(default=None, max_length=50)
    preferred_language: LanguagePref | None = None


class SelectPrimaryPlaylistRequest(BaseModel):
    playlist_resource_id: uuid.UUID
    preferred_language: LanguagePref = "en"
    confirmed: bool = False


class SubjectRunItemOut(BaseModel):
    id: uuid.UUID
    subject_id: uuid.UUID
    subject_code: str
    subject_title: str
    background_job_id: uuid.UUID | None
    status: str
    stage: str
    youtube_units_used: int
    primary_playlist_resource_id: uuid.UUID | None
    primary_playlist_title: str | None = None
    primary_playlist_url: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None


class GenerationRunOut(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    syllabus_version_id: uuid.UUID
    preferred_language: str
    status: str
    total_subjects: int
    completed_subjects: int
    failed_subjects: int
    quota_limited_subjects: int
    youtube_units_used: int
    error_summary: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    reused_existing_run: bool = False
    items: list[SubjectRunItemOut] = Field(default_factory=list)
    youtube_quota: dict[str, Any] | None = None


class PlaylistCandidateOut(BaseModel):
    id: uuid.UUID
    playlist_resource_id: uuid.UUID
    title: str
    channel_title: str | None = None
    url: str
    thumbnail_url: str | None = None
    language: str
    video_count: int
    is_primary: bool
    rank_position: int
    verified_topic_count: int
    candidate_topic_count: int
    total_topics: int
    coverage_score: float
    language_match: bool
    availability_status: str
    selection_reason: str | None = None
    evaluated_at: datetime


class TopicRecommendationItemOut(BaseModel):
    id: uuid.UUID
    role: Literal["primary", "supplementary"]
    discovery_status: DiscoveryStatus
    resource_id: uuid.UUID | None = None
    video_resource_id: uuid.UUID | None = None
    title: str | None = None
    channel_title: str | None = None
    thumbnail_url: str | None = None
    video_position: int | None = None
    provider: str | None = None
    resource_type: str | None = None
    language: str | None = None
    url: str | None = None
    clickable_url: str | None = None
    timestamp_start_sec: int | None = None
    duration_seconds: int | None = None
    availability_status: str | None = None
    match_score: float | None = None
    match_reason: str | None = None
    search_attempted_at: datetime | None = None
    coverage_evidence_id: uuid.UUID | None = None
    evidence_tier: str | None = None
    ai_coverage_status: str | None = None
    human_verification_status: str | None = None
    transcript_excerpt: str | None = None
    timestamp_end_sec: int | None = None


class TopicLearningPathOut(BaseModel):
    topic_id: uuid.UUID
    title: str
    display_order: int
    estimated_minutes: int | None = None
    overall_discovery_status: DiscoveryStatus
    progress_status: Literal["not_started", "in_progress", "completed", "needs_revision"] = (
        "not_started"
    )
    completion_percent: int = 0
    last_studied_at: datetime | None = None
    completed_at: datetime | None = None
    personal_notes: str | None = None
    primary_recommendations: list[TopicRecommendationItemOut] = Field(default_factory=list)
    supplementary_recommendations: list[TopicRecommendationItemOut] = Field(default_factory=list)
    official_search_links: dict[str, str] = Field(default_factory=dict)


class UnitLearningPathOut(BaseModel):
    unit_id: uuid.UUID
    unit_number: int
    title: str
    topics: list[TopicLearningPathOut] = Field(default_factory=list)


class SubjectLearningPathOut(BaseModel):
    subject_id: uuid.UUID
    subject_code: str
    subject_title: str
    syllabus_version_id: uuid.UUID
    preferred_language: str
    latest_run_id: uuid.UUID | None = None
    latest_run_status: str | None = None
    latest_item_status: str | None = None
    latest_item_stage: str | None = None
    latest_item_error_code: str | None = None
    latest_item_error_message: str | None = None
    primary_playlist: PlaylistCandidateOut | None = None
    alternative_playlists: list[PlaylistCandidateOut] = Field(default_factory=list)
    summary_counts: dict[str, int] = Field(default_factory=dict)
    progress_summary: dict[str, Any] = Field(default_factory=dict)
    playback_tracking_supported: bool = False
    playback_tracking_note: str = (
        "External YouTube links do not report reliable playback position. "
        "Study progress is tracked independently and never auto-completed on link click."
    )
    units: list[UnitLearningPathOut] = Field(default_factory=list)
    youtube_quota: dict[str, Any] | None = None


class QuotaSnapshotItemOut(BaseModel):
    provider: str
    usage_date: str
    units_used: int
    soft_limit: int
    hard_limit: int
    remaining: int
