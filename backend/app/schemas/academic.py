"""Pydantic v2 DTOs for multi-university academic hierarchy and admin core."""

import re
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, field_validator

T = TypeVar("T")

_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


class PaginatedResponse(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int
    has_next: bool


# ---------- University ----------
class UniversityCreate(BaseModel):
    name: str = Field(min_length=2, max_length=240)
    short_name: str | None = Field(default=None, max_length=60)
    slug: str = Field(min_length=2, max_length=120)
    country: str = Field(default="India", min_length=2, max_length=100)
    state: str | None = Field(default=None, max_length=100)
    city: str | None = Field(default=None, max_length=100)
    official_website: str | None = Field(default=None, max_length=512)
    logo_url: str | None = Field(default=None, max_length=512)
    is_verified: bool = False

    @field_validator("slug")
    @classmethod
    def check_slug(cls, value: str) -> str:
        s = value.strip().lower()
        if not _SLUG_RE.match(s):
            raise ValueError("slug must be lowercase alphanumeric words separated by hyphens.")
        return s

    @field_validator("official_website", "logo_url")
    @classmethod
    def check_url(cls, value: str | None) -> str | None:
        if value is None or value.strip() == "":
            return None
        v = value.strip()
        if not v.startswith(("https://", "http://")):
            raise ValueError("URL must start with http:// or https://")
        return v


class UniversityUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=240)
    short_name: str | None = Field(default=None, max_length=60)
    country: str | None = Field(default=None, min_length=2, max_length=100)
    state: str | None = Field(default=None, max_length=100)
    city: str | None = Field(default=None, max_length=100)
    official_website: str | None = Field(default=None, max_length=512)
    logo_url: str | None = Field(default=None, max_length=512)
    is_verified: bool | None = None

    @field_validator("official_website", "logo_url")
    @classmethod
    def check_url(cls, value: str | None) -> str | None:
        if value is None or value.strip() == "":
            return None
        v = value.strip()
        if not v.startswith(("https://", "http://")):
            raise ValueError("URL must start with http:// or https://")
        return v


class UniversityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    short_name: str | None
    slug: str
    country: str
    state: str | None
    city: str | None
    official_website: str | None
    logo_url: str | None
    is_verified: bool
    is_archived: bool
    archived_at: datetime | None
    created_at: datetime
    updated_at: datetime


# ---------- Programme ----------
class ProgrammeCreate(BaseModel):
    university_id: uuid.UUID
    name: str = Field(min_length=2, max_length=200)
    code: str = Field(min_length=1, max_length=40)
    degree_level: str | None = Field(default=None, max_length=60)
    duration_years: Decimal | None = Field(default=None, ge=Decimal("0.5"), le=Decimal("10"))


class ProgrammeUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    code: str | None = Field(default=None, min_length=1, max_length=40)
    degree_level: str | None = Field(default=None, max_length=60)
    duration_years: Decimal | None = Field(default=None, ge=Decimal("0.5"), le=Decimal("10"))


class ProgrammeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    university_id: uuid.UUID
    name: str
    code: str
    degree_level: str | None
    duration_years: Decimal | None
    is_archived: bool
    created_at: datetime
    updated_at: datetime


# ---------- Department ----------
class DepartmentCreate(BaseModel):
    university_id: uuid.UUID
    programme_id: uuid.UUID | None = None
    name: str = Field(min_length=2, max_length=200)
    code: str = Field(min_length=1, max_length=40)


class DepartmentUpdate(BaseModel):
    programme_id: uuid.UUID | None = None
    name: str | None = Field(default=None, min_length=2, max_length=200)
    code: str | None = Field(default=None, min_length=1, max_length=40)


class DepartmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    university_id: uuid.UUID
    programme_id: uuid.UUID | None
    name: str
    code: str
    is_archived: bool
    created_at: datetime
    updated_at: datetime


# ---------- Academic Regulation ----------
class AcademicRegulationCreate(BaseModel):
    university_id: uuid.UUID
    programme_id: uuid.UUID
    department_id: uuid.UUID | None = None
    name: str = Field(min_length=2, max_length=160)
    effective_from_year: int = Field(ge=1950, le=2100)
    effective_to_year: int | None = Field(default=None, ge=1950, le=2100)


class AcademicRegulationUpdate(BaseModel):
    department_id: uuid.UUID | None = None
    name: str | None = Field(default=None, min_length=2, max_length=160)
    effective_from_year: int | None = Field(default=None, ge=1950, le=2100)
    effective_to_year: int | None = Field(default=None, ge=1950, le=2100)


class AcademicRegulationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    university_id: uuid.UUID
    programme_id: uuid.UUID
    department_id: uuid.UUID | None
    name: str
    effective_from_year: int
    effective_to_year: int | None
    is_archived: bool
    created_at: datetime
    updated_at: datetime


# ---------- Syllabus Version ----------
class SyllabusVersionCreate(BaseModel):
    academic_regulation_id: uuid.UUID | None = None
    visibility: Literal["public_official", "community_pending", "private_user"] = "public_official"
    version_label: str = Field(min_length=1, max_length=80)
    effective_year: int | None = Field(default=None, ge=1950, le=2100)


class SyllabusVersionUpdate(BaseModel):
    version_label: str | None = Field(default=None, min_length=1, max_length=80)
    effective_year: int | None = Field(default=None, ge=1950, le=2100)


class SyllabusVersionRevisionCreate(BaseModel):
    version_label: str = Field(min_length=1, max_length=80)
    effective_year: int | None = Field(default=None, ge=1950, le=2100)
    clone_structure: bool = True


class SyllabusVersionApproveRequest(BaseModel):
    supersede_previous: bool = True


class SyllabusVersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    academic_regulation_id: uuid.UUID | None
    owner_user_id: uuid.UUID | None
    visibility: str
    version_label: str
    effective_year: int | None
    previous_version_id: uuid.UUID | None
    source_upload_id: uuid.UUID | None
    approval_status: str
    approved_by: uuid.UUID | None
    approved_at: datetime | None
    is_archived: bool
    created_at: datetime
    updated_at: datetime


# ---------- Semester / Subject / Unit / Topic / Subtopic ----------
class SemesterCreate(BaseModel):
    syllabus_version_id: uuid.UUID
    semester_number: int = Field(ge=1, le=20)
    label: str = Field(min_length=1, max_length=80)
    display_order: int = 0


class SemesterUpdate(BaseModel):
    label: str | None = Field(default=None, min_length=1, max_length=80)
    display_order: int | None = None


class SemesterOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    syllabus_version_id: uuid.UUID
    semester_number: int
    label: str
    display_order: int
    is_archived: bool


class SubjectCreate(BaseModel):
    semester_id: uuid.UUID
    code: str = Field(min_length=1, max_length=40)
    title: str = Field(min_length=2, max_length=240)
    credits: Decimal = Field(default=Decimal("0"), ge=Decimal("0"))
    subject_type: Literal["core", "elective", "lab", "project", "audit"] = "core"
    description: str | None = None
    official_outcomes_json: list[Any] | dict[str, Any] | None = None


class SubjectUpdate(BaseModel):
    code: str | None = Field(default=None, min_length=1, max_length=40)
    title: str | None = Field(default=None, min_length=2, max_length=240)
    credits: Decimal | None = Field(default=None, ge=Decimal("0"))
    subject_type: Literal["core", "elective", "lab", "project", "audit"] | None = None
    description: str | None = None
    official_outcomes_json: list[Any] | dict[str, Any] | None = None


class SubjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    semester_id: uuid.UUID
    code: str
    title: str
    credits: Decimal
    subject_type: str
    description: str | None
    official_outcomes_json: list[Any] | dict[str, Any] | None
    is_archived: bool


class UnitCreate(BaseModel):
    subject_id: uuid.UUID
    unit_number: int = Field(ge=1, le=50)
    title: str = Field(min_length=2, max_length=240)
    summary: str | None = None
    recommended_hours: Decimal | None = Field(default=None, ge=Decimal("0"))
    display_order: int = 0


class UnitUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=240)
    summary: str | None = None
    recommended_hours: Decimal | None = Field(default=None, ge=Decimal("0"))
    display_order: int | None = None


class UnitOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    subject_id: uuid.UUID
    unit_number: int
    title: str
    summary: str | None
    recommended_hours: Decimal | None
    display_order: int
    is_archived: bool


class TopicCreate(BaseModel):
    unit_id: uuid.UUID
    title: str = Field(min_length=2, max_length=300)
    description: str | None = None
    difficulty_level: Literal["beginner", "intermediate", "advanced", "unspecified"] = "unspecified"
    estimated_minutes: int | None = Field(default=None, gt=0)
    display_order: int = 0
    keywords_json: list[str] | None = None
    is_verified_structure: bool = False


class TopicUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=300)
    description: str | None = None
    difficulty_level: Literal["beginner", "intermediate", "advanced", "unspecified"] | None = None
    estimated_minutes: int | None = Field(default=None, gt=0)
    display_order: int | None = None
    keywords_json: list[str] | None = None
    is_verified_structure: bool | None = None


class SubtopicOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    topic_id: uuid.UUID
    title: str
    canonical_title: str
    description: str | None
    display_order: int
    is_archived: bool


class SubtopicCreate(BaseModel):
    topic_id: uuid.UUID
    title: str = Field(min_length=2, max_length=300)
    description: str | None = None
    display_order: int = 0


class SubtopicUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=300)
    description: str | None = None
    display_order: int | None = None


class TopicOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    unit_id: uuid.UUID
    title: str
    canonical_title: str
    description: str | None
    difficulty_level: str
    estimated_minutes: int | None
    display_order: int
    keywords_json: list[str] | None
    is_verified_structure: bool
    is_archived: bool
    subtopics: list[SubtopicOut] = []


class UnitDetailOut(UnitOut):
    topics: list[TopicOut] = []


class SyllabusTextbookSummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    raw_citation_text: str
    extracted_title: str | None
    extracted_author: str | None
    extracted_publisher: str | None
    extracted_edition: str | None
    book_role: str
    relevant_chapters_text: str | None
    is_chapter_mapping_verified: bool


class SubjectDetailOut(SubjectOut):
    semester_label: str
    syllabus_version_id: uuid.UUID
    syllabus_version_label: str
    university_name: str | None = None
    programme_name: str | None = None
    units: list[UnitDetailOut] = []
    textbooks: list[SyllabusTextbookSummaryOut] = []


class TopicDetailOut(TopicOut):
    unit_number: int
    unit_title: str
    subject_id: uuid.UUID
    subject_code: str
    subject_title: str
    syllabus_version_id: uuid.UUID
    student_progress: dict[str, Any] | None = None
    coverage_summary: dict[str, int] = {}


class SyllabusVersionTreeOut(SyllabusVersionOut):
    semesters: list[dict[str, Any]] = []


# ---------- Admin Dashboard & Audit Logs ----------
class AdminActivityLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    actor_user_id: uuid.UUID | None
    action: str
    entity_type: str
    entity_id: uuid.UUID | None
    before_snapshot_json: dict[str, Any] | None
    after_snapshot_json: dict[str, Any] | None
    created_at: datetime


class AdminStatsOut(BaseModel):
    universities: int
    programmes: int
    departments: int
    academic_regulations: int
    syllabus_versions: int
    pending_syllabus_approvals: int
    subjects: int
    topics: int
    users: int
    resources: int
    open_reports: int
    pending_submissions: int


# ---------- Phase B: User-Scoped Multi-Subject Selection ----------
class SelectedSubjectItemOut(BaseModel):
    subject_id: uuid.UUID
    semester_id: uuid.UUID
    semester_number: int
    semester_label: str
    code: str
    title: str
    credits: float
    subject_type: str
    priority_order: int
    unit_count: int
    topic_count: int


class SelectedSubjectsResponse(BaseModel):
    syllabus_version_id: uuid.UUID
    preferred_language: Literal["en", "hi", "both"]
    total_available_subjects: int
    selected_count: int
    selected_subject_ids: list[uuid.UUID] = Field(default_factory=list)
    selected_subjects: list[SelectedSubjectItemOut] = Field(default_factory=list)


class SelectedSubjectsUpdateRequest(BaseModel):
    subject_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)
    preferred_language: Literal["en", "hi", "both"] | None = None
