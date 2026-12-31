"""Pydantic v2 schemas for Phase 7: playlist sync, comparison, combine plan, and evaluation."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field


class PlaylistSyncRequest(BaseModel):
    playlist_resource_id: uuid.UUID | None = None
    playlist_url: str | None = Field(default=None, max_length=500)
    max_pages: int = Field(default=3, ge=1, le=6)
    async_job: bool = False


class PlaylistAddVideoRequest(BaseModel):
    video_resource_id: uuid.UUID
    position: int = Field(ge=1, le=5000)


class PlaylistVideoOut(BaseModel):
    position: int
    video_resource_id: uuid.UUID
    title: str
    url: str
    duration_seconds: int | None
    language: str
    cost_type: str
    verification_status: str
    has_caption_metadata: bool | None
    transcript_count: int
    best_evidence_tier: str
    added_to_playlist_at: datetime | None = None


class PlaylistSummaryOut(BaseModel):
    playlist_id: uuid.UUID
    resource_id: uuid.UUID
    title: str
    channel_title: str | None
    url: str
    language: str
    cost_type: str
    difficulty_level: str
    verification_status: str
    video_count: int
    total_duration_seconds: int | None
    sync_status: str
    last_synced_at: datetime | None
    caption_ready_count: int
    transcript_ready_count: int


class PlaylistDetailOut(PlaylistSummaryOut):
    description: str | None = None
    external_id: str | None = None
    videos: list[PlaylistVideoOut] = Field(default_factory=list)


class PlaylistComparisonRequest(BaseModel):
    subject_id: uuid.UUID
    playlist_resource_ids: list[uuid.UUID] = Field(min_length=2, max_length=6)
    preferred_language: Literal["en", "hi", "both"] | None = None
    language_filter: Literal["en", "hi", "hinglish", "other"] | None = None
    cost_filter: Literal["free", "paid", "freemium", "preview_only", "library_only"] | None = None


class TopicPlaylistCell(BaseModel):
    playlist_resource_id: uuid.UUID
    ai_coverage_status: str
    effective_coverage_status: str
    human_verification_status: str
    evidence_tier: str
    coverage_reason_code: str
    source_origin: Literal["verified_human", "ai_evidence", "insufficient_evidence"]
    ai_confidence_score: Decimal | None = None
    semantic_similarity_score: Decimal | None = None
    best_video_resource_id: uuid.UUID | None = None
    best_video_title: str | None = None
    best_video_url: str | None = None
    best_video_duration_seconds: int | None = None
    timestamp_start_sec: int | None = None
    timestamp_end_sec: int | None = None
    transcript_excerpt: str | None = None


class TopicComparisonRow(BaseModel):
    unit_id: uuid.UUID
    unit_number: int
    unit_title: str
    topic_id: uuid.UUID
    topic_title: str
    display_order: int
    overall_status: str
    cells: list[TopicPlaylistCell]
    student_progress: dict[str, Any] | None = None


class PlaylistEvaluationScore(BaseModel):
    playlist_resource_id: uuid.UUID
    title: str
    channel_title: str | None
    url: str
    language: str
    cost_type: str
    difficulty_level: str
    verification_status: str
    sync_status: str
    video_count: int
    total_duration_seconds: int | None
    total_topics: int
    fully_covered_count: int
    partially_covered_count: int
    missing_count: int
    unknown_not_verified_count: int
    coverage_percent: float
    suppress_coverage_percentage: bool = False
    unknown_share_percent: float = 0.0
    comparison_score: float = 0.0
    score_explanation: str | None = None
    language_match: bool | None = None
    unit_coverage: list[dict[str, Any]] = Field(default_factory=list)
    evidence_backed_percent: float
    human_verified_topic_count: int
    accessibility_caption_ratio: float
    transcript_availability_ratio: float
    quality_indicators: dict[str, Any]
    is_ai_assessment: bool = True
    assessment_disclaimer: str


class CombineRecommendationStep(BaseModel):
    topic_id: uuid.UUID
    topic_title: str
    unit_number: int
    chosen_playlist_resource_id: uuid.UUID
    chosen_playlist_title: str
    chosen_video_resource_id: uuid.UUID | None = None
    chosen_video_title: str | None = None
    chosen_video_url: str | None = None
    timestamp_start_sec: int | None = None
    effective_status: str
    evidence_tier: str
    source_origin: str
    estimated_duration_seconds: int | None = None


class PlaylistComparisonResponse(BaseModel):
    subject_id: uuid.UUID
    subject_code: str
    subject_title: str
    total_topics: int
    playlists: list[PlaylistEvaluationScore]
    topic_matrix: list[TopicComparisonRow]
    missing_topics: list[dict[str, Any]]
    unknown_topics: list[dict[str, Any]]
    combine_plan: list[CombineRecommendationStep]
    combine_summary: dict[str, Any]
    student_progress_counts: dict[str, int] | None = None
    notices: list[str] = Field(default_factory=list)


class SavedComparisonCreateRequest(BaseModel):
    subject_id: uuid.UUID
    name: str = Field(min_length=2, max_length=160)
    playlist_resource_ids: list[uuid.UUID] = Field(min_length=2, max_length=6)
    notes: str | None = Field(default=None, max_length=2000)


class SavedComparisonOut(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    subject_id: uuid.UUID
    name: str
    playlist_resource_ids: list[uuid.UUID]
    notes: str | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ResourceEvaluationOut(BaseModel):
    resource_id: uuid.UUID
    title: str
    resource_type: str
    external_provider: str
    url: str
    language: str
    difficulty_level: str
    cost_type: str
    legal_link_type: str
    duration_seconds: int | None
    verified_metadata: dict[str, Any]
    accessibility: dict[str, Any]
    syllabus_alignment: dict[str, Any]
    ai_assessment: dict[str, Any]
    quality_indicators: dict[str, Any]
    notices: list[str] = Field(default_factory=list)
