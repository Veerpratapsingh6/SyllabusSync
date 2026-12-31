"""Task-space-isolated Gemini embedding infrastructure (gemini-embedding-001, 768d, L2 norm).

Key architectural invariants:
- Explicitly requests output_dimensionality=768 and manually L2-normalizes every vector.
- Never mixes vectors across `RETRIEVAL_DOCUMENT` and `SEMANTIC_SIMILARITY` profiles.
- `RETRIEVAL_QUERY` is strictly transient and never persisted into `content_embeddings`.
- Uses content-hash deduplication, batching, api_cache, retries, and `gemini_embed` PT quota.
- Never fabricates random/fake embeddings when GEMINI_API_KEY is unset.
- Never logs API keys or raw HTTP error URLs.
"""

import hashlib
import logging
import math
import random
import time
import uuid
from collections.abc import Callable
from typing import Any

from google import genai
from google.genai import types
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.exceptions import AppError
from app.models.academic import Subject, Subtopic, Topic, Unit
from app.models.embedding import ContentEmbedding, EmbeddingProfile
from app.models.resource import Resource, ResourceTopic, ResourceTranscript
from app.services import quota_service, transcript_service

logger = logging.getLogger(__name__)

# Type alias for injectable embedding call in tests:
# (texts, task_type, dimensions, model) -> list[list[float]]
EmbedFn = Callable[[list[str], str, int, str], list[list[float]]]


def _hash_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def l2_normalize(vec: list[float], *, expected_dims: int) -> list[float]:
    """Validate dimensionality and manually L2-normalize to unit sphere (pgvector HNSW)."""
    if len(vec) != expected_dims:
        raise AppError(
            code="EMBEDDING_DIMENSION_MISMATCH",
            message=(
                f"Expected {expected_dims}-dimensional embedding vector, received {len(vec)}."
            ),
            status_code=502,
        )
    norm = math.sqrt(sum(float(x) * float(x) for x in vec))
    if not math.isfinite(norm) or norm < 1e-12:
        raise AppError(
            code="EMBEDDING_ZERO_NORM",
            message="Provider returned a zero-norm or invalid embedding vector.",
            status_code=502,
        )
    normalized = [float(x) / norm for x in vec]
    check_norm = math.sqrt(sum(x * x for x in normalized))
    if not (0.995 <= check_norm <= 1.005):
        raise AppError(
            code="EMBEDDING_NORM_INVALID",
            message="Normalized embedding failed unit-norm verification.",
            status_code=502,
        )
    return normalized


def cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    if len(vec_a) != len(vec_b) or not vec_a:
        raise ValueError("Vectors must be non-empty and have equal length.")
    dot = sum(a * b for a, b in zip(vec_a, vec_b, strict=True))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a < 1e-12 or norm_b < 1e-12:
        return 0.0
    return max(-1.0, min(1.0, dot / (norm_a * norm_b)))


def get_active_profile(db: Session, *, task_type: str) -> EmbeddingProfile:
    """Resolve the active embedding_profile row for a persistent task space."""
    if task_type not in {"RETRIEVAL_DOCUMENT", "SEMANTIC_SIMILARITY"}:
        raise AppError(
            code="INVALID_EMBEDDING_TASK_TYPE",
            message=f"Task type '{task_type}' is not a valid persistent embedding profile.",
            status_code=400,
        )
    profile = db.execute(
        select(EmbeddingProfile).where(
            EmbeddingProfile.task_type == task_type,
            EmbeddingProfile.is_active.is_(True),
        )
    ).scalar_one_or_none()
    if profile is None:
        raise AppError(
            code="EMBEDDING_PROFILE_MISSING",
            message=f"No active embedding profile found for task type '{task_type}'.",
            status_code=500,
        )
    settings = get_settings()
    if (
        profile.dimensions != settings.gemini_embedding_dimensions
        or profile.model_name != settings.gemini_embedding_model
    ):
        raise AppError(
            code="EMBEDDING_PROFILE_CONFIG_MISMATCH",
            message=(
                "Configured embedding model/dimensions do not match the active database profile. "
                "Create and migrate a new profile instead of mixing incompatible vectors."
            ),
            status_code=409,
        )
    return profile


def list_profiles(db: Session) -> list[EmbeddingProfile]:
    return list(
        db.execute(
            select(EmbeddingProfile).order_by(
                EmbeddingProfile.is_active.desc(), EmbeddingProfile.task_type.asc()
            )
        )
        .scalars()
        .all()
    )


def _call_gemini_embed(
    texts: list[str], task_type: str, dimensions: int, model: str
) -> list[list[float]]:
    settings = get_settings()
    if not settings.gemini_api_key:
        raise AppError(
            code="GEMINI_NOT_CONFIGURED",
            message=(
                "GEMINI_API_KEY is not configured. Add it to backend/.env for real embeddings."
            ),
            status_code=503,
        )
    client = genai.Client(
        api_key=settings.gemini_api_key,
        http_options=types.HttpOptions(timeout=settings.gemini_timeout_seconds * 1000),
    )
    response = client.models.embed_content(
        model=model,
        contents=texts,
        config=types.EmbedContentConfig(
            task_type=task_type,
            output_dimensionality=dimensions,
        ),
    )
    raw_embeddings = getattr(response, "embeddings", None) or []
    vectors: list[list[float]] = []
    for emb in raw_embeddings:
        vals = getattr(emb, "values", None)
        if vals is None:
            raise AppError(
                code="EMBEDDING_MALFORMED_RESPONSE",
                message="Gemini embedding response omitted vector values.",
                status_code=502,
            )
        vectors.append([float(v) for v in vals])
    if len(vectors) != len(texts):
        raise AppError(
            code="EMBEDDING_COUNT_MISMATCH",
            message=(f"Expected {len(texts)} embedding vectors from provider, got {len(vectors)}."),
            status_code=502,
        )
    return vectors


def embed_texts(
    db: Session,
    *,
    texts: list[str],
    task_type: str,
    model: str | None = None,
    dimensions: int | None = None,
    embed_fn: EmbedFn | None = None,
    cache_ttl_hours: int = 720,
    max_retries: int = 2,
) -> list[list[float]]:
    """Batch, cache, quota-track, retry, and L2-normalize Gemini embeddings."""
    if not texts:
        return []
    if task_type not in {"RETRIEVAL_DOCUMENT", "RETRIEVAL_QUERY", "SEMANTIC_SIMILARITY"}:
        raise AppError(
            code="INVALID_EMBEDDING_TASK_TYPE",
            message=f"Unsupported embedding task_type '{task_type}'.",
            status_code=400,
        )

    settings = get_settings()
    active_model = model or settings.gemini_embedding_model
    active_dims = dimensions or settings.gemini_embedding_dimensions
    batch_size = max(1, min(100, settings.embedding_batch_size))
    provider_fn = embed_fn or _call_gemini_embed

    results: list[list[float] | None] = [None] * len(texts)
    missing_indices: list[int] = []
    cache_keys: list[str] = []

    for idx, raw_text in enumerate(texts):
        ck = quota_service.build_cache_key(
            "gemini",
            {
                "kind": "embed",
                "model": active_model,
                "dims": active_dims,
                "task_type": task_type,
                "text_sha256": _hash_text(raw_text),
            },
        )
        cache_keys.append(ck)
        cached = quota_service.get_cached_response(db, ck)
        if isinstance(cached, dict) and isinstance(cached.get("vector"), list):
            results[idx] = l2_normalize(cached["vector"], expected_dims=active_dims)
        else:
            missing_indices.append(idx)

    for start in range(0, len(missing_indices), batch_size):
        batch_idxs = missing_indices[start : start + batch_size]
        batch_texts = [texts[i] for i in batch_idxs]

        # Enforce PT quota ledger before calling external API (1 unit per batch request)
        if embed_fn is None and not settings.gemini_api_key:
            raise AppError(
                code="GEMINI_NOT_CONFIGURED",
                message=(
                    "GEMINI_API_KEY is not configured. Add it to backend/.env for real embeddings."
                ),
                status_code=503,
            )
        quota_service.consume_quota(
            db,
            provider="gemini_embed",
            units=1,
            hard_limit=settings.gemini_embed_daily_limit,
        )

        last_exc: Exception | None = None
        raw_vecs: list[list[float]] | None = None
        for attempt in range(max_retries + 1):
            try:
                raw_vecs = provider_fn(batch_texts, task_type, active_dims, active_model)
                break
            except AppError:
                raise
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                err_code = getattr(exc, "code", None)
                if err_code in {400, 401, 403, 404}:
                    # Non-retryable client/auth/config error: fail immediately.
                    break
                is_transient = (
                    (isinstance(err_code, int) and err_code in {429, 500, 502, 503, 504})
                    or isinstance(exc, TimeoutError)
                    or "timeout" in type(exc).__name__.lower()
                )
                if not is_transient:
                    break
                if attempt < max_retries:
                    time.sleep((1.5**attempt) + random.uniform(0.1, 0.3))  # noqa: S311
                    continue

        if raw_vecs is None:
            logger.error(
                "Gemini embedding request failed",
                extra={"extra_data": {"error_type": type(last_exc).__name__}},
            )
            raise AppError(
                code="EMBEDDING_PROVIDER_ERROR",
                message="Embedding generation failed. Please retry later.",
                status_code=502,
            ) from last_exc

        for idx, raw_vec in zip(batch_idxs, raw_vecs, strict=True):
            norm_vec = l2_normalize(raw_vec, expected_dims=active_dims)
            results[idx] = norm_vec
            quota_service.set_cached_response(
                db,
                cache_key=cache_keys[idx],
                provider="gemini",
                response_data={"vector": norm_vec, "model": active_model, "dims": active_dims},
                ttl_hours=cache_ttl_hours,
            )

    return [vec for vec in results if vec is not None]


def embed_transient_query(
    db: Session, *, query: str, embed_fn: EmbedFn | None = None
) -> list[float]:
    """Generate a transient RETRIEVAL_QUERY vector (NEVER stored in content_embeddings)."""
    return embed_texts(
        db,
        texts=[query.strip()],
        task_type="RETRIEVAL_QUERY",
        embed_fn=embed_fn,
        cache_ttl_hours=24,
    )[0]


def _upsert_embedding_row(
    db: Session,
    *,
    profile: EmbeddingProfile,
    entity_type: str,
    entity_id: uuid.UUID,
    chunk_index: int,
    text_value: str,
    vector: list[float],
    start_sec: int | None = None,
    end_sec: int | None = None,
) -> ContentEmbedding:
    content_hash = _hash_text(text_value)
    existing = db.execute(
        select(ContentEmbedding).where(
            ContentEmbedding.embedding_profile_id == profile.id,
            ContentEmbedding.entity_type == entity_type,
            ContentEmbedding.entity_id == entity_id,
            ContentEmbedding.chunk_index == chunk_index,
        )
    ).scalar_one_or_none()
    preview = text_value[:320]
    if existing is None:
        row = ContentEmbedding(
            embedding_profile_id=profile.id,
            entity_type=entity_type,
            entity_id=entity_id,
            chunk_index=chunk_index,
            chunk_text_preview=preview,
            start_sec=start_sec,
            end_sec=end_sec,
            embedding=vector,
            content_hash=content_hash,
        )
        db.add(row)
        db.flush()
        return row
    existing.chunk_text_preview = preview
    existing.start_sec = start_sec
    existing.end_sec = end_sec
    existing.embedding = vector
    existing.content_hash = content_hash
    db.flush()
    return existing


def _needs_embedding(
    db: Session,
    *,
    profile_id: uuid.UUID,
    entity_type: str,
    entity_id: uuid.UUID,
    chunk_index: int,
    content_hash: str,
) -> bool:
    existing_hash = db.execute(
        select(ContentEmbedding.content_hash).where(
            ContentEmbedding.embedding_profile_id == profile_id,
            ContentEmbedding.entity_type == entity_type,
            ContentEmbedding.entity_id == entity_id,
            ContentEmbedding.chunk_index == chunk_index,
        )
    ).scalar_one_or_none()
    return existing_hash != content_hash


def embed_entities(
    db: Session,
    *,
    items: list[dict[str, Any]],
    task_type: str = "SEMANTIC_SIMILARITY",
    embed_fn: EmbedFn | None = None,
) -> int:
    """Persist deduplicated embeddings into the requested task-space profile.

    Each item dict: entity_type, entity_id, chunk_index (default 0), text, start_sec, end_sec.
    """
    profile = get_active_profile(db, task_type=task_type)
    pending: list[dict[str, Any]] = []
    for item in items:
        txt = str(item["text"]).strip()
        if not txt:
            continue
        ch = _hash_text(txt)
        if _needs_embedding(
            db,
            profile_id=profile.id,
            entity_type=item["entity_type"],
            entity_id=item["entity_id"],
            chunk_index=int(item.get("chunk_index", 0)),
            content_hash=ch,
        ):
            pending.append({**item, "text": txt})

    if not pending:
        return 0

    vectors = embed_texts(
        db,
        texts=[p["text"] for p in pending],
        task_type=task_type,
        model=profile.model_name,
        dimensions=profile.dimensions,
        embed_fn=embed_fn,
    )
    for item, vec in zip(pending, vectors, strict=True):
        _upsert_embedding_row(
            db,
            profile=profile,
            entity_type=item["entity_type"],
            entity_id=item["entity_id"],
            chunk_index=int(item.get("chunk_index", 0)),
            text_value=item["text"],
            vector=vec,
            start_sec=item.get("start_sec"),
            end_sec=item.get("end_sec"),
        )
    db.commit()
    return len(pending)


def embed_transcript_chunks(
    db: Session,
    *,
    transcript: ResourceTranscript,
    task_types: tuple[str, ...] = ("SEMANTIC_SIMILARITY", "RETRIEVAL_DOCUMENT"),
    embed_fn: EmbedFn | None = None,
) -> dict[str, int]:
    """Chunk a compliant transcript and embed into task-space-isolated profiles."""
    segments = list(transcript.segments_json or [])
    if not segments:
        return {t: 0 for t in task_types}
    chunks = transcript_service.chunk_transcript_segments(segments)
    items = [
        {
            "entity_type": "transcript_chunk",
            "entity_id": transcript.id,
            "chunk_index": ch["chunk_index"],
            "text": ch["text"],
            "start_sec": ch["start_sec"],
            "end_sec": ch["end_sec"],
        }
        for ch in chunks
    ]
    counts: dict[str, int] = {}
    for tt in task_types:
        counts[tt] = embed_entities(db, items=items, task_type=tt, embed_fn=embed_fn)
    return counts


def embed_subject_entities(
    db: Session,
    *,
    subject_id: uuid.UUID,
    embed_fn: EmbedFn | None = None,
) -> dict[str, int]:
    """Embed topics, subtopics, and linked resource metadata/transcripts for a subject."""
    subject = db.get(Subject, subject_id)
    if subject is None:
        raise AppError(code="NOT_FOUND", message="Subject not found.", status_code=404)

    topics = list(
        db.execute(
            select(Topic).join(Unit, Unit.id == Topic.unit_id).where(Unit.subject_id == subject_id)
        )
        .scalars()
        .all()
    )
    topic_ids = [t.id for t in topics]
    subtopics = (
        list(db.execute(select(Subtopic).where(Subtopic.topic_id.in_(topic_ids))).scalars().all())
        if topic_ids
        else []
    )
    resources = (
        list(
            db.execute(
                select(Resource)
                .join(ResourceTopic, ResourceTopic.resource_id == Resource.id)
                .where(ResourceTopic.topic_id.in_(topic_ids), Resource.is_active.is_(True))
                .distinct()
            )
            .scalars()
            .all()
        )
        if topic_ids
        else []
    )

    items: list[dict[str, Any]] = []
    for t in topics:
        kw = ", ".join(t.keywords_json or [])
        text_val = " | ".join(filter(None, [subject.title, t.title, t.description, kw]))
        items.append(
            {
                "entity_type": "topic",
                "entity_id": t.id,
                "chunk_index": 0,
                "text": text_val,
            }
        )
    for st in subtopics:
        text_val = " | ".join(filter(None, [st.title, st.description]))
        items.append(
            {"entity_type": "subtopic", "entity_id": st.id, "chunk_index": 0, "text": text_val}
        )
    for res in resources:
        text_val = " | ".join(filter(None, [res.title, res.author_or_instructor, res.description]))
        items.append(
            {
                "entity_type": "resource_metadata",
                "entity_id": res.id,
                "chunk_index": 0,
                "text": text_val,
            }
        )

    sim_count = embed_entities(db, items=items, task_type="SEMANTIC_SIMILARITY", embed_fn=embed_fn)
    doc_count = embed_entities(db, items=items, task_type="RETRIEVAL_DOCUMENT", embed_fn=embed_fn)

    tx_chunks = 0
    for res in resources:
        best_tx = transcript_service.get_best_transcript(db, resource_id=res.id)
        if best_tx is not None and best_tx.segments_json:
            tx_res = embed_transcript_chunks(
                db,
                transcript=best_tx,
                task_types=("SEMANTIC_SIMILARITY",),
                embed_fn=embed_fn,
            )
            tx_chunks += tx_res.get("SEMANTIC_SIMILARITY", 0)

    return {
        "semantic_similarity_embedded": sim_count,
        "retrieval_document_embedded": doc_count,
        "transcript_chunks_embedded": tx_chunks,
    }


def find_similar_embeddings(
    db: Session,
    *,
    query_vector: list[float],
    task_type: str = "SEMANTIC_SIMILARITY",
    entity_types: list[str] | None = None,
    entity_id_filter: uuid.UUID | None = None,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """Run pgvector cosine search strictly scoped inside a single embedding_profile."""
    profile = get_active_profile(db, task_type=task_type)
    norm_q = l2_normalize(query_vector, expected_dims=profile.dimensions)
    distance = ContentEmbedding.embedding.cosine_distance(norm_q)

    stmt = select(
        ContentEmbedding.id,
        ContentEmbedding.entity_type,
        ContentEmbedding.entity_id,
        ContentEmbedding.chunk_index,
        ContentEmbedding.chunk_text_preview,
        ContentEmbedding.start_sec,
        ContentEmbedding.end_sec,
        (1.0 - distance).label("cosine_similarity"),
    ).where(ContentEmbedding.embedding_profile_id == profile.id)

    if entity_types:
        stmt = stmt.where(ContentEmbedding.entity_type.in_(list(entity_types)))
    if entity_id_filter is not None:
        stmt = stmt.where(ContentEmbedding.entity_id == entity_id_filter)

    rows = db.execute(stmt.order_by(distance.asc()).limit(max(1, min(50, limit)))).mappings().all()
    return [
        {
            "embedding_id": r["id"],
            "entity_type": r["entity_type"],
            "entity_id": r["entity_id"],
            "chunk_index": int(r["chunk_index"]),
            "chunk_text_preview": r["chunk_text_preview"],
            "start_sec": r["start_sec"],
            "end_sec": r["end_sec"],
            "cosine_similarity": round(float(r["cosine_similarity"]), 4),
        }
        for r in rows
    ]
