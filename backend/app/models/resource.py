"""Shared learning resource, playlist, transcript, and topic-mapping models (5 tables)."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    desc,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import TimestampMixin, UUIDPrimaryKeyMixin
from app.models.constants import NIL_UUID


class Resource(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "resources"
    __table_args__ = (
        CheckConstraint(
            "resource_type IN ('youtube_video', 'youtube_playlist', 'nptel_course', "
            "'swayam_course', 'textbook', 'book_chapter', 'notes', 'documentation', 'practice')",
            name="ck_resources_type",
        ),
        CheckConstraint(
            "external_provider IN ('youtube', 'nptel', 'swayam', 'google_books', "
            "'open_library', 'publisher', 'official_docs', 'other')",
            name="ck_resources_provider",
        ),
        CheckConstraint(
            "language IN ('en', 'hi', 'hinglish', 'other')",
            name="ck_resources_language",
        ),
        CheckConstraint(
            "difficulty_level IN ('beginner', 'intermediate', 'advanced', 'unspecified')",
            name="ck_resources_difficulty",
        ),
        CheckConstraint(
            "cost_type IN ('free', 'paid', 'freemium', 'preview_only', 'library_only')",
            name="ck_resources_cost_type",
        ),
        CheckConstraint(
            "legal_link_type IN ('official_free', 'publisher_purchase', 'library_catalog', "
            "'google_preview', 'open_license', 'unverified')",
            name="ck_resources_legal_link_type",
        ),
        CheckConstraint(
            "metadata_source IN ('youtube_api', 'google_books_api', 'open_library_api', "
            "'admin_seed', 'contributor_submission')",
            name="ck_resources_metadata_source",
        ),
        CheckConstraint(
            "verification_status IN ('unverified', 'community_pending', 'verified', "
            "'rejected', 'broken')",
            name="ck_resources_verification_status",
        ),
        CheckConstraint(
            "availability_status IN ('unchecked', 'available', 'unavailable', 'unverified')",
            name="ck_resources_availability_status",
        ),
        CheckConstraint("url ~* '^https?://'", name="ck_resources_url_scheme"),
        CheckConstraint(
            "duration_seconds IS NULL OR duration_seconds >= 0",
            name="ck_resources_duration_nonneg",
        ),
        CheckConstraint(
            "publication_year IS NULL OR publication_year BETWEEN 1800 AND 2100",
            name="ck_resources_pub_year",
        ),
        Index(
            "uq_resources_provider_ext",
            "external_provider",
            "external_id",
            unique=True,
            postgresql_where=text("external_id IS NOT NULL"),
        ),
        Index(
            "ix_resources_filter_combo",
            "resource_type",
            "language",
            "cost_type",
            "verification_status",
        ),
        Index("ix_resources_difficulty_level", "difficulty_level"),
        Index(
            "ix_resources_title_trgm",
            "title",
            postgresql_using="gin",
            postgresql_ops={"title": "gin_trgm_ops"},
        ),
        Index(
            "ix_resources_fts_simple",
            text("to_tsvector('simple', title || ' ' || COALESCE(description, ''))"),
            postgresql_using="gin",
        ),
    )

    resource_type: Mapped[str] = mapped_column(String(30), nullable=False)
    title: Mapped[str] = mapped_column(String(360), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    author_or_instructor: Mapped[str | None] = mapped_column(String(240), nullable=True)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    canonical_url: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    external_provider: Mapped[str] = mapped_column(
        String(30), nullable=False, server_default=text("'other'")
    )
    external_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    language: Mapped[str] = mapped_column(String(16), nullable=False, server_default=text("'en'"))
    difficulty_level: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'unspecified'")
    )
    cost_type: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'free'")
    )
    duration_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    publication_year: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    publisher: Mapped[str | None] = mapped_column(String(200), nullable=True)
    edition: Mapped[str | None] = mapped_column(String(80), nullable=True)
    isbn_10: Mapped[str | None] = mapped_column(String(16), nullable=True)
    isbn_13: Mapped[str | None] = mapped_column(String(20), nullable=True)
    legal_link_type: Mapped[str] = mapped_column(
        String(30), nullable=False, server_default=text("'unverified'")
    )
    thumbnail_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    metadata_source: Mapped[str] = mapped_column(String(30), nullable=False)
    verification_status: Mapped[str] = mapped_column(
        String(24), nullable=False, server_default=text("'unverified'")
    )
    verified_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_http_status: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    availability_status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'unchecked'")
    )
    availability_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class Playlist(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "playlists"
    __table_args__ = (
        CheckConstraint(
            "sync_status IN ('pending', 'synced', 'partial', 'failed')",
            name="ck_playlists_sync_status",
        ),
        CheckConstraint("video_count >= 0", name="ck_playlists_video_count_nonneg"),
        CheckConstraint(
            "total_duration_seconds IS NULL OR total_duration_seconds >= 0",
            name="ck_playlists_duration_nonneg",
        ),
    )

    resource_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("resources.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    channel_title: Mapped[str | None] = mapped_column(String(240), nullable=True)
    channel_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    video_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    total_duration_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sync_status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'pending'")
    )


class PlaylistVideo(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "playlist_videos"
    __table_args__ = (
        UniqueConstraint("playlist_id", "position", name="uq_playlist_videos_pos"),
        UniqueConstraint("playlist_id", "video_resource_id", name="uq_playlist_videos_video"),
        CheckConstraint("position >= 1", name="ck_playlist_videos_pos_min1"),
    )

    playlist_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("playlists.id", ondelete="CASCADE"), nullable=False
    )
    video_resource_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("resources.id", ondelete="RESTRICT"), nullable=False
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    added_to_playlist_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class ResourceTranscript(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "resource_transcripts"
    __table_args__ = (
        CheckConstraint(
            "source_type IN ('creator_oauth_caption', 'open_licensed_transcript', "
            "'contributor_submitted', 'user_provided', 'description_chapters_only', "
            "'none_available')",
            name="ck_resource_transcripts_source_type",
        ),
        CheckConstraint(
            "verification_status IN ('unverified', 'verified', 'rejected')",
            name="ck_resource_transcripts_verification",
        ),
        Index(
            "uq_transcript_dedup",
            "resource_id",
            "source_type",
            "language",
            "sha256_hash",
            unique=True,
            postgresql_where=text("sha256_hash IS NOT NULL"),
        ),
        Index("ix_resource_transcripts_lookup", "resource_id", "source_type", "language"),
    )

    resource_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("resources.id", ondelete="CASCADE"), nullable=False
    )
    source_type: Mapped[str] = mapped_column(String(40), nullable=False)
    language: Mapped[str] = mapped_column(String(16), nullable=False, server_default=text("'en'"))
    full_text_storage_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    segments_json: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB, nullable=True)
    license_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    sha256_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    verification_status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'unverified'")
    )
    submitted_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ResourceTopic(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "resource_topics"
    __table_args__ = (
        ForeignKeyConstraint(
            ["topic_id", "subtopic_id"],
            ["subtopics.topic_id", "subtopics.id"],
            ondelete="RESTRICT",
            name="fk_resource_topics_topic_subtopic",
        ),
        CheckConstraint(
            "relevance_score >= 0 AND relevance_score <= 1",
            name="ck_resource_topics_relevance",
        ),
        CheckConstraint(
            "mapping_origin IN ('semantic_match', 'ai_discovery', 'contributor', "
            "'admin_verified', 'syllabus_textbook')",
            name="ck_resource_topics_origin",
        ),
        CheckConstraint(
            "human_verification_status IN ('unverified', 'verified', 'rejected')",
            name="ck_resource_topics_human_status",
        ),
        Index(
            "uq_resource_topic_sub",
            "resource_id",
            "topic_id",
            text(f"COALESCE(subtopic_id, '{NIL_UUID}'::uuid)"),
            unique=True,
        ),
        Index("ix_resource_topics_topic_score", "topic_id", desc("relevance_score")),
        Index("ix_resource_topics_res_human", "resource_id", "human_verification_status"),
    )

    resource_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("resources.id", ondelete="CASCADE"), nullable=False
    )
    topic_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("topics.id", ondelete="CASCADE"), nullable=False
    )
    subtopic_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    relevance_score: Mapped[Decimal] = mapped_column(
        Numeric(4, 3), nullable=False, server_default=text("0")
    )
    mapping_origin: Mapped[str] = mapped_column(String(30), nullable=False)
    human_verification_status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'unverified'")
    )
    verified_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
