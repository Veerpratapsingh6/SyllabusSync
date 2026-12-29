"""Pydantic schemas for user profile, academic profile, data export, and account deletion."""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AcademicProfileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    university_id: uuid.UUID | None = None
    programme_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None
    academic_regulation_id: uuid.UUID | None = None
    syllabus_version_id: uuid.UUID | None = None
    current_semester_id: uuid.UUID | None = None
    custom_university_name: str | None = None


class UserMeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    full_name: str
    role: Literal["student", "contributor", "admin"]
    preferred_language: Literal["en", "hi", "both"]
    is_active: bool
    is_email_verified: bool
    avatar_url: str | None = None
    last_login_at: datetime | None = None
    created_at: datetime
    academic_profile: AcademicProfileOut | None = None


class UserUpdateRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=160)
    preferred_language: Literal["en", "hi", "both"] | None = None
    avatar_url: str | None = Field(default=None, max_length=1024)

    @field_validator("full_name")
    @classmethod
    def clean_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.split())
        if len(cleaned) < 2:
            raise ValueError("Full name must be at least 2 characters.")
        return cleaned

    @field_validator("avatar_url")
    @classmethod
    def check_avatar_scheme(cls, value: str | None) -> str | None:
        if value is None or value == "":
            return None
        if not value.startswith(("https://", "http://")):
            raise ValueError("avatar_url must use http:// or https://")
        return value


class AcademicProfileUpdateRequest(BaseModel):
    university_id: uuid.UUID | None = None
    programme_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None
    academic_regulation_id: uuid.UUID | None = None
    syllabus_version_id: uuid.UUID | None = None
    current_semester_id: uuid.UUID | None = None
    custom_university_name: str | None = Field(default=None, max_length=240)


class AccountDeleteRequest(BaseModel):
    password: str = Field(min_length=1, max_length=128)


class UserExportOut(BaseModel):
    exported_at: datetime
    profile: dict[str, Any]
    academic_profile: dict[str, Any] | None
    progress: list[dict[str, Any]]
    study_plans: list[dict[str, Any]]
    bookmarks: list[dict[str, Any]]
    saved_playlist_comparisons: list[dict[str, Any]]
    reviews: list[dict[str, Any]]
    reports: list[dict[str, Any]]
    submissions: list[dict[str, Any]]
    notifications: list[dict[str, Any]]
