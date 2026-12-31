"""Pydantic schemas for resource discovery, bookmarks, books, and NPTEL imports."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ResourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    resource_type: str
    title: str
    description: str | None
    author_or_instructor: str | None
    url: str
    canonical_url: str
    external_provider: str
    external_id: str | None
    language: str
    difficulty_level: str
    cost_type: str
    duration_seconds: int | None
    publication_year: int | None
    publisher: str | None
    edition: str | None
    isbn_10: str | None
    isbn_13: str | None
    legal_link_type: str
    thumbnail_url: str | None
    metadata_json: dict[str, Any] | None
    metadata_source: str
    verification_status: str
    is_active: bool
    created_at: datetime
    updated_at: datetime


class ResourceTopicOut(BaseModel):
    id: uuid.UUID
    topic_id: uuid.UUID
    topic_title: str
    relevance_score: Decimal
    mapping_origin: str
    human_verification_status: str


class ResourceDetailOut(ResourceOut):
    topics: list[ResourceTopicOut] = Field(default_factory=list)
    is_bookmarked: bool = False


class DiscoverResourcesRequest(BaseModel):
    query: str | None = Field(default=None, max_length=200)
    topic_id: uuid.UUID | None = None
    subject_id: uuid.UUID | None = None
    language: Literal["en", "hi", "both"] = "en"
    include_playlists: bool = True
    max_results: int = Field(default=8, ge=1, le=25)


class DiscoverResourcesResponse(BaseModel):
    discovered_count: int
    linked_count: int
    official_search_links: dict[str, str]
    resources: list[ResourceOut]
    notices: list[str] = Field(default_factory=list)


class BookmarkCreateRequest(BaseModel):
    resource_id: uuid.UUID
    topic_id: uuid.UUID | None = None
    note: str | None = Field(default=None, max_length=1000)


class BookmarkOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    resource_id: uuid.UUID
    topic_id: uuid.UUID | None
    note: str | None
    created_at: datetime
    resource: ResourceOut | None = None


class BookSearchItemOut(BaseModel):
    external_provider: str
    external_id: str | None
    title: str
    author_or_instructor: str | None
    publisher: str | None
    publication_year: int | None
    description: str | None
    isbn_10: str | None
    isbn_13: str | None
    url: str
    preview_url: str | None
    info_url: str | None
    thumbnail_url: str | None
    language: str
    cost_type: str
    legal_link_type: str
    edition: str | None
    is_chapter_mapping_verified: bool
    metadata_source: str


class SubjectTextbookOut(BaseModel):
    id: uuid.UUID
    raw_citation_text: str
    extracted_title: str | None
    extracted_author: str | None
    extracted_publisher: str | None
    extracted_edition: str | None
    book_role: str
    relevant_chapters_text: str | None
    is_chapter_mapping_verified: bool
    extraction_confidence: Decimal | None
    source_page_number: int | None
    linked_resource: ResourceOut | None = None


class RecommendedBookOut(BaseModel):
    resource_id: uuid.UUID | None = None
    external_provider: str
    external_id: str | None = None
    title: str
    author_or_instructor: str | None = None
    publisher: str | None = None
    publication_year: int | None = None
    edition: str | None = None
    isbn_10: str | None = None
    isbn_13: str | None = None
    description: str | None = None
    url: str
    preview_url: str | None = None
    info_url: str | None = None
    thumbnail_url: str | None = None
    language: str = "en"
    cost_type: str = "library_only"
    legal_link_type: str = "unverified"
    metadata_source: str
    metadata_completeness: Literal["complete", "partial", "minimal"] = "partial"
    relevance_scope: Literal["syllabus_prescribed", "subject_relevant"] = "subject_relevant"
    relevance_note: str
    is_chapter_mapping_verified: bool = False


class SubjectBooksResponse(BaseModel):
    subject_id: uuid.UUID
    subject_code: str
    subject_title: str
    syllabus_textbooks: list[SubjectTextbookOut]
    supplementary_books: list[ResourceOut]
    recommended_books: list[RecommendedBookOut] = Field(default_factory=list)
    notices: list[str] = Field(default_factory=list)


class NptelImportReportOut(BaseModel):
    inserted: int
    updated: int
    skipped: int
    errors: list[dict[str, Any]]
