"""Pydantic v2 schemas for Phase 6: transcripts, embeddings, and coverage intelligence."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field

TranscriptSourceType = Literal[
    "creator_oauth_caption",
    "open_licensed_transcript",
    "contributor_submitted",
    "user_provided",
    "description_chapters_only",
    "none_available",
]
TranscriptVerificationStatus = Literal["unverified", "verified", "rejected"]
TranscriptFormat = Literal["vtt", "srt", "plain", "chapters"]

CoverageStatus = Literal[
    "fully_covered",
    "partially_covered",
    "missing",
    "unknown_not_verified",
]
HumanVerificationStatus = Literal["unverified", "confirmed", "corrected", "disputed"]
EvidenceTier = Literal[
    "tier1_transcript_verified",
    "tier1_transcript_unverified",
    "official_syllabus_toc",
    "tier2_chapters_description",
    "tier3_title_metadata_only",
    "none_insufficient",
]


class TranscriptSegment(BaseModel):
    start_sec: int | None = Field(default=None, ge=0)
    end_sec: int | None = Field(default=None, ge=0)
    text: str = Field(min_length=1, max_length=2000)


class TranscriptSubmitRequest(BaseModel):
    source_type: TranscriptSourceType
    format: TranscriptFormat = "plain"
    language: Literal["en", "hi", "hinglish", "other"] = "en"
    content: str = Field(min_length=1, max_length=500_000)
    license_note: str | None = Field(default=None, max_length=1000)


class TranscriptVerifyRequest(BaseModel):
    verification_status: Literal["verified", "rejected"]
    license_note: str | None = Field(default=None, max_length=1000)


class TranscriptOut(BaseModel):
    id: uuid.UUID
    resource_id: uuid.UUID
    source_type: str
    language: str
    full_text_storage_key: str | None
    segment_count: int
    segments_preview: list[dict[str, Any]]
    license_note: str | None
    sha256_hash: str | None
    verification_status: str
    submitted_by: uuid.UUID | None
    fetched_at: datetime | None
    created_at: datetime
    updated_at: datetime


class EmbeddingProfileOut(BaseModel):
    id: uuid.UUID
    provider: str
    model_name: str
    dimensions: int
    task_type: str
    is_l2_normalized: bool
    distance_metric: str
    is_active: bool
    notes: str | None

    model_config = {"from_attributes": True}


class EmbeddingSearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=400)
    task_type: Literal["RETRIEVAL_DOCUMENT", "SEMANTIC_SIMILARITY"] = "SEMANTIC_SIMILARITY"
    entity_types: (
        list[Literal["topic", "subtopic", "resource_metadata", "transcript_chunk"]] | None
    ) = None
    limit: int = Field(default=10, ge=1, le=30)


class EmbeddingSearchHit(BaseModel):
    embedding_id: uuid.UUID
    entity_type: str
    entity_id: uuid.UUID
    chunk_index: int
    chunk_text_preview: str | None
    start_sec: int | None
    end_sec: int | None
    cosine_similarity: float


class EmbeddingSearchResponse(BaseModel):
    profile: EmbeddingProfileOut
    hits: list[EmbeddingSearchHit]


class CoverageEvidenceOut(BaseModel):
    id: uuid.UUID
    topic_id: uuid.UUID
    subtopic_id: uuid.UUID | None
    resource_id: uuid.UUID
    resource_title: str | None = None
    resource_type: str | None = None
    resource_url: str | None = None
    resource_cost_type: str | None = None
    video_resource_id: uuid.UUID | None
    video_title: str | None = None
    video_url: str | None = None
    transcript_source_type: str | None = None
    transcript_verification_status: str | None = None
    transcript_fetched_at: datetime | None = None
    evidence_provenance: str | None = None
    evidence_tier: str
    ai_coverage_status: str
    effective_coverage_status: str
    coverage_reason_code: str
    ai_confidence_score: Decimal
    semantic_similarity_score: Decimal | None
    timestamp_start_sec: int | None
    timestamp_end_sec: int | None
    transcript_excerpt: str | None
    explanation: str
    analysis_model: str
    prompt_version: str
    evidence_hash: str
    is_current: bool
    superseded_by_id: uuid.UUID | None
    human_verification_status: str
    human_corrected_status: str | None
    human_verified_by: uuid.UUID | None
    human_verified_at: datetime | None
    human_correction_note: str | None
    pending_human_recheck: bool
    created_at: datetime


class CoverageAnalyzeRequest(BaseModel):
    subject_id: uuid.UUID | None = None
    topic_ids: list[uuid.UUID] | None = Field(default=None, max_length=100)
    resource_ids: list[uuid.UUID] | None = Field(default=None, max_length=50)
    preferred_language: Literal["en", "hi", "both"] | None = None
    force: bool = False


class CoverageVerifyRequest(BaseModel):
    human_verification_status: Literal["confirmed", "corrected", "disputed"]
    human_corrected_status: CoverageStatus | None = None
    human_correction_note: str | None = Field(default=None, max_length=2000)


class CoverageLLMVerdict(BaseModel):
    """Strict Pydantic schema for Gemini coverage verification output."""

    ai_coverage_status: CoverageStatus
    ai_confidence_score: float = Field(ge=0.0, le=1.0)
    coverage_reason_code: str = Field(min_length=2, max_length=64)
    explanation: str = Field(min_length=5, max_length=1500)
    matched_chunk_index: int | None = Field(default=None, ge=0)
    cited_excerpt: str | None = Field(default=None, max_length=800)


class TopicCoverageSummary(BaseModel):
    topic_id: uuid.UUID
    topic_title: str
    display_order: int
    effective_status: str
    discovery_status: str | None = None
    has_contradictory_evidence: bool = False
    ai_status_counts: dict[str, int]
    human_status_counts: dict[str, int]
    evidence_tier_counts: dict[str, int]
    evidence_items: list[CoverageEvidenceOut]
    student_progress: dict[str, Any] | None = None


class UnitCoverageSummary(BaseModel):
    unit_id: uuid.UUID
    unit_number: int
    unit_title: str
    topics: list[TopicCoverageSummary]


class SubjectCoverageResponse(BaseModel):
    subject_id: uuid.UUID
    subject_code: str
    subject_title: str
    total_topics: int
    evaluated_topics_count: int = 0
    unknown_share_percent: float = 0.0
    suppress_coverage_percentage: bool = False
    ai_coverage_counts: dict[str, int]
    human_verification_counts: dict[str, int]
    evidence_tier_counts: dict[str, int]
    student_progress_counts: dict[str, int] | None = None
    units: list[UnitCoverageSummary]
    notices: list[str] = Field(default_factory=list)


class TopicCoverageDetailResponse(BaseModel):
    topic_id: uuid.UUID
    topic_title: str
    subject_id: uuid.UUID
    current_evidence: list[CoverageEvidenceOut]
    history_evidence: list[CoverageEvidenceOut]
    student_progress: dict[str, Any] | None = None
