"""Pydantic v2 schemas for Phase 8: student dashboard, progress, and personalised study planner."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

ProgressStatus = Literal["not_started", "in_progress", "completed", "needs_revision"]
StudyPlanStatus = Literal["active", "paused", "completed", "archived"]
StudyTaskType = Literal["learn", "practice", "revision", "buffer"]
LanguagePref = Literal["en", "hi", "both"]
DifficultyPref = Literal["beginner", "balanced", "intensive"]


class AcademicContextOut(BaseModel):
    university_id: uuid.UUID | None = None
    university_name: str | None = None
    programme_id: uuid.UUID | None = None
    programme_name: str | None = None
    department_id: uuid.UUID | None = None
    department_name: str | None = None
    academic_regulation_id: uuid.UUID | None = None
    academic_regulation_name: str | None = None
    syllabus_version_id: uuid.UUID | None = None
    syllabus_version_label: str | None = None
    current_semester_id: uuid.UUID | None = None
    current_semester_label: str | None = None
    custom_university_name: str | None = None
    has_profile: bool = False


class DashboardSubjectSummary(BaseModel):
    subject_id: uuid.UUID
    code: str
    title: str
    credits: Decimal
    subject_type: str
    total_topics: int
    student_progress_counts: dict[str, int]
    student_completion_percent: float
    ai_coverage_counts: dict[str, int]
    human_verification_counts: dict[str, int]


class RecentActivityItem(BaseModel):
    activity_type: Literal[
        "progress_update", "task_completed", "bookmark_added", "comparison_saved"
    ]
    title: str
    subtitle: str | None = None
    timestamp: datetime
    link: str | None = None


class DashboardPlanSnapshot(BaseModel):
    id: uuid.UUID
    title: str
    status: str
    target_completion_date: date
    total_tasks: int
    completed_tasks: int
    overdue_tasks: int = 0
    completion_percent: float
    origin: str


class SavedSyllabusSummaryOut(BaseModel):
    id: uuid.UUID
    version_label: str
    visibility: str
    approval_status: str
    source_upload_id: uuid.UUID | None = None
    subject_count: int = 0
    selected_count: int = 0
    created_at: datetime


class SavedSubjectLearningPathSummaryOut(BaseModel):
    subject_id: uuid.UUID
    syllabus_version_id: uuid.UUID
    syllabus_version_label: str | None = None
    code: str
    title: str
    preferred_language: str
    learning_path_status: Literal["ready", "partial", "in_progress", "not_generated", "unavailable"]
    primary_playlist_title: str | None = None
    primary_playlist_url: str | None = None
    total_topics: int
    completed_topics: int
    in_progress_topics: int
    needs_revision_topics: int = 0
    pending_topics: int
    completion_percent: float
    last_studied_at: datetime | None = None
    resume_url: str


class DashboardTaskSnapshotOut(BaseModel):
    id: uuid.UUID
    study_plan_id: uuid.UUID
    plan_title: str
    topic_id: uuid.UUID
    topic_title: str
    subject_code: str
    task_type: str
    task_status: str
    scheduled_date: date
    estimated_minutes: int
    is_overdue: bool = False


class DashboardSummaryOut(BaseModel):
    user_name: str
    user_role: str
    setup_state: Literal[
        "no_syllabus_uploaded",
        "syllabus_uploaded_no_selection",
        "subjects_selected_no_resources",
        "resource_generation_in_progress",
        "learning_path_ready",
        "learning_path_partial",
        "learning_path_unavailable",
    ] = "no_syllabus_uploaded"
    academic_context: AcademicContextOut
    saved_syllabi: list[SavedSyllabusSummaryOut] = Field(default_factory=list)
    saved_subjects: list[SavedSubjectLearningPathSummaryOut] = Field(default_factory=list)
    last_studied_subject: SavedSubjectLearningPathSummaryOut | None = None
    last_accessed_learning_path: dict[str, Any] | None = None
    upcoming_tasks: list[DashboardTaskSnapshotOut] = Field(default_factory=list)
    overdue_tasks: list[DashboardTaskSnapshotOut] = Field(default_factory=list)
    enrolled_subjects: list[DashboardSubjectSummary]
    total_topics: int
    student_progress_counts: dict[str, int]
    ai_coverage_counts: dict[str, int]
    human_verification_counts: dict[str, int]
    active_plans: list[DashboardPlanSnapshot]
    study_stats: dict[str, Any]
    recent_activity: list[RecentActivityItem]
    notices: list[str] = Field(default_factory=list)


class ProgressUpsertRequest(BaseModel):
    syllabus_version_id: uuid.UUID
    topic_id: uuid.UUID
    subtopic_id: uuid.UUID | None = None
    status: ProgressStatus
    completion_percent: int = Field(ge=0, le=100)
    confidence_self_rating: int | None = Field(default=None, ge=1, le=5)
    personal_notes: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def validate_completed_percent(self) -> "ProgressUpsertRequest":
        if self.status == "completed" and self.completion_percent != 100:
            self.completion_percent = 100
        elif self.status == "not_started" and self.completion_percent > 0:
            self.completion_percent = 0
        return self


class ProgressOut(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    syllabus_version_id: uuid.UUID
    topic_id: uuid.UUID
    subtopic_id: uuid.UUID | None
    status: str
    completion_percent: int
    confidence_self_rating: int | None
    personal_notes: str | None
    completed_at: datetime | None
    last_studied_at: datetime | None
    updated_at: datetime

    model_config = {"from_attributes": True}


class AIStudyTipsOutput(BaseModel):
    """Strict Pydantic schema for optional Gemini pacing advice (no fake topics/URLs)."""

    pacing_summary: str = Field(min_length=5, max_length=800)
    focus_tips: list[str] = Field(default_factory=list, max_length=6)
    revision_advice: str = Field(min_length=5, max_length=600)


HoursMode = Literal["daily", "weekly"]
TaskStatus = Literal["pending", "in_progress", "completed"]


class StudyPlanGenerateRequest(BaseModel):
    syllabus_version_id: uuid.UUID
    subject_id: uuid.UUID | None = None
    subject_ids: list[uuid.UUID] | None = Field(default=None, max_length=50)
    title: str = Field(min_length=2, max_length=200)
    daily_study_hours: Decimal = Field(gt=0, le=16)
    hours_mode: HoursMode = "daily"
    weekly_study_hours: Decimal | None = Field(default=None, gt=0, le=112)
    study_days_of_week: list[int] | None = Field(default=None, max_length=7)
    start_date: date
    target_completion_date: date
    preferred_language: LanguagePref = "en"
    difficulty_preference: DifficultyPref = "balanced"
    priority_subject_ids: list[uuid.UUID] = Field(default_factory=list, max_length=20)
    include_revision_and_buffer: bool = True
    exclude_completed_topics: bool = True
    use_ai_tips: bool = True

    @model_validator(mode="after")
    def validate_dates_and_days(self) -> "StudyPlanGenerateRequest":
        if self.target_completion_date < self.start_date:
            raise ValueError("target_completion_date must be on or after start_date.")
        if self.hours_mode == "weekly" and self.weekly_study_hours is None:
            raise ValueError("weekly_study_hours is required when hours_mode is 'weekly'.")
        if self.study_days_of_week is not None:
            if not self.study_days_of_week:
                raise ValueError("study_days_of_week must contain at least one day (0=Mon..6=Sun).")
            if any(d < 0 or d > 6 for d in self.study_days_of_week):
                raise ValueError("study_days_of_week values must be between 0 (Mon) and 6 (Sun).")
        return self


class StudyPlanUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=200)
    daily_study_hours: Decimal | None = Field(default=None, gt=0, le=16)
    hours_mode: HoursMode | None = None
    weekly_study_hours: Decimal | None = Field(default=None, gt=0, le=112)
    study_days_of_week: list[int] | None = Field(default=None, max_length=7)
    target_completion_date: date | None = None
    preferred_language: LanguagePref | None = None
    difficulty_preference: DifficultyPref | None = None
    status: StudyPlanStatus | None = None

    @model_validator(mode="after")
    def validate_days(self) -> "StudyPlanUpdateRequest":
        if self.study_days_of_week is not None:
            if not self.study_days_of_week:
                raise ValueError("study_days_of_week must contain at least one day (0=Mon..6=Sun).")
            if any(d < 0 or d > 6 for d in self.study_days_of_week):
                raise ValueError("study_days_of_week values must be between 0 (Mon) and 6 (Sun).")
        return self


class StudyPlanTaskCreateRequest(BaseModel):
    topic_id: uuid.UUID
    subtopic_id: uuid.UUID | None = None
    recommended_resource_id: uuid.UUID | None = None
    task_type: StudyTaskType = "learn"
    scheduled_date: date
    week_number: int | None = Field(default=None, ge=1, le=104)
    estimated_minutes: int = Field(gt=0, le=960)
    notes: str | None = Field(default=None, max_length=1500)


class StudyPlanTaskUpdateRequest(BaseModel):
    task_type: StudyTaskType | None = None
    scheduled_date: date | None = None
    week_number: int | None = Field(default=None, ge=1, le=104)
    estimated_minutes: int | None = Field(default=None, gt=0, le=960)
    is_completed: bool | None = None
    task_status: TaskStatus | None = None
    sync_topic_progress: bool = True
    display_order: int | None = Field(default=None, ge=0)
    notes: str | None = Field(default=None, max_length=1500)


class StudyPlanTaskOut(BaseModel):
    id: uuid.UUID
    study_plan_id: uuid.UUID
    topic_id: uuid.UUID
    topic_title: str | None = None
    unit_number: int | None = None
    unit_title: str | None = None
    subject_id: uuid.UUID | None = None
    subject_code: str | None = None
    subject_title: str | None = None
    subtopic_id: uuid.UUID | None
    recommended_resource_id: uuid.UUID | None
    recommended_resource_title: str | None = None
    recommended_resource_url: str | None = None
    recommended_resource_cost_type: str | None = None
    recommended_video_resource_id: uuid.UUID | None = None
    recommended_video_title: str | None = None
    recommended_video_url: str | None = None
    recommended_timestamp_sec: int | None = None
    resource_role: str | None = None
    task_type: str
    task_status: str = "pending"
    scheduled_date: date
    week_number: int
    estimated_minutes: int
    is_completed: bool
    is_overdue: bool = False
    completed_at: datetime | None
    display_order: int
    notes: str | None
    is_student_edited: bool = False


class StudyPlanSummaryOut(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    syllabus_version_id: uuid.UUID
    subject_id: uuid.UUID | None
    subject_ids: list[uuid.UUID] = Field(default_factory=list)
    subject_codes: list[str] = Field(default_factory=list)
    title: str
    daily_study_hours: Decimal
    hours_mode: str = "daily"
    weekly_study_hours: Decimal | None = None
    study_days_of_week: list[int] | None = None
    start_date: date
    target_completion_date: date
    preferred_language: str
    difficulty_preference: str
    status: str
    version_number: int
    generation_meta_json: dict[str, Any] | None
    total_tasks: int
    completed_tasks: int
    in_progress_tasks: int = 0
    pending_tasks: int = 0
    overdue_tasks: int = 0
    completion_percent: float
    total_estimated_minutes: int
    remaining_estimated_minutes: int = 0
    created_at: datetime
    updated_at: datetime


class StudyPlanDetailOut(StudyPlanSummaryOut):
    tasks: list[StudyPlanTaskOut] = Field(default_factory=list)
    weeks_summary: list[dict[str, Any]] = Field(default_factory=list)
