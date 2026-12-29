"""Resources, syllabus textbooks, playlists, transcripts, and resource-topic mappings.

Revision ID: 0005_resources_and_playlists
Revises: 0004_uploads_and_runs
Create Date: 2026-12-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005_resources_and_playlists"
down_revision: str | None = "0004_uploads_and_runs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_NIL_UUID = "00000000-0000-0000-0000-000000000000"


def upgrade() -> None:
    op.create_table(
        "resources",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("resource_type", sa.String(length=30), nullable=False),
        sa.Column("title", sa.String(length=360), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("author_or_instructor", sa.String(length=240), nullable=True),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("canonical_url", sa.Text(), nullable=False),
        sa.Column(
            "external_provider",
            sa.String(length=30),
            server_default=sa.text("'other'"),
            nullable=False,
        ),
        sa.Column("external_id", sa.String(length=160), nullable=True),
        sa.Column("language", sa.String(length=16), server_default=sa.text("'en'"), nullable=False),
        sa.Column(
            "difficulty_level",
            sa.String(length=20),
            server_default=sa.text("'unspecified'"),
            nullable=False,
        ),
        sa.Column(
            "cost_type", sa.String(length=20), server_default=sa.text("'free'"), nullable=False
        ),
        sa.Column("duration_seconds", sa.Integer(), nullable=True),
        sa.Column("publication_year", sa.SmallInteger(), nullable=True),
        sa.Column("publisher", sa.String(length=200), nullable=True),
        sa.Column("edition", sa.String(length=80), nullable=True),
        sa.Column("isbn_10", sa.String(length=16), nullable=True),
        sa.Column("isbn_13", sa.String(length=20), nullable=True),
        sa.Column(
            "legal_link_type",
            sa.String(length=30),
            server_default=sa.text("'unverified'"),
            nullable=False,
        ),
        sa.Column("thumbnail_url", sa.Text(), nullable=True),
        sa.Column("metadata_json", postgresql.JSONB(), nullable=True),
        sa.Column("metadata_source", sa.String(length=30), nullable=False),
        sa.Column(
            "verification_status",
            sa.String(length=24),
            server_default=sa.text("'unverified'"),
            nullable=False,
        ),
        sa.Column("verified_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("last_checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_http_status", sa.SmallInteger(), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "resource_type IN ('youtube_video', 'youtube_playlist', 'nptel_course', "
            "'swayam_course', 'textbook', 'book_chapter', 'notes', 'documentation', 'practice')",
            name="ck_resources_type",
        ),
        sa.CheckConstraint(
            "external_provider IN ('youtube', 'nptel', 'swayam', 'google_books', "
            "'open_library', 'publisher', 'official_docs', 'other')",
            name="ck_resources_provider",
        ),
        sa.CheckConstraint(
            "language IN ('en', 'hi', 'hinglish', 'other')", name="ck_resources_language"
        ),
        sa.CheckConstraint(
            "difficulty_level IN ('beginner', 'intermediate', 'advanced', 'unspecified')",
            name="ck_resources_difficulty",
        ),
        sa.CheckConstraint(
            "cost_type IN ('free', 'paid', 'freemium', 'preview_only', 'library_only')",
            name="ck_resources_cost_type",
        ),
        sa.CheckConstraint(
            "legal_link_type IN ('official_free', 'publisher_purchase', 'library_catalog', "
            "'google_preview', 'open_license', 'unverified')",
            name="ck_resources_legal_link_type",
        ),
        sa.CheckConstraint(
            "metadata_source IN ('youtube_api', 'google_books_api', 'open_library_api', "
            "'admin_seed', 'contributor_submission')",
            name="ck_resources_metadata_source",
        ),
        sa.CheckConstraint(
            "verification_status IN ('unverified', 'community_pending', 'verified', "
            "'rejected', 'broken')",
            name="ck_resources_verification_status",
        ),
        sa.CheckConstraint("url ~* '^https?://'", name="ck_resources_url_scheme"),
        sa.CheckConstraint(
            "duration_seconds IS NULL OR duration_seconds >= 0", name="ck_resources_duration_nonneg"
        ),
        sa.CheckConstraint(
            "publication_year IS NULL OR publication_year BETWEEN 1800 AND 2100",
            name="ck_resources_pub_year",
        ),
        sa.ForeignKeyConstraint(["verified_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("canonical_url"),
    )
    op.create_index(
        "uq_resources_provider_ext",
        "resources",
        ["external_provider", "external_id"],
        unique=True,
        postgresql_where=sa.text("external_id IS NOT NULL"),
    )
    op.create_index(
        "ix_resources_filter_combo",
        "resources",
        ["resource_type", "language", "cost_type", "verification_status"],
    )
    op.create_index("ix_resources_difficulty_level", "resources", ["difficulty_level"])

    op.create_table(
        "syllabus_textbooks",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("subject_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("resource_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("raw_citation_text", sa.Text(), nullable=False),
        sa.Column("extracted_title", sa.String(length=300), nullable=True),
        sa.Column("extracted_author", sa.String(length=240), nullable=True),
        sa.Column("extracted_publisher", sa.String(length=200), nullable=True),
        sa.Column("extracted_edition", sa.String(length=80), nullable=True),
        sa.Column(
            "book_role", sa.String(length=20), server_default=sa.text("'textbook'"), nullable=False
        ),
        sa.Column("relevant_chapters_text", sa.Text(), nullable=True),
        sa.Column(
            "is_chapter_mapping_verified",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("extraction_confidence", sa.Numeric(4, 3), nullable=True),
        sa.Column("source_page_number", sa.SmallInteger(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "book_role IN ('textbook', 'reference')", name="ck_syllabus_textbooks_role"
        ),
        sa.CheckConstraint(
            "extraction_confidence IS NULL OR "
            "(extraction_confidence >= 0 AND extraction_confidence <= 1)",
            name="ck_syllabus_textbooks_confidence",
        ),
        sa.CheckConstraint(
            "source_page_number IS NULL OR source_page_number >= 1",
            name="ck_syllabus_textbooks_page",
        ),
        sa.ForeignKeyConstraint(["subject_id"], ["subjects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["resource_id"], ["resources.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_syllabus_textbooks_subject_id", "syllabus_textbooks", ["subject_id"])

    op.create_table(
        "playlists",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("resource_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("channel_title", sa.String(length=240), nullable=True),
        sa.Column("channel_id", sa.String(length=120), nullable=True),
        sa.Column("video_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("total_duration_seconds", sa.Integer(), nullable=True),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "sync_status", sa.String(length=20), server_default=sa.text("'pending'"), nullable=False
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "sync_status IN ('pending', 'synced', 'partial', 'failed')",
            name="ck_playlists_sync_status",
        ),
        sa.CheckConstraint("video_count >= 0", name="ck_playlists_video_count_nonneg"),
        sa.CheckConstraint(
            "total_duration_seconds IS NULL OR total_duration_seconds >= 0",
            name="ck_playlists_duration_nonneg",
        ),
        sa.ForeignKeyConstraint(["resource_id"], ["resources.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("resource_id"),
    )

    op.create_table(
        "playlist_videos",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("playlist_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("video_resource_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("added_to_playlist_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("position >= 1", name="ck_playlist_videos_pos_min1"),
        sa.ForeignKeyConstraint(["playlist_id"], ["playlists.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["video_resource_id"], ["resources.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("playlist_id", "position", name="uq_playlist_videos_pos"),
        sa.UniqueConstraint("playlist_id", "video_resource_id", name="uq_playlist_videos_video"),
    )

    op.create_table(
        "resource_transcripts",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("resource_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_type", sa.String(length=40), nullable=False),
        sa.Column("language", sa.String(length=16), server_default=sa.text("'en'"), nullable=False),
        sa.Column("full_text_storage_key", sa.String(length=512), nullable=True),
        sa.Column("segments_json", postgresql.JSONB(), nullable=True),
        sa.Column("license_note", sa.Text(), nullable=True),
        sa.Column("sha256_hash", sa.String(length=64), nullable=True),
        sa.Column(
            "verification_status",
            sa.String(length=20),
            server_default=sa.text("'unverified'"),
            nullable=False,
        ),
        sa.Column("submitted_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "source_type IN ('creator_oauth_caption', 'open_licensed_transcript', "
            "'contributor_submitted', 'user_provided', 'description_chapters_only', "
            "'none_available')",
            name="ck_resource_transcripts_source_type",
        ),
        sa.CheckConstraint(
            "verification_status IN ('unverified', 'verified', 'rejected')",
            name="ck_resource_transcripts_verification",
        ),
        sa.ForeignKeyConstraint(["resource_id"], ["resources.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["submitted_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "uq_transcript_dedup",
        "resource_transcripts",
        ["resource_id", "source_type", "language", "sha256_hash"],
        unique=True,
        postgresql_where=sa.text("sha256_hash IS NOT NULL"),
    )
    op.create_index(
        "ix_resource_transcripts_lookup",
        "resource_transcripts",
        ["resource_id", "source_type", "language"],
    )

    op.create_table(
        "resource_topics",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("resource_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("topic_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("subtopic_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("relevance_score", sa.Numeric(4, 3), server_default=sa.text("0"), nullable=False),
        sa.Column("mapping_origin", sa.String(length=30), nullable=False),
        sa.Column(
            "human_verification_status",
            sa.String(length=20),
            server_default=sa.text("'unverified'"),
            nullable=False,
        ),
        sa.Column("verified_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "relevance_score >= 0 AND relevance_score <= 1", name="ck_resource_topics_relevance"
        ),
        sa.CheckConstraint(
            "mapping_origin IN ('semantic_match', 'ai_discovery', 'contributor', "
            "'admin_verified', 'syllabus_textbook')",
            name="ck_resource_topics_origin",
        ),
        sa.CheckConstraint(
            "human_verification_status IN ('unverified', 'verified', 'rejected')",
            name="ck_resource_topics_human_status",
        ),
        sa.ForeignKeyConstraint(["resource_id"], ["resources.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["topic_id"], ["topics.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["topic_id", "subtopic_id"],
            ["subtopics.topic_id", "subtopics.id"],
            ondelete="RESTRICT",
            name="fk_resource_topics_topic_subtopic",
        ),
        sa.ForeignKeyConstraint(["verified_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "uq_resource_topic_sub",
        "resource_topics",
        ["resource_id", "topic_id", sa.text(f"COALESCE(subtopic_id, '{_NIL_UUID}'::uuid)")],
        unique=True,
    )
    op.create_index(
        "ix_resource_topics_topic_score",
        "resource_topics",
        ["topic_id", sa.text("relevance_score DESC")],
    )
    op.create_index(
        "ix_resource_topics_res_human",
        "resource_topics",
        ["resource_id", "human_verification_status"],
    )


def downgrade() -> None:
    op.drop_table("resource_topics")
    op.drop_table("resource_transcripts")
    op.drop_table("playlist_videos")
    op.drop_table("playlists")
    op.drop_table("syllabus_textbooks")
    op.drop_table("resources")
