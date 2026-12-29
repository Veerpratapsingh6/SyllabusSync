"""Task-space-isolated embedding profiles and pgvector content_embeddings.

Revision ID: 0006_embeddings
Revises: 0005_resources_and_playlists
Create Date: 2026-12-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

revision: str = "0006_embeddings"
down_revision: str | None = "0005_resources_and_playlists"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_PROFILE_RETRIEVAL_ID = "11111111-1111-4111-8111-111111111101"
_PROFILE_SEMANTIC_ID = "11111111-1111-4111-8111-111111111102"


def upgrade() -> None:
    op.create_table(
        "embedding_profiles",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("provider", sa.String(length=40), nullable=False),
        sa.Column("model_name", sa.String(length=120), nullable=False),
        sa.Column("dimensions", sa.Integer(), nullable=False),
        sa.Column("task_type", sa.String(length=40), nullable=False),
        sa.Column("is_l2_normalized", sa.Boolean(), nullable=False),
        sa.Column(
            "distance_metric",
            sa.String(length=20),
            server_default=sa.text("'cosine'"),
            nullable=False,
        ),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "task_type IN ('RETRIEVAL_DOCUMENT', 'SEMANTIC_SIMILARITY')",
            name="ck_embedding_profiles_task_type",
        ),
        sa.CheckConstraint(
            "distance_metric IN ('cosine')", name="ck_embedding_profiles_distance_metric"
        ),
        sa.CheckConstraint(
            "dimensions > 0 AND dimensions <= 2000", name="ck_embedding_profiles_dimensions"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "provider",
            "model_name",
            "dimensions",
            "task_type",
            name="uq_embedding_profiles_identity",
        ),
    )
    op.create_index(
        "uq_embedding_active_per_task",
        "embedding_profiles",
        ["task_type"],
        unique=True,
        postgresql_where=sa.text("is_active = true"),
    )

    # Seed the two locked task-space-isolated active profiles (RETRIEVAL_QUERY is transient only)
    embedding_profiles_tbl = sa.table(
        "embedding_profiles",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("provider", sa.String),
        sa.column("model_name", sa.String),
        sa.column("dimensions", sa.Integer),
        sa.column("task_type", sa.String),
        sa.column("is_l2_normalized", sa.Boolean),
        sa.column("distance_metric", sa.String),
        sa.column("is_active", sa.Boolean),
        sa.column("notes", sa.Text),
    )
    op.bulk_insert(
        embedding_profiles_tbl,
        [
            {
                "id": _PROFILE_RETRIEVAL_ID,
                "provider": "gemini",
                "model_name": "gemini-embedding-001",
                "dimensions": 768,
                "task_type": "RETRIEVAL_DOCUMENT",
                "is_l2_normalized": True,
                "distance_metric": "cosine",
                "is_active": True,
                "notes": (
                    "Active document/chunk index profile; manual L2 normalization "
                    "required for <3072 dims."
                ),
            },
            {
                "id": _PROFILE_SEMANTIC_ID,
                "provider": "gemini",
                "model_name": "gemini-embedding-001",
                "dimensions": 768,
                "task_type": "SEMANTIC_SIMILARITY",
                "is_l2_normalized": True,
                "distance_metric": "cosine",
                "is_active": True,
                "notes": (
                    "Active topic dedup & similarity profile; manual L2 normalization "
                    "required for <3072 dims."
                ),
            },
        ],
    )

    op.create_table(
        "content_embeddings",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("embedding_profile_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("entity_type", sa.String(length=30), nullable=False),
        sa.Column("entity_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("chunk_index", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("chunk_text_preview", sa.Text(), nullable=True),
        sa.Column("start_sec", sa.Integer(), nullable=True),
        sa.Column("end_sec", sa.Integer(), nullable=True),
        sa.Column("embedding", Vector(768), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "entity_type IN ('topic', 'subtopic', 'resource_metadata', 'transcript_chunk')",
            name="ck_content_embeddings_entity_type",
        ),
        sa.CheckConstraint("chunk_index >= 0", name="ck_content_embeddings_chunk_nonneg"),
        sa.CheckConstraint(
            "vector_dims(embedding) = 768", name="ck_content_embeddings_vector_dims"
        ),
        sa.CheckConstraint(
            "end_sec IS NULL OR start_sec IS NULL OR end_sec >= start_sec",
            name="ck_content_embeddings_time_order",
        ),
        sa.ForeignKeyConstraint(
            ["embedding_profile_id"], ["embedding_profiles.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "embedding_profile_id",
            "entity_type",
            "entity_id",
            "chunk_index",
            name="uq_content_embeddings_profile_entity_chunk",
        ),
    )
    op.create_index(
        "ix_content_embeddings_entity", "content_embeddings", ["entity_type", "entity_id"]
    )
    op.execute(
        f"""
        CREATE INDEX idx_emb_hnsw_retrieval_doc
            ON content_embeddings USING hnsw (embedding vector_cosine_ops)
            WHERE embedding_profile_id = '{_PROFILE_RETRIEVAL_ID}'::uuid;
        """
    )
    op.execute(
        f"""
        CREATE INDEX idx_emb_hnsw_semantic_sim
            ON content_embeddings USING hnsw (embedding vector_cosine_ops)
            WHERE embedding_profile_id = '{_PROFILE_SEMANTIC_ID}'::uuid;
        """
    )


def downgrade() -> None:
    op.drop_table("content_embeddings")
    op.drop_table("embedding_profiles")
