"""Task-space-isolated embedding profiles and pgvector embeddings (2 tables)."""

import uuid

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import TimestampMixin, UUIDPrimaryKeyMixin
from app.models.constants import (
    DEFAULT_EMBEDDING_DIMENSIONS,
    EMBEDDING_PROFILE_RETRIEVAL_DOC_ID,
    EMBEDDING_PROFILE_SEMANTIC_SIM_ID,
)


class EmbeddingProfile(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "embedding_profiles"
    __table_args__ = (
        UniqueConstraint(
            "provider",
            "model_name",
            "dimensions",
            "task_type",
            name="uq_embedding_profiles_identity",
        ),
        CheckConstraint(
            "task_type IN ('RETRIEVAL_DOCUMENT', 'SEMANTIC_SIMILARITY')",
            name="ck_embedding_profiles_task_type",
        ),
        CheckConstraint(
            "distance_metric IN ('cosine')",
            name="ck_embedding_profiles_distance_metric",
        ),
        CheckConstraint(
            "dimensions > 0 AND dimensions <= 2000",
            name="ck_embedding_profiles_dimensions",
        ),
        Index(
            "uq_embedding_active_per_task",
            "task_type",
            unique=True,
            postgresql_where=text("is_active = true"),
        ),
    )

    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    model_name: Mapped[str] = mapped_column(String(120), nullable=False)
    dimensions: Mapped[int] = mapped_column(Integer, nullable=False)
    task_type: Mapped[str] = mapped_column(String(40), nullable=False)
    is_l2_normalized: Mapped[bool] = mapped_column(Boolean, nullable=False)
    distance_metric: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'cosine'")
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class ContentEmbedding(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "content_embeddings"
    __table_args__ = (
        UniqueConstraint(
            "embedding_profile_id",
            "entity_type",
            "entity_id",
            "chunk_index",
            name="uq_content_embeddings_profile_entity_chunk",
        ),
        CheckConstraint(
            "entity_type IN ('topic', 'subtopic', 'resource_metadata', 'transcript_chunk')",
            name="ck_content_embeddings_entity_type",
        ),
        CheckConstraint("chunk_index >= 0", name="ck_content_embeddings_chunk_nonneg"),
        CheckConstraint(
            f"vector_dims(embedding) = {DEFAULT_EMBEDDING_DIMENSIONS}",
            name="ck_content_embeddings_vector_dims",
        ),
        CheckConstraint(
            "end_sec IS NULL OR start_sec IS NULL OR end_sec >= start_sec",
            name="ck_content_embeddings_time_order",
        ),
        Index("ix_content_embeddings_entity", "entity_type", "entity_id"),
        Index(
            "idx_emb_hnsw_retrieval_doc",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
            postgresql_where=text(
                f"embedding_profile_id = '{EMBEDDING_PROFILE_RETRIEVAL_DOC_ID}'::uuid"
            ),
        ),
        Index(
            "idx_emb_hnsw_semantic_sim",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
            postgresql_where=text(
                f"embedding_profile_id = '{EMBEDDING_PROFILE_SEMANTIC_SIM_ID}'::uuid"
            ),
        ),
    )

    embedding_profile_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("embedding_profiles.id", ondelete="RESTRICT"),
        nullable=False,
    )
    entity_type: Mapped[str] = mapped_column(String(30), nullable=False)
    entity_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    chunk_text_preview: Mapped[str | None] = mapped_column(Text, nullable=True)
    start_sec: Mapped[int | None] = mapped_column(Integer, nullable=True)
    end_sec: Mapped[int | None] = mapped_column(Integer, nullable=True)
    embedding: Mapped[list[float]] = mapped_column(
        Vector(DEFAULT_EMBEDDING_DIMENSIONS), nullable=False
    )
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
