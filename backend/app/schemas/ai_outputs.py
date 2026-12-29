"""Strict Pydantic v2 schemas for structured Gemini AI extraction outputs."""

from typing import Literal

from pydantic import BaseModel, Field


class ExtractedSubtopic(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    description: str | None = None
    confidence: float = Field(default=0.7, ge=0.0, le=1.0)


class ExtractedTopic(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    description: str | None = None
    difficulty_level: Literal["beginner", "intermediate", "advanced", "unspecified"] = "unspecified"
    estimated_minutes: int | None = Field(default=None, gt=0)
    keywords: list[str] = Field(default_factory=list)
    subtopics: list[ExtractedSubtopic] = Field(default_factory=list)
    confidence: float = Field(default=0.7, ge=0.0, le=1.0)
    source_page_number: int | None = Field(default=None, ge=1)


class ExtractedUnit(BaseModel):
    unit_number: int = Field(ge=1, le=50)
    title: str = Field(min_length=1, max_length=240)
    summary: str | None = None
    recommended_hours: float | None = Field(default=None, ge=0.0)
    topics: list[ExtractedTopic] = Field(default_factory=list)
    confidence: float = Field(default=0.7, ge=0.0, le=1.0)


class ExtractedTextbook(BaseModel):
    raw_citation_text: str = Field(min_length=2)
    extracted_title: str | None = Field(default=None, max_length=300)
    extracted_author: str | None = Field(default=None, max_length=240)
    extracted_publisher: str | None = Field(default=None, max_length=200)
    extracted_edition: str | None = Field(default=None, max_length=80)
    book_role: Literal["textbook", "reference"] = "textbook"
    relevant_chapters_text: str | None = None
    confidence: float = Field(default=0.7, ge=0.0, le=1.0)
    source_page_number: int | None = Field(default=None, ge=1)


class ExtractedSubject(BaseModel):
    code: str = Field(min_length=1, max_length=40)
    title: str = Field(min_length=1, max_length=240)
    credits: float = Field(default=0.0, ge=0.0)
    subject_type: Literal["core", "elective", "lab", "project", "audit"] = "core"
    description: str | None = None
    units: list[ExtractedUnit] = Field(default_factory=list)
    textbooks: list[ExtractedTextbook] = Field(default_factory=list)
    confidence: float = Field(default=0.7, ge=0.0, le=1.0)


class ExtractedSemester(BaseModel):
    semester_number: int = Field(ge=1, le=20)
    label: str = Field(min_length=1, max_length=80)
    subjects: list[ExtractedSubject] = Field(default_factory=list)


class ExtractedSyllabusPayload(BaseModel):
    detected_language: Literal["en", "hi", "mixed", "unknown"] = "unknown"
    institution_name_hint: str | None = None
    semesters: list[ExtractedSemester] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
