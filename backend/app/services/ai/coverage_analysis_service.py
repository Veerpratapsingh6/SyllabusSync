"""Evidence-based syllabus coverage intelligence with immutable AI history.

Strict invariants enforced in both code and PostgreSQL CHECK constraints/triggers:
- Evidence Ladder:
  - `tier3_title_metadata_only` / `none_insufficient` -> ALWAYS `unknown_not_verified`.
  - `tier2_chapters_description` -> NEVER `fully_covered` and NEVER `missing`.
  - `official_syllabus_toc` -> NEVER `fully_covered`.
  - `fully_covered` / `missing` require inspectable evidence.
- AI coverage updates create NEW immutable rows and supersede old rows; they never
  mutate the 17 AI fields, never overwrite human verification verdicts, and never
  touch `user_progress`.
"""

import hashlib
import json
import re
import uuid
from collections.abc import Callable
from decimal import Decimal
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.exceptions import AppError
from app.models.academic import Semester, Subject, Subtopic, SyllabusVersion, Topic, Unit
from app.models.coverage import CoverageEvidence
from app.models.embedding import ContentEmbedding
from app.models.learning_path import TopicResourceRecommendation
from app.models.planner import UserProgress
from app.models.resource import Resource, ResourceTopic, ResourceTranscript
from app.models.user import User
from app.schemas.coverage import CoverageLLMVerdict
from app.services import audit_log_service, integrity, transcript_service
from app.services.ai import base_llm_client, embedding_service

PROMPT_VERSION = "coverage_v1"
_LLM_SYSTEM_PROMPT = (
    "You are an academic syllabus coverage auditor. Evaluate ONLY the provided verbatim "
    "resource evidence chunks against the syllabus topic. Never invent facts, timestamps, "
    "or excerpts. If the evidence is insufficient to confirm coverage or absence, return "
    "'unknown_not_verified'. Distinguish 'missing' (inspectable full content does not cover "
    "the topic) from 'unknown_not_verified' (lack of inspectable evidence)."
)

# Injectable analyzer for deterministic testing without live API calls:
# (topic_title, topic_desc, evidence_tier, candidate_chunks) -> (CoverageLLMVerdict, model_name)
LLMAnalyzerFn = Callable[
    [str, str | None, str, list[dict[str, Any]]],
    tuple[CoverageLLMVerdict, str],
]


def _assert_can_view_syllabus(sv: SyllabusVersion, user: User | None) -> None:
    if sv.visibility == "public_official":
        return
    if user is None:
        raise AppError(
            code="UNAUTHORIZED",
            message="Authentication required to view private syllabus coverage.",
            status_code=401,
        )
    if user.role == "admin" or sv.owner_user_id == user.id:
        return
    raise AppError(
        code="FORBIDDEN",
        message="You do not have permission to access this syllabus coverage.",
        status_code=403,
    )


def assert_subject_coverage_access(
    db: Session, *, subject_id: uuid.UUID, user: User | None
) -> Subject:
    subject = db.get(Subject, subject_id)
    if subject is None:
        raise AppError(code="NOT_FOUND", message="Subject not found.", status_code=404)
    sem = db.get(Semester, subject.semester_id)
    sv = db.get(SyllabusVersion, sem.syllabus_version_id) if sem is not None else None
    if sv is not None:
        _assert_can_view_syllabus(sv, user)
    return subject


def assert_topic_coverage_access(
    db: Session, *, topic_id: uuid.UUID, user: User | None
) -> tuple[Topic, Unit]:
    topic = db.get(Topic, topic_id)
    if topic is None:
        raise AppError(code="NOT_FOUND", message="Topic not found.", status_code=404)
    unit = db.get(Unit, topic.unit_id)
    if unit is None:
        raise AppError(code="NOT_FOUND", message="Unit not found.", status_code=404)
    assert_subject_coverage_access(db, subject_id=unit.subject_id, user=user)
    return topic, unit


def _get_best_transcript_for_pair(
    db: Session, *, resource_id: uuid.UUID, video_resource_id: uuid.UUID | None
) -> ResourceTranscript | None:
    """Prefer a specific mapped video's compliant transcript, else fall back to parent resource."""
    if video_resource_id is not None:
        v_tx = transcript_service.get_best_transcript(db, resource_id=video_resource_id)
        if v_tx is not None:
            return v_tx
    return transcript_service.get_best_transcript(db, resource_id=resource_id)


def _clamp_decimal_0_1(val: float | Decimal | None) -> Decimal | None:
    if val is None:
        return None
    f = max(0.0, min(1.0, float(val)))
    return Decimal(f"{f:.3f}")


def _lexical_overlap_score(query_text: str, candidate_text: str) -> float:
    q_tokens = {w for w in re.findall(r"[\w\u0900-\u097F]+", query_text.lower()) if len(w) > 2}
    if not q_tokens:
        return 0.0
    c_tokens = set(re.findall(r"[\w\u0900-\u097F]+", candidate_text.lower()))
    return round(len(q_tokens & c_tokens) / len(q_tokens), 4)


def _compute_evidence_hash(
    *,
    topic_id: uuid.UUID,
    subtopic_id: uuid.UUID | None,
    resource_id: uuid.UUID,
    video_resource_id: uuid.UUID | None,
    evidence_tier: str,
    transcript_sha: str | None,
    ai_coverage_status: str,
    analysis_model: str,
    prompt_version: str,
) -> str:
    payload = json.dumps(
        {
            "topic_id": str(topic_id),
            "subtopic_id": str(subtopic_id) if subtopic_id else None,
            "resource_id": str(resource_id),
            "video_resource_id": str(video_resource_id) if video_resource_id else None,
            "evidence_tier": evidence_tier,
            "transcript_sha": transcript_sha,
            "ai_coverage_status": ai_coverage_status,
            "analysis_model": analysis_model,
            "prompt_version": prompt_version,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _enforce_evidence_ladder(
    *,
    evidence_tier: str,
    proposed_status: str,
    reason_code: str,
    is_complete_inspection: bool = True,
) -> tuple[str, str]:
    """Guarantee verdict obeys the PostgreSQL Evidence Ladder CHECK constraints.

    Strict `missing` rule:
    - An `official_syllabus_toc` proves a topic belongs to the syllabus; it does NOT prove
      a learning resource fails to teach it.
    - AI `missing` requires complete, inspectable Tier-1 transcript evidence.
    - Incomplete inspection (e.g. truncated chunk window) remains `unknown_not_verified`.
    """
    if evidence_tier in {"tier3_title_metadata_only", "none_insufficient"}:
        return "unknown_not_verified", (
            "TITLE_ONLY_INSUFFICIENT"
            if evidence_tier == "tier3_title_metadata_only"
            else "NO_INSPECTABLE_EVIDENCE"
        )
    if evidence_tier == "tier2_chapters_description":
        if proposed_status in {"fully_covered", "missing"}:
            return "unknown_not_verified", "CHAPTER_TIER_CANNOT_CONFIRM"
        return proposed_status, reason_code
    if evidence_tier == "official_syllabus_toc":
        if proposed_status == "fully_covered":
            return "partially_covered", "TOC_CANNOT_CONFIRM_FULL"
        if proposed_status == "missing":
            return "unknown_not_verified", "TOC_CANNOT_CONFIRM_MISSING"
        return proposed_status, reason_code
    if proposed_status == "missing" and not is_complete_inspection:
        return "unknown_not_verified", "INCOMPLETE_TRANSCRIPT_INSPECTION"
    return proposed_status, reason_code


def _retrieve_candidate_chunks(
    db: Session,
    *,
    topic: Topic,
    subtopic: Subtopic | None,
    transcript: ResourceTranscript | None,
    resource: Resource,
    top_k: int = 4,
) -> tuple[list[dict[str, Any]], float | None]:
    """Retrieve best matching chunks using pgvector (SEMANTIC_SIMILARITY) or lexical fallback."""
    topic_text = " ".join(
        filter(
            None,
            [
                topic.title,
                topic.description,
                subtopic.title if subtopic else None,
                subtopic.description if subtopic else None,
                " ".join(topic.keywords_json or []),
            ],
        )
    )

    if transcript is None or not transcript.segments_json:
        return [], None

    if transcript.source_type == "description_chapters_only":
        chunks = [
            {
                "chunk_index": idx,
                "start_sec": seg.get("start_sec"),
                "end_sec": seg.get("end_sec"),
                "text": str(seg.get("text") or "").strip(),
            }
            for idx, seg in enumerate(list(transcript.segments_json))
            if str(seg.get("text") or "").strip()
        ]
    else:
        chunks = transcript_service.chunk_transcript_segments(list(transcript.segments_json))
    if not chunks:
        return [], None

    # Prefer pgvector cosine similarity inside the SEMANTIC_SIMILARITY profile when available
    try:
        profile = embedding_service.get_active_profile(db, task_type="SEMANTIC_SIMILARITY")
        query_emb = db.execute(
            select(ContentEmbedding.embedding).where(
                ContentEmbedding.embedding_profile_id == profile.id,
                ContentEmbedding.entity_type == ("subtopic" if subtopic else "topic"),
                ContentEmbedding.entity_id == (subtopic.id if subtopic else topic.id),
                ContentEmbedding.chunk_index == 0,
            )
        ).scalar_one_or_none()
        if query_emb is not None:
            hits = embedding_service.find_similar_embeddings(
                db,
                query_vector=[float(x) for x in query_emb],
                task_type="SEMANTIC_SIMILARITY",
                entity_types=["transcript_chunk"],
                entity_id_filter=transcript.id,
                limit=top_k,
            )
            if hits:
                chunk_by_idx = {ch["chunk_index"]: ch for ch in chunks}
                merged: list[dict[str, Any]] = []
                for h in hits:
                    ch = chunk_by_idx.get(h["chunk_index"])
                    if ch is None:
                        continue
                    merged.append({**ch, "semantic_similarity": h["cosine_similarity"]})
                if merged:
                    best_sim = max(0.0, min(1.0, float(merged[0]["semantic_similarity"])))
                    return merged, best_sim
    except AppError:
        pass

    # Lexical fallback (never reported as semantic_similarity_score — stays None)
    scored = [
        {**ch, "lexical_score": _lexical_overlap_score(topic_text, ch["text"])} for ch in chunks
    ]
    scored.sort(key=lambda c: c["lexical_score"], reverse=True)
    return scored[:top_k], None


def _default_llm_analyzer(
    db: Session,
    *,
    topic_title: str,
    topic_desc: str | None,
    evidence_tier: str,
    candidate_chunks: list[dict[str, Any]],
) -> tuple[CoverageLLMVerdict, str]:
    settings = get_settings()
    formatted_chunks = "\n\n".join(
        f"[chunk_index={c['chunk_index']} "
        f"start_sec={c.get('start_sec')} end_sec={c.get('end_sec')}]\n{c['text'][:1000]}"
        for c in candidate_chunks
    )
    user_prompt = (
        f"EVIDENCE_TIER: {evidence_tier}\n"
        f"TOPIC: {topic_title}\n"
        f"TOPIC_DESCRIPTION: {topic_desc or 'N/A'}\n\n"
        f"CANDIDATE_EVIDENCE_CHUNKS:\n{formatted_chunks}\n\n"
        "Return strict JSON matching CoverageLLMVerdict. Only cite text verbatim from the chunks."
    )
    verdict, meta = base_llm_client.generate_structured_json(
        db,
        system_prompt=_LLM_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        output_schema=CoverageLLMVerdict,
        prompt_version=PROMPT_VERSION,
        cache_ttl_hours=168,
    )
    return verdict, str(meta.get("model") or settings.gemini_model)


def _persist_coverage_with_supersession(
    db: Session,
    *,
    topic_id: uuid.UUID,
    subtopic_id: uuid.UUID | None,
    resource_id: uuid.UUID,
    video_resource_id: uuid.UUID | None,
    evidence_tier: str,
    ai_coverage_status: str,
    coverage_reason_code: str,
    ai_confidence_score: Decimal,
    semantic_similarity_score: Decimal | None,
    timestamp_start_sec: int | None,
    timestamp_end_sec: int | None,
    transcript_excerpt: str | None,
    explanation: str,
    analysis_model: str,
    evidence_hash: str,
    force: bool = False,
) -> CoverageEvidence:
    """Insert immutable CoverageEvidence row, superseding any prior `is_current=true` row."""
    sub_clause = (
        CoverageEvidence.subtopic_id == subtopic_id
        if subtopic_id is not None
        else CoverageEvidence.subtopic_id.is_(None)
    )
    vid_clause = (
        CoverageEvidence.video_resource_id == video_resource_id
        if video_resource_id is not None
        else CoverageEvidence.video_resource_id.is_(None)
    )
    existing = db.execute(
        select(CoverageEvidence)
        .where(
            CoverageEvidence.topic_id == topic_id,
            sub_clause,
            CoverageEvidence.resource_id == resource_id,
            vid_clause,
            CoverageEvidence.is_current.is_(True),
        )
        .with_for_update()
    ).scalar_one_or_none()

    if existing is not None and not force and existing.evidence_hash == evidence_hash:
        return existing

    had_human_review = existing is not None and existing.human_verification_status != "unverified"
    if existing is not None:
        # Must flip old row to is_current=False and flush before inserting new current row
        existing.is_current = False
        db.flush()

    new_row = CoverageEvidence(
        topic_id=topic_id,
        subtopic_id=subtopic_id,
        resource_id=resource_id,
        video_resource_id=video_resource_id,
        evidence_tier=evidence_tier,
        ai_coverage_status=ai_coverage_status,
        coverage_reason_code=coverage_reason_code[:64],
        ai_confidence_score=ai_confidence_score,
        semantic_similarity_score=semantic_similarity_score,
        timestamp_start_sec=timestamp_start_sec,
        timestamp_end_sec=timestamp_end_sec,
        transcript_excerpt=transcript_excerpt[:1200] if transcript_excerpt else None,
        explanation=explanation,
        analysis_model=analysis_model[:80],
        prompt_version=PROMPT_VERSION,
        evidence_hash=evidence_hash,
        is_current=True,
        pending_human_recheck=had_human_review,
    )
    db.add(new_row)
    db.flush()

    if existing is not None:
        existing.superseded_by_id = new_row.id
        db.flush()

    return new_row


def analyze_topic_resource(
    db: Session,
    *,
    topic_id: uuid.UUID,
    resource_id: uuid.UUID,
    subtopic_id: uuid.UUID | None = None,
    video_resource_id: uuid.UUID | None = None,
    force: bool = False,
    llm_analyzer: LLMAnalyzerFn | None = None,
) -> CoverageEvidence:
    """Evaluate a single (topic, resource) pair strictly adhering to the Evidence Ladder."""
    integrity.validate_topic_subtopic_pair(db, topic_id=topic_id, subtopic_id=subtopic_id)
    topic = db.get(Topic, topic_id)
    if topic is None:
        raise AppError(code="NOT_FOUND", message="Topic not found.", status_code=404)
    subtopic = db.get(Subtopic, subtopic_id) if subtopic_id is not None else None
    resource = db.get(Resource, resource_id)
    if resource is None or not resource.is_active:
        raise AppError(code="NOT_FOUND", message="Resource not found.", status_code=404)

    settings = get_settings()
    transcript = _get_best_transcript_for_pair(
        db, resource_id=resource.id, video_resource_id=video_resource_id
    )
    meta_toc = (resource.metadata_json or {}).get("toc_text")
    has_official_toc = bool(isinstance(meta_toc, str) and meta_toc.strip())
    evidence_tier = transcript_service.resolve_evidence_tier(
        transcript, has_official_toc=has_official_toc
    )
    tx_sha = transcript.sha256_hash if transcript else None

    # Weak/absent evidence NEVER yields fully_covered, partially_covered, or missing.
    if evidence_tier in {"tier3_title_metadata_only", "none_insufficient"}:
        status = "unknown_not_verified"
        reason_code = (
            "TITLE_ONLY_INSUFFICIENT"
            if evidence_tier == "tier3_title_metadata_only"
            else "NO_TRANSCRIPT_AVAILABLE"
        )
        explanation = (
            "No compliant transcript, chapter list, or official table of contents is available. "
            "Title and metadata alone are insufficient to verify or rule out topic coverage."
            if evidence_tier == "tier3_title_metadata_only"
            else "No inspectable evidence is available for this resource; marked Unknown "
            "rather than Missing."
        )
        model_name = "evidence_ladder_guard_v1"
        ev_hash = _compute_evidence_hash(
            topic_id=topic.id,
            subtopic_id=subtopic_id,
            resource_id=resource.id,
            video_resource_id=video_resource_id,
            evidence_tier=evidence_tier,
            transcript_sha=tx_sha,
            ai_coverage_status=status,
            analysis_model=model_name,
            prompt_version=PROMPT_VERSION,
        )
        row = _persist_coverage_with_supersession(
            db,
            topic_id=topic.id,
            subtopic_id=subtopic_id,
            resource_id=resource.id,
            video_resource_id=video_resource_id,
            evidence_tier=evidence_tier,
            ai_coverage_status=status,
            coverage_reason_code=reason_code,
            ai_confidence_score=Decimal("0.000"),
            semantic_similarity_score=None,
            timestamp_start_sec=None,
            timestamp_end_sec=None,
            transcript_excerpt=None,
            explanation=explanation,
            analysis_model=model_name,
            evidence_hash=ev_hash,
            force=force,
        )
        db.commit()
        return row

    # Tier 2 (description chapters) -> deterministic chapter match capped at partially_covered
    if evidence_tier == "tier2_chapters_description":
        candidates, best_sim = _retrieve_candidate_chunks(
            db, topic=topic, subtopic=subtopic, transcript=transcript, resource=resource, top_k=3
        )
        best_chunk = candidates[0] if candidates else None
        sim_ok = best_sim is not None and best_sim >= settings.coverage_min_similarity_partial
        lex_ok = bool(best_chunk and best_chunk.get("lexical_score", 0.0) >= 0.5)
        if best_chunk and (sim_ok or lex_ok):
            status = "partially_covered"
            reason_code = "DESCRIPTION_CHAPTER_MATCH"
            confidence = Decimal(f"{min(0.65, best_sim if best_sim is not None else 0.55):.3f}")
            explanation = (
                "Timestamped chapter markers in the official video description match this topic. "
                "Full transcript verification is still required to confirm complete coverage."
            )
            excerpt = best_chunk["text"]
            ts_start = best_chunk.get("start_sec")
            ts_end = best_chunk.get("end_sec")
        else:
            status = "unknown_not_verified"
            reason_code = "CHAPTER_EVIDENCE_INCONCLUSIVE"
            confidence = Decimal("0.200")
            explanation = (
                "Description chapters do not provide enough detail to confirm or rule out "
                "this topic without an inspectable transcript."
            )
            excerpt = best_chunk["text"] if best_chunk else None
            ts_start = best_chunk.get("start_sec") if best_chunk else None
            ts_end = best_chunk.get("end_sec") if best_chunk else None

        model_name = "evidence_ladder_chapter_v1"
        status, reason_code = _enforce_evidence_ladder(
            evidence_tier=evidence_tier, proposed_status=status, reason_code=reason_code
        )
        ev_hash = _compute_evidence_hash(
            topic_id=topic.id,
            subtopic_id=subtopic_id,
            resource_id=resource.id,
            video_resource_id=video_resource_id,
            evidence_tier=evidence_tier,
            transcript_sha=tx_sha,
            ai_coverage_status=status,
            analysis_model=model_name,
            prompt_version=PROMPT_VERSION,
        )
        row = _persist_coverage_with_supersession(
            db,
            topic_id=topic.id,
            subtopic_id=subtopic_id,
            resource_id=resource.id,
            video_resource_id=video_resource_id,
            evidence_tier=evidence_tier,
            ai_coverage_status=status,
            coverage_reason_code=reason_code,
            ai_confidence_score=confidence,
            semantic_similarity_score=_clamp_decimal_0_1(best_sim),
            timestamp_start_sec=ts_start,
            timestamp_end_sec=ts_end,
            transcript_excerpt=excerpt,
            explanation=explanation,
            analysis_model=model_name,
            evidence_hash=ev_hash,
            force=force,
        )
        db.commit()
        return row

    # Tier 1 transcript OR Official TOC
    total_chunks = 0
    if evidence_tier == "official_syllabus_toc" and (
        transcript is None or not transcript.segments_json
    ):
        toc_text = str(meta_toc or "").strip()
        candidates = [
            {
                "chunk_index": 0,
                "start_sec": None,
                "end_sec": None,
                "text": toc_text[:3000],
            }
        ]
        total_chunks = 1
        best_sim = None
        tx_sha = hashlib.sha256(toc_text.encode("utf-8")).hexdigest()
    else:
        candidates, best_sim = _retrieve_candidate_chunks(
            db, topic=topic, subtopic=subtopic, transcript=transcript, resource=resource, top_k=4
        )
        if transcript is not None and transcript.segments_json:
            total_chunks = len(
                transcript_service.chunk_transcript_segments(list(transcript.segments_json))
            )

    is_complete_inspection = (
        evidence_tier in {"tier1_transcript_verified", "tier1_transcript_unverified"}
        and len(candidates) > 0
        and len(candidates) >= total_chunks
    )

    best_chunk = candidates[0] if candidates else None
    try:
        if llm_analyzer is not None:
            verdict, model_name = llm_analyzer(
                topic.title, topic.description, evidence_tier, candidates
            )
        else:
            verdict, model_name = _default_llm_analyzer(
                db,
                topic_title=topic.title,
                topic_desc=topic.description,
                evidence_tier=evidence_tier,
                candidate_chunks=candidates,
            )
        status, reason_code = _enforce_evidence_ladder(
            evidence_tier=evidence_tier,
            proposed_status=verdict.ai_coverage_status,
            reason_code=verdict.coverage_reason_code,
            is_complete_inspection=is_complete_inspection,
        )
        confidence = _clamp_decimal_0_1(verdict.ai_confidence_score) or Decimal("0.000")
        explanation = verdict.explanation

        cited_chunk = best_chunk
        if verdict.matched_chunk_index is not None:
            for c in candidates:
                if c["chunk_index"] == verdict.matched_chunk_index:
                    cited_chunk = c
                    break
        # Guard against hallucinated excerpts: accept cited_excerpt ONLY if substring of chunk
        excerpt = None
        if cited_chunk is not None:
            if verdict.cited_excerpt and verdict.cited_excerpt.strip() in cited_chunk["text"]:
                excerpt = verdict.cited_excerpt.strip()
            else:
                excerpt = cited_chunk["text"][:600]
        ts_start = cited_chunk.get("start_sec") if cited_chunk else None
        ts_end = cited_chunk.get("end_sec") if cited_chunk else None
    except AppError as exc:
        # Never fabricate a verdict when Gemini is unconfigured or quota-limited.
        status = "unknown_not_verified"
        reason_code = (
            "AI_VERIFIER_NOT_CONFIGURED"
            if exc.code == "GEMINI_NOT_CONFIGURED"
            else "AI_ANALYSIS_UNAVAILABLE"
        )
        confidence = Decimal("0.000")
        explanation = (
            f"Inspectable evidence is present ({evidence_tier}), but automated AI verification "
            f"could not complete ({exc.code}). Marked Unknown / Not Verified until analyzed "
            "or reviewed by a human."
        )
        excerpt = best_chunk["text"][:600] if best_chunk else None
        ts_start = best_chunk.get("start_sec") if best_chunk else None
        ts_end = best_chunk.get("end_sec") if best_chunk else None
        model_name = "evidence_ladder_deferred_v1"

    ev_hash = _compute_evidence_hash(
        topic_id=topic.id,
        subtopic_id=subtopic_id,
        resource_id=resource.id,
        video_resource_id=video_resource_id,
        evidence_tier=evidence_tier,
        transcript_sha=tx_sha,
        ai_coverage_status=status,
        analysis_model=model_name,
        prompt_version=PROMPT_VERSION,
    )
    row = _persist_coverage_with_supersession(
        db,
        topic_id=topic.id,
        subtopic_id=subtopic_id,
        resource_id=resource.id,
        video_resource_id=video_resource_id,
        evidence_tier=evidence_tier,
        ai_coverage_status=status,
        coverage_reason_code=reason_code,
        ai_confidence_score=confidence,
        semantic_similarity_score=_clamp_decimal_0_1(best_sim),
        timestamp_start_sec=ts_start,
        timestamp_end_sec=ts_end,
        transcript_excerpt=excerpt,
        explanation=explanation,
        analysis_model=model_name,
        evidence_hash=ev_hash,
        force=force,
    )
    db.commit()
    return row


def analyze_batch(
    db: Session,
    *,
    subject_id: uuid.UUID | None = None,
    topic_ids: list[uuid.UUID] | None = None,
    resource_ids: list[uuid.UUID] | None = None,
    preferred_language: str | None = None,
    user: User | None = None,
    force: bool = False,
    llm_analyzer: LLMAnalyzerFn | None = None,
) -> dict[str, int]:
    """Run evidence-based coverage analysis across ResourceTopic and Phase C recommendations."""
    target_topic_ids: list[uuid.UUID] = []
    if topic_ids:
        target_topic_ids = list(dict.fromkeys(topic_ids))
    elif subject_id is not None:
        subject = db.get(Subject, subject_id)
        if subject is None:
            raise AppError(code="NOT_FOUND", message="Subject not found.", status_code=404)
        target_topic_ids = list(
            db.execute(
                select(Topic.id)
                .join(Unit, Unit.id == Topic.unit_id)
                .where(Unit.subject_id == subject_id)
            )
            .scalars()
            .all()
        )
    else:
        raise AppError(
            code="TARGET_REQUIRED",
            message="Provide subject_id or topic_ids for coverage analysis.",
            status_code=400,
        )

    pairs: list[tuple[uuid.UUID, uuid.UUID, uuid.UUID | None]] = []
    seen_pairs: set[tuple[uuid.UUID, uuid.UUID, uuid.UUID | None]] = set()

    def _add_pair(tid: uuid.UUID, rid: uuid.UUID, vid: uuid.UUID | None = None) -> None:
        key = (tid, rid, vid)
        if key not in seen_pairs:
            seen_pairs.add(key)
            pairs.append(key)

    for tid in target_topic_ids:
        if resource_ids:
            for rid in dict.fromkeys(resource_ids):
                _add_pair(tid, rid, None)
        else:
            linked_rids = list(
                db.execute(
                    select(ResourceTopic.resource_id)
                    .join(Resource, Resource.id == ResourceTopic.resource_id)
                    .where(
                        ResourceTopic.topic_id == tid,
                        ResourceTopic.subtopic_id.is_(None),
                        Resource.is_active.is_(True),
                    )
                )
                .scalars()
                .all()
            )
            for rid in linked_rids:
                _add_pair(tid, rid, None)

            # Bridge Phase C user-scoped recommendations (primary + supplementary + video IDs).
            if user is not None:
                rec_stmt = select(
                    TopicResourceRecommendation.resource_id,
                    TopicResourceRecommendation.video_resource_id,
                ).where(
                    TopicResourceRecommendation.user_id == user.id,
                    TopicResourceRecommendation.topic_id == tid,
                    TopicResourceRecommendation.resource_id.is_not(None),
                )
                if preferred_language:
                    rec_stmt = rec_stmt.where(
                        TopicResourceRecommendation.preferred_language == preferred_language
                    )
                for rid, vid in db.execute(rec_stmt).all():
                    if rid is not None:
                        _add_pair(tid, rid, vid)

    analyzed = 0
    for tid, rid, vid in pairs:
        analyze_topic_resource(
            db,
            topic_id=tid,
            resource_id=rid,
            video_resource_id=vid,
            force=force,
            llm_analyzer=llm_analyzer,
        )
        analyzed += 1

    return {"topics_scanned": len(target_topic_ids), "pairs_analyzed": analyzed}


def _serialize_evidence(
    ev: CoverageEvidence,
    resource: Resource | None,
    video_resource: Resource | None = None,
    transcript: ResourceTranscript | None = None,
) -> dict[str, Any]:
    provenance_parts = [f"tier={ev.evidence_tier}", f"model={ev.analysis_model}"]
    if transcript is not None:
        provenance_parts.append(
            f"transcript={transcript.source_type} ({transcript.verification_status})"
        )
    if ev.human_verification_status != "unverified":
        provenance_parts.append(f"human={ev.human_verification_status}")

    return {
        "id": ev.id,
        "topic_id": ev.topic_id,
        "subtopic_id": ev.subtopic_id,
        "resource_id": ev.resource_id,
        "resource_title": resource.title if resource else None,
        "resource_type": resource.resource_type if resource else None,
        "resource_url": resource.url if resource else None,
        "resource_cost_type": resource.cost_type if resource else None,
        "video_resource_id": ev.video_resource_id,
        "video_title": video_resource.title if video_resource else None,
        "video_url": video_resource.url if video_resource else None,
        "transcript_source_type": transcript.source_type if transcript else None,
        "transcript_verification_status": (transcript.verification_status if transcript else None),
        "transcript_fetched_at": transcript.fetched_at if transcript else None,
        "evidence_provenance": " • ".join(provenance_parts),
        "evidence_tier": ev.evidence_tier,
        "ai_coverage_status": ev.ai_coverage_status,
        "effective_coverage_status": ev.effective_coverage_status,
        "coverage_reason_code": ev.coverage_reason_code,
        "ai_confidence_score": ev.ai_confidence_score,
        "semantic_similarity_score": ev.semantic_similarity_score,
        "timestamp_start_sec": ev.timestamp_start_sec,
        "timestamp_end_sec": ev.timestamp_end_sec,
        "transcript_excerpt": ev.transcript_excerpt,
        "explanation": ev.explanation,
        "analysis_model": ev.analysis_model,
        "prompt_version": ev.prompt_version,
        "evidence_hash": ev.evidence_hash,
        "is_current": ev.is_current,
        "superseded_by_id": ev.superseded_by_id,
        "human_verification_status": ev.human_verification_status,
        "human_corrected_status": ev.human_corrected_status,
        "human_verified_by": ev.human_verified_by,
        "human_verified_at": ev.human_verified_at,
        "human_correction_note": ev.human_correction_note,
        "pending_human_recheck": ev.pending_human_recheck,
        "created_at": ev.created_at,
    }


def _topic_has_contradiction(items: list[CoverageEvidence]) -> bool:
    """True when inspectable evidence disagrees or a reviewer disputed any row."""
    if any(ev.human_verification_status == "disputed" for ev in items):
        return True
    statuses = {ev.effective_coverage_status for ev in items}
    return "missing" in statuses and bool(statuses & {"fully_covered", "partially_covered"})


def _topic_effective_status(items: list[CoverageEvidence]) -> str:
    """Summarize current evidence rows for one topic without collapsing Unknown into Missing."""
    if not items:
        return "unknown_not_verified"
    statuses = {ev.effective_coverage_status for ev in items}
    if "fully_covered" in statuses:
        return "fully_covered"
    if "partially_covered" in statuses:
        return "partially_covered"
    if statuses == {"missing"}:
        return "missing"
    return "unknown_not_verified"


def get_subject_coverage(
    db: Session, *, subject_id: uuid.UUID, user: User | None = None
) -> dict[str, Any]:
    subject = assert_subject_coverage_access(db, subject_id=subject_id, user=user)

    units = list(
        db.execute(
            select(Unit).where(Unit.subject_id == subject_id).order_by(Unit.unit_number.asc())
        )
        .scalars()
        .all()
    )
    unit_ids = [u.id for u in units]
    topics = (
        list(
            db.execute(
                select(Topic)
                .where(Topic.unit_id.in_(unit_ids))
                .order_by(Topic.display_order.asc(), Topic.title.asc())
            )
            .scalars()
            .all()
        )
        if unit_ids
        else []
    )
    topic_ids = [t.id for t in topics]

    evidence_rows = (
        list(
            db.execute(
                select(CoverageEvidence)
                .where(
                    CoverageEvidence.topic_id.in_(topic_ids),
                    CoverageEvidence.is_current.is_(True),
                )
                .order_by(desc(CoverageEvidence.created_at))
            )
            .scalars()
            .all()
        )
        if topic_ids
        else []
    )
    res_ids = {ev.resource_id for ev in evidence_rows} | {
        ev.video_resource_id for ev in evidence_rows if ev.video_resource_id is not None
    }
    resources_by_id = (
        {
            r.id: r
            for r in db.execute(select(Resource).where(Resource.id.in_(res_ids))).scalars().all()
        }
        if res_ids
        else {}
    )
    tx_by_res: dict[uuid.UUID, ResourceTranscript | None] = {}
    for rid in res_ids:
        tx_by_res[rid] = transcript_service.get_best_transcript(db, resource_id=rid)

    # Read-only Phase C discovery status per topic (strictly separate from AI coverage!)
    discovery_by_topic: dict[uuid.UUID, str] = {}
    if user is not None and topic_ids:
        rec_rows = db.execute(
            select(
                TopicResourceRecommendation.topic_id,
                TopicResourceRecommendation.discovery_status,
            ).where(
                TopicResourceRecommendation.user_id == user.id,
                TopicResourceRecommendation.topic_id.in_(topic_ids),
            )
        ).all()
        rank = {
            "verified": 0,
            "candidate_found_unverified": 1,
            "no_reliable_resource_found": 2,
            "not_searched": 3,
        }
        for tid, dstatus in rec_rows:
            prev = discovery_by_topic.get(tid)
            if prev is None or rank.get(dstatus, 9) < rank.get(prev, 9):
                discovery_by_topic[tid] = dstatus

    progress_by_topic: dict[uuid.UUID, UserProgress] = {}
    student_progress_counts: dict[str, int] | None = None
    if user is not None and topic_ids:
        prog_rows = list(
            db.execute(
                select(UserProgress).where(
                    UserProgress.user_id == user.id,
                    UserProgress.topic_id.in_(topic_ids),
                    UserProgress.subtopic_id.is_(None),
                )
            )
            .scalars()
            .all()
        )
        progress_by_topic = {p.topic_id: p for p in prog_rows}
        student_progress_counts = {
            "not_started": 0,
            "in_progress": 0,
            "completed": 0,
            "needs_revision": 0,
        }
        for t in topics:
            st = progress_by_topic[t.id].status if t.id in progress_by_topic else "not_started"
            student_progress_counts[st] = student_progress_counts.get(st, 0) + 1

    ev_by_topic: dict[uuid.UUID, list[CoverageEvidence]] = {}
    for ev in evidence_rows:
        ev_by_topic.setdefault(ev.topic_id, []).append(ev)

    ai_counts = {
        "fully_covered": 0,
        "partially_covered": 0,
        "missing": 0,
        "unknown_not_verified": 0,
    }
    human_counts = {"unverified": 0, "confirmed": 0, "corrected": 0, "disputed": 0}
    tier_counts = {
        "tier1_transcript_verified": 0,
        "tier1_transcript_unverified": 0,
        "official_syllabus_toc": 0,
        "tier2_chapters_description": 0,
        "tier3_title_metadata_only": 0,
        "none_insufficient": 0,
    }

    topics_by_unit: dict[uuid.UUID, list[Topic]] = {}
    for t in topics:
        topics_by_unit.setdefault(t.unit_id, []).append(t)

    unit_summaries: list[dict[str, Any]] = []
    for u in units:
        t_summaries: list[dict[str, Any]] = []
        for t in topics_by_unit.get(u.id, []):
            evs = ev_by_topic.get(t.id, [])
            t_ai = {k: 0 for k in ai_counts}
            t_hum = {k: 0 for k in human_counts}
            t_tier = {k: 0 for k in tier_counts}
            for ev in evs:
                t_ai[ev.ai_coverage_status] += 1
                t_hum[ev.human_verification_status] += 1
                t_tier[ev.evidence_tier] += 1
                human_counts[ev.human_verification_status] += 1
                tier_counts[ev.evidence_tier] += 1

            eff = _topic_effective_status(evs)
            ai_counts[eff] += 1

            prog = progress_by_topic.get(t.id)
            prog_out = (
                {
                    "status": prog.status,
                    "completion_percent": prog.completion_percent,
                    "last_studied_at": prog.last_studied_at.isoformat()
                    if prog.last_studied_at
                    else None,
                }
                if prog is not None
                else ({"status": "not_started", "completion_percent": 0} if user else None)
            )
            t_summaries.append(
                {
                    "topic_id": t.id,
                    "topic_title": t.title,
                    "display_order": t.display_order,
                    "effective_status": eff,
                    "discovery_status": discovery_by_topic.get(t.id),
                    "has_contradictory_evidence": _topic_has_contradiction(evs),
                    "ai_status_counts": t_ai,
                    "human_status_counts": t_hum,
                    "evidence_tier_counts": t_tier,
                    "evidence_items": [
                        _serialize_evidence(
                            ev,
                            resources_by_id.get(ev.resource_id),
                            resources_by_id.get(ev.video_resource_id)
                            if ev.video_resource_id
                            else None,
                            (
                                tx_by_res.get(ev.video_resource_id)
                                if ev.video_resource_id
                                and tx_by_res.get(ev.video_resource_id) is not None
                                else tx_by_res.get(ev.resource_id)
                            ),
                        )
                        for ev in evs
                    ],
                    "student_progress": prog_out,
                }
            )
        unit_summaries.append(
            {
                "unit_id": u.id,
                "unit_number": u.unit_number,
                "unit_title": u.title,
                "topics": t_summaries,
            }
        )

    total_topics = len(topics)
    unknown_cnt = ai_counts["unknown_not_verified"]
    evaluated_topics_count = max(0, total_topics - unknown_cnt)
    unknown_share_percent = (
        round((unknown_cnt / total_topics) * 100.0, 1) if total_topics > 0 else 0.0
    )
    suppress_coverage_percentage = total_topics > 0 and unknown_share_percent >= 50.0

    notices: list[str] = []
    if unknown_cnt > 0:
        notices.append(
            "Unknown / Not Verified topics lack sufficient inspectable evidence and are never "
            "counted as Missing."
        )
    if suppress_coverage_percentage:
        notices.append(
            f"{unknown_cnt} of {total_topics} topics ({unknown_share_percent}%) remain "
            "Unknown / Not Verified. Coverage percentages are withheld from headlines so "
            "unverified topics are never misrepresented."
        )
    if not get_settings().gemini_api_key:
        notices.append(
            "GEMINI_API_KEY is not configured; automated Tier-1 AI verification and embeddings "
            "will remain queued/unknown until enabled."
        )

    return {
        "subject_id": subject.id,
        "subject_code": subject.code,
        "subject_title": subject.title,
        "total_topics": total_topics,
        "evaluated_topics_count": evaluated_topics_count,
        "unknown_share_percent": unknown_share_percent,
        "suppress_coverage_percentage": suppress_coverage_percentage,
        "ai_coverage_counts": ai_counts,
        "human_verification_counts": human_counts,
        "evidence_tier_counts": tier_counts,
        "student_progress_counts": student_progress_counts,
        "units": unit_summaries,
        "notices": notices,
    }


def get_topic_coverage(
    db: Session,
    *,
    topic_id: uuid.UUID,
    include_history: bool = False,
    user: User | None = None,
) -> dict[str, Any]:
    topic, unit = assert_topic_coverage_access(db, topic_id=topic_id, user=user)

    current_rows = list(
        db.execute(
            select(CoverageEvidence)
            .where(
                CoverageEvidence.topic_id == topic_id,
                CoverageEvidence.is_current.is_(True),
            )
            .order_by(desc(CoverageEvidence.created_at))
        )
        .scalars()
        .all()
    )
    history_rows = (
        list(
            db.execute(
                select(CoverageEvidence)
                .where(
                    CoverageEvidence.topic_id == topic_id,
                    CoverageEvidence.is_current.is_(False),
                )
                .order_by(desc(CoverageEvidence.created_at))
            )
            .scalars()
            .all()
        )
        if include_history
        else []
    )
    res_ids = {ev.resource_id for ev in [*current_rows, *history_rows]} | {
        ev.video_resource_id
        for ev in [*current_rows, *history_rows]
        if ev.video_resource_id is not None
    }
    resources_by_id = (
        {
            r.id: r
            for r in db.execute(select(Resource).where(Resource.id.in_(res_ids))).scalars().all()
        }
        if res_ids
        else {}
    )
    tx_by_res = {
        rid: transcript_service.get_best_transcript(db, resource_id=rid) for rid in res_ids
    }

    prog_out = None
    if user is not None:
        prog = db.execute(
            select(UserProgress).where(
                UserProgress.user_id == user.id,
                UserProgress.topic_id == topic_id,
                UserProgress.subtopic_id.is_(None),
            )
        ).scalar_one_or_none()
        prog_out = (
            {
                "status": prog.status,
                "completion_percent": prog.completion_percent,
                "last_studied_at": prog.last_studied_at.isoformat()
                if prog.last_studied_at
                else None,
            }
            if prog is not None
            else {"status": "not_started", "completion_percent": 0}
        )

    def _ser(ev: CoverageEvidence) -> dict[str, Any]:
        return _serialize_evidence(
            ev,
            resources_by_id.get(ev.resource_id),
            resources_by_id.get(ev.video_resource_id) if ev.video_resource_id else None,
            (
                tx_by_res.get(ev.video_resource_id)
                if ev.video_resource_id and tx_by_res.get(ev.video_resource_id) is not None
                else tx_by_res.get(ev.resource_id)
            ),
        )

    return {
        "topic_id": topic.id,
        "topic_title": topic.title,
        "subject_id": unit.subject_id,
        "current_evidence": [_ser(ev) for ev in current_rows],
        "history_evidence": [_ser(ev) for ev in history_rows],
        "student_progress": prog_out,
    }


def get_evidence_history(
    db: Session, *, evidence_id: uuid.UUID, user: User | None = None
) -> list[dict[str, Any]]:
    """Return the immutable supersession chain containing the given evidence record."""
    ev = db.get(CoverageEvidence, evidence_id)
    if ev is None:
        raise AppError(code="NOT_FOUND", message="Coverage evidence not found.", status_code=404)
    assert_topic_coverage_access(db, topic_id=ev.topic_id, user=user)

    sub_clause = (
        CoverageEvidence.subtopic_id == ev.subtopic_id
        if ev.subtopic_id is not None
        else CoverageEvidence.subtopic_id.is_(None)
    )
    vid_clause = (
        CoverageEvidence.video_resource_id == ev.video_resource_id
        if ev.video_resource_id is not None
        else CoverageEvidence.video_resource_id.is_(None)
    )
    chain = list(
        db.execute(
            select(CoverageEvidence)
            .where(
                CoverageEvidence.topic_id == ev.topic_id,
                sub_clause,
                CoverageEvidence.resource_id == ev.resource_id,
                vid_clause,
            )
            .order_by(desc(CoverageEvidence.created_at))
        )
        .scalars()
        .all()
    )
    res_ids = {r.resource_id for r in chain} | {
        r.video_resource_id for r in chain if r.video_resource_id is not None
    }
    res_map = (
        {
            r.id: r
            for r in db.execute(select(Resource).where(Resource.id.in_(res_ids))).scalars().all()
        }
        if res_ids
        else {}
    )
    tx_map = {rid: transcript_service.get_best_transcript(db, resource_id=rid) for rid in res_ids}
    return [
        _serialize_evidence(
            r,
            res_map.get(r.resource_id),
            res_map.get(r.video_resource_id) if r.video_resource_id else None,
            (
                tx_map.get(r.video_resource_id)
                if r.video_resource_id and tx_map.get(r.video_resource_id) is not None
                else tx_map.get(r.resource_id)
            ),
        )
        for r in chain
    ]


def verify_coverage_evidence(
    db: Session,
    *,
    evidence_id: uuid.UUID,
    actor: User,
    human_status: str,
    corrected_status: str | None = None,
    note: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    """Apply human verification on the independent human plane without mutating AI columns."""
    ev = db.get(CoverageEvidence, evidence_id)
    if ev is None:
        raise AppError(code="NOT_FOUND", message="Coverage evidence not found.", status_code=404)
    assert_topic_coverage_access(db, topic_id=ev.topic_id, user=actor)

    before_snapshot = {
        "human_verification_status": ev.human_verification_status,
        "human_corrected_status": ev.human_corrected_status,
        "ai_coverage_status": ev.ai_coverage_status,
    }
    integrity.apply_human_verification(
        ev,
        reviewer_id=actor.id,
        human_status=human_status,
        corrected_status=corrected_status,
        note=note,
    )
    if actor.role == "admin":
        audit_log_service.record_admin_action(
            db,
            actor=actor,
            action="coverage.human_verify",
            entity_type="coverage_evidence",
            entity_id=ev.id,
            before_snapshot=before_snapshot,
            after_snapshot={
                "human_verification_status": ev.human_verification_status,
                "human_corrected_status": ev.human_corrected_status,
                "ai_coverage_status": ev.ai_coverage_status,
            },
            ip_address=ip_address,
            user_agent=user_agent,
        )
    db.commit()
    db.refresh(ev)
    res = db.get(Resource, ev.resource_id)
    return _serialize_evidence(ev, res)
