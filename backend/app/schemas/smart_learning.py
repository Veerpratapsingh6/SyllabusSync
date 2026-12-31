"""Pydantic v2 schemas for Phase G smart learning, AI study aids, and practice assessments.

All Gemini output schemas deliberately avoid `gt=0` / `exclusiveMinimum` (using `ge=1` or
`ge=0`) to remain compatible with google-genai Schema conversion.
"""

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

AidType = Literal["explain", "notes", "summary"]
DifficultyLevel = Literal["beginner", "intermediate", "exam_ready"]
AidLanguage = Literal["en", "hi", "both"]
PracticeLanguage = Literal["en", "hi"]
GroundingMode = Literal["transcript_grounded", "syllabus_only"]


# ---------- Strict Gemini Output Schemas ----------
class AIStudyAidSection(BaseModel):
    heading: str = Field(min_length=2, max_length=160)
    body: str = Field(min_length=10, max_length=2000)


class AIStudyAidOutput(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    overview: str = Field(min_length=10, max_length=1200)
    sections: list[AIStudyAidSection] = Field(min_length=1, max_length=8)
    key_takeaways: list[str] = Field(min_length=1, max_length=8)
    worked_example: str | None = Field(default=None, max_length=1800)


class AIPracticeQuestionItem(BaseModel):
    stem: str = Field(min_length=10, max_length=800)
    options: list[str] = Field(min_length=4, max_length=4)
    correct_option_index: int = Field(ge=0, le=3)
    explanation: str = Field(min_length=10, max_length=1000)
    source_reference: str | None = Field(default=None, max_length=240)


class AIPracticeQuestionsOutput(BaseModel):
    questions: list[AIPracticeQuestionItem] = Field(min_length=1, max_length=10)


# ---------- G2 Study Aids API Schemas ----------
class StudyAidGenerateRequest(BaseModel):
    aid_type: AidType = "explain"
    difficulty: DifficultyLevel = "beginner"
    language: AidLanguage = "en"
    force: bool = False


class TopicStudyAidOut(BaseModel):
    id: uuid.UUID
    topic_id: uuid.UUID
    aid_type: AidType
    difficulty: DifficultyLevel
    language: AidLanguage
    content_json: dict[str, Any]
    grounding_mode: GroundingMode
    grounding_sources_json: list[dict[str, Any]]
    grounding_disclaimer: str
    model_name: str
    prompt_version: str
    cached_from_db: bool = False
    created_at: datetime
    updated_at: datetime


# ---------- G3 Practice & Assessment API Schemas ----------
class PracticeGenerateRequest(BaseModel):
    count: int = Field(default=5, ge=1, le=8)
    difficulty: DifficultyLevel = "intermediate"
    language: PracticeLanguage = "en"


class PracticeQuestionOut(BaseModel):
    """Pre-submission question view — NEVER includes correct_option_index or explanation."""

    id: uuid.UUID
    topic_id: uuid.UUID
    difficulty: DifficultyLevel
    language: PracticeLanguage
    stem: str
    options: list[str]
    grounding_mode: GroundingMode
    source_reference: str | None = None
    created_at: datetime


class PracticeAnswerItem(BaseModel):
    question_id: uuid.UUID
    selected_option_index: int = Field(ge=0, le=3)


class PracticeAttemptSubmitRequest(BaseModel):
    answers: list[PracticeAnswerItem] = Field(min_length=1, max_length=20)


class GradedAnswerOut(BaseModel):
    question_id: uuid.UUID
    stem: str
    options: list[str]
    selected_option_index: int
    correct_option_index: int
    is_correct: bool
    explanation: str
    source_reference: str | None = None


class PracticeAttemptOut(BaseModel):
    id: uuid.UUID
    topic_id: uuid.UUID
    score: int
    total_questions: int
    accuracy_percent: float
    submitted_at: datetime
    answers: list[GradedAnswerOut] = Field(default_factory=list)
    progress_modified: bool = False
    progress_note: str = (
        "Quiz attempts are tracked separately and never automatically mark a syllabus "
        "topic as completed."
    )


# ---------- G1: Unified Topic Workspace ----------
class WorkspaceResourceOut(BaseModel):
    resource_id: uuid.UUID
    video_resource_id: uuid.UUID | None = None
    role: Literal["primary", "supplementary"]
    title: str | None = None
    url: str | None = None
    clickable_url: str | None = None
    provider: str | None = None
    language: str | None = None
    duration_seconds: int | None = None
    timestamp_start_sec: int | None = None
    discovery_status: str | None = None
    match_reason: str | None = None


class TopicWorkspaceOut(BaseModel):
    topic_id: uuid.UUID
    subject_id: uuid.UUID
    subject_code: str
    subject_title: str
    syllabus_version_id: uuid.UUID
    syllabus_visibility: str
    unit_id: uuid.UUID
    unit_number: int
    unit_title: str
    title: str
    description: str | None = None
    difficulty_level: str | None = None
    estimated_minutes: int | None = None
    keywords: list[str] = Field(default_factory=list)
    subtopics: list[dict[str, Any]] = Field(default_factory=list)
    primary_resources: list[WorkspaceResourceOut] = Field(default_factory=list)
    supplementary_resources: list[WorkspaceResourceOut] = Field(default_factory=list)
    recommended_books: list[dict[str, Any]] = Field(default_factory=list)
    coverage_summary: dict[str, int] = Field(default_factory=dict)
    human_verification_summary: dict[str, int] = Field(default_factory=dict)
    student_progress: dict[str, Any] | None = None
    study_aids: list[TopicStudyAidOut] = Field(default_factory=list)
    practice_question_count: int = 0
    practice_attempts_count: int = 0
    latest_practice_accuracy: float | None = None
    playback_tracking_supported: bool = False
    playback_tracking_note: str = (
        "External YouTube links do not report reliable playback position. "
        "Study progress and quiz performance are tracked independently."
    )


# ---------- G4: Smart Revision ----------
class RevisionSuggestionOut(BaseModel):
    topic_id: uuid.UUID
    topic_title: str
    subject_id: uuid.UUID
    subject_code: str
    subject_title: str
    syllabus_version_id: uuid.UUID
    unit_number: int
    unit_title: str
    priority_score: int
    reasons: list[str]
    status: str
    confidence_self_rating: int | None = None
    latest_quiz_accuracy: float | None = None
    last_studied_at: datetime | None = None
    days_since_studied: int | None = None
    has_pending_revision_task: bool = False


class RevisionScheduleRequest(BaseModel):
    study_plan_id: uuid.UUID
    topic_id: uuid.UUID
    scheduled_date: date
    estimated_minutes: int = Field(default=30, ge=10, le=240)
    notes: str | None = Field(default=None, max_length=1000)
    confirmed: bool = False


# ---------- G5: Learning Analytics ----------
class UnitAnalyticsOut(BaseModel):
    unit_id: uuid.UUID
    unit_number: int
    unit_title: str
    total_topics: int
    completed_topics: int
    in_progress_topics: int
    needs_revision_topics: int
    not_started_topics: int
    completion_percent: float


class SubjectAnalyticsOut(BaseModel):
    subject_id: uuid.UUID
    subject_code: str
    subject_title: str
    total_topics: int
    completed_topics: int
    in_progress_topics: int
    needs_revision_topics: int
    not_started_topics: int
    completion_percent: float
    units: list[UnitAnalyticsOut] = Field(default_factory=list)


class LearningAnalyticsOut(BaseModel):
    timezone: str
    total_subjects: int
    total_topics: int
    completed_topics: int
    in_progress_topics: int
    needs_revision_topics: int
    not_started_topics: int
    overall_completion_percent: float
    planned_minutes_total: int
    completed_minutes_total: int
    remaining_minutes_total: int
    planned_tasks_total: int
    completed_tasks_total: int
    overdue_tasks_count: int
    active_study_days: int
    active_dates: list[str] = Field(default_factory=list)
    current_streak_days: int
    longest_streak_days: int
    practice_attempts_total: int
    average_quiz_accuracy: float | None = None
    accuracy_trend: list[dict[str, Any]] = Field(default_factory=list)
    subjects: list[SubjectAnalyticsOut] = Field(default_factory=list)
    playback_tracking_supported: bool = False
    analytics_note: str = (
        "Analytics reflect recorded study plans, manual topic progress, and quiz attempts only. "
        "External YouTube watch time and playback position are not tracked or fabricated."
    )


# ---------- G6: Next Best Action Recommendations ----------
class NextRecommendationOut(BaseModel):
    topic_id: uuid.UUID
    topic_title: str
    subject_id: uuid.UUID
    subject_code: str
    subject_title: str
    unit_number: int
    unit_title: str
    priority_score: int
    reason_code: str
    rationale: str
    has_saved_resource: bool
    primary_video_title: str | None = None
    primary_video_url: str | None = None
    recommended_timestamp_sec: int | None = None
    overdue_task_id: uuid.UUID | None = None
    action_url: str
