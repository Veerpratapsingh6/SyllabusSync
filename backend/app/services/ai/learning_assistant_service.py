"""Phase G (G2 & G3): AI Learning Assistant and MCQ Practice Engine.

Strict architectural & safety guarantees:
- Reuses `base_llm_client.generate_structured_json()`, `transcript_service`, and
  `coverage_analysis_service.assert_topic_coverage_access()`.
- Private syllabi are strictly owner-scoped (`owner_user_id == user.id`); public official
  syllabi store shared study aids/questions (`owner_user_id = NULL`).
- Sends ZERO PII (no user name, email, notes, or user IDs) in Gemini prompts.
- Honest grounding: `transcript_grounded` ONLY when compliant `ResourceTranscript` segments
  exist for mapped resources; otherwise `syllabus_only`.
- Pre-submission practice question views NEVER include `correct_option_index` or `explanation`.
- Submitting a practice attempt grades strictly server-side and NEVER mutates `UserProgress`
  or `StudyPlanTask`.
"""

import hashlib
import json
import re
import uuid
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.models.academic import Semester, Subject, Subtopic, SyllabusVersion, Topic, Unit
from app.models.learning_path import TopicResourceRecommendation
from app.models.learning_practice import PracticeAttempt, PracticeQuestion, TopicStudyAid
from app.models.resource import Resource, ResourceTopic
from app.models.user import User
from app.schemas.smart_learning import (
    AIPracticeQuestionsOutput,
    AIStudyAidOutput,
)
from app.services import transcript_service
from app.services.ai import base_llm_client, coverage_analysis_service

STUDY_AID_PROMPT_VERSION = "study_aid_v1"
PRACTICE_PROMPT_VERSION = "practice_mcq_v1"

_GROUNDING_DISCLAIMER_SYLLABUS = (
    "Generated from syllabus topic metadata only (no verified compliant transcript excerpts "
    "were available). Cross-check key formulas and proofs against your textbook or lecture."
)
_GROUNDING_DISCLAIMER_TRANSCRIPT = (
    "Grounded in compliant transcript excerpts stored for this topic's linked resources "
    "plus syllabus metadata. Always verify exam-specific notation with your instructor."
)


def _normalize_stem(stem: str) -> str:
    return re.sub(r"[^a-z0-9\u0900-\u097f]+", " ", stem.lower()).strip()


def _hash_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _resolve_scope_owner(
    db: Session, *, topic_id: uuid.UUID, user: User | None
) -> tuple[Topic, Unit, Subject, SyllabusVersion, uuid.UUID | None]:
    """Validate access and determine owner_user_id scope for study aids & questions."""
    topic, unit = coverage_analysis_service.assert_topic_coverage_access(
        db, topic_id=topic_id, user=user
    )
    subject = db.get(Subject, unit.subject_id)
    if subject is None:
        raise AppError(code="NOT_FOUND", message="Subject not found.", status_code=404)
    sem = db.get(Semester, subject.semester_id)
    sv = db.get(SyllabusVersion, sem.syllabus_version_id) if sem is not None else None
    if sv is None:
        raise AppError(code="NOT_FOUND", message="Syllabus not found.", status_code=404)

    # Public official content is shared (`owner_user_id = None`); private is strictly owner-scoped.
    scope_owner_id: uuid.UUID | None = None
    if sv.visibility != "public_official":
        scope_owner_id = sv.owner_user_id
    return topic, unit, subject, sv, scope_owner_id


def _gather_grounding_context(
    db: Session,
    *,
    topic: Topic,
    unit: Unit,
    subject: Subject,
    user: User | None,
) -> tuple[str, str, list[dict[str, Any]]]:
    """Collect PII-free syllabus context and optional compliant transcript excerpts."""
    subtopics = list(
        db.execute(
            select(Subtopic.title)
            .where(Subtopic.topic_id == topic.id)
            .order_by(Subtopic.display_order.asc())
        )
        .scalars()
        .all()
    )
    candidate_rids: list[uuid.UUID] = []
    if user is not None:
        rec_rows = db.execute(
            select(
                TopicResourceRecommendation.video_resource_id,
                TopicResourceRecommendation.resource_id,
            ).where(
                TopicResourceRecommendation.user_id == user.id,
                TopicResourceRecommendation.topic_id == topic.id,
            )
        ).all()
        for vid, rid in rec_rows:
            if vid is not None:
                candidate_rids.append(vid)
            if rid is not None:
                candidate_rids.append(rid)

    rt_rids = list(
        db.execute(
            select(ResourceTopic.resource_id).where(
                ResourceTopic.topic_id == topic.id,
                ResourceTopic.subtopic_id.is_(None),
            )
        )
        .scalars()
        .all()
    )
    candidate_rids.extend(rt_rids)

    seen_rids: set[uuid.UUID] = set()
    excerpts: list[str] = []
    sources: list[dict[str, Any]] = []
    for rid in candidate_rids:
        if rid in seen_rids or len(excerpts) >= 3:
            continue
        seen_rids.add(rid)
        tx = transcript_service.get_best_transcript(db, resource_id=rid)
        if tx is None or not tx.segments_json or tx.source_type == "none_available":
            continue
        res = db.get(Resource, rid)
        chunks = transcript_service.chunk_transcript_segments(list(tx.segments_json))
        if not chunks:
            continue
        excerpt_text = chunks[0]["text"][:700]
        excerpts.append(f"[Source: {res.title if res else 'Linked Resource'}]\n{excerpt_text}")
        sources.append(
            {
                "resource_id": str(rid),
                "title": res.title if res else None,
                "source_type": tx.source_type,
                "verification_status": tx.verification_status,
                "start_sec": chunks[0].get("start_sec"),
            }
        )

    grounding_mode = "transcript_grounded" if excerpts else "syllabus_only"
    syllabus_block = (
        f"SUBJECT: {subject.code} — {subject.title}\n"
        f"UNIT {unit.unit_number}: {unit.title}\n"
        f"TOPIC: {topic.title}\n"
        f"DESCRIPTION: {topic.description or 'N/A'}\n"
        f"KEYWORDS: {', '.join(topic.keywords_json or []) or 'N/A'}\n"
        f"SUBTOPICS: {', '.join(subtopics) or 'N/A'}\n"
    )
    if excerpts:
        syllabus_block += "\nCOMPLIANT TRANSCRIPT EXCERPTS:\n" + "\n\n".join(excerpts)
    return syllabus_block, grounding_mode, sources


def _serialize_study_aid(row: TopicStudyAid, *, cached_from_db: bool = False) -> dict[str, Any]:
    return {
        "id": row.id,
        "topic_id": row.topic_id,
        "aid_type": row.aid_type,
        "difficulty": row.difficulty,
        "language": row.language,
        "content_json": row.content_json,
        "grounding_mode": row.grounding_mode,
        "grounding_sources_json": list(row.grounding_sources_json or []),
        "grounding_disclaimer": (
            _GROUNDING_DISCLAIMER_TRANSCRIPT
            if row.grounding_mode == "transcript_grounded"
            else _GROUNDING_DISCLAIMER_SYLLABUS
        ),
        "model_name": row.model_name,
        "prompt_version": row.prompt_version,
        "cached_from_db": cached_from_db,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def _scope_clause(model_col: Any, scope_owner_id: uuid.UUID | None) -> Any:
    return model_col == scope_owner_id if scope_owner_id is not None else model_col.is_(None)


# ---------- G2: AI Study Aids ----------
def get_topic_study_aids(
    db: Session, *, topic_id: uuid.UUID, user: User | None
) -> list[dict[str, Any]]:
    """Read-only list of saved study aids (zero Gemini quota)."""
    _topic, _unit, _subj, _sv, scope_owner_id = _resolve_scope_owner(
        db, topic_id=topic_id, user=user
    )
    rows = list(
        db.execute(
            select(TopicStudyAid)
            .where(
                TopicStudyAid.topic_id == topic_id,
                _scope_clause(TopicStudyAid.owner_user_id, scope_owner_id),
            )
            .order_by(desc(TopicStudyAid.updated_at))
        )
        .scalars()
        .all()
    )
    return [_serialize_study_aid(r, cached_from_db=True) for r in rows]


def generate_topic_study_aid(
    db: Session,
    *,
    topic_id: uuid.UUID,
    user: User,
    aid_type: str,
    difficulty: str,
    language: str,
    force: bool = False,
) -> dict[str, Any]:
    """Generate (or reuse cached) structured explanation/notes/summary for a syllabus topic."""
    topic, unit, subject, _sv, scope_owner_id = _resolve_scope_owner(
        db, topic_id=topic_id, user=user
    )

    existing = db.execute(
        select(TopicStudyAid).where(
            TopicStudyAid.topic_id == topic_id,
            _scope_clause(TopicStudyAid.owner_user_id, scope_owner_id),
            TopicStudyAid.aid_type == aid_type,
            TopicStudyAid.difficulty == difficulty,
            TopicStudyAid.language == language,
        )
    ).scalar_one_or_none()
    if existing is not None and not force:
        return _serialize_study_aid(existing, cached_from_db=True)

    context_block, grounding_mode, sources = _gather_grounding_context(
        db, topic=topic, unit=unit, subject=subject, user=user
    )
    lang_label = {
        "en": "clear English",
        "hi": "simple Hindi (Devanagari, keeping technical terms in English brackets)",
        "both": "bilingual English with concise Hindi explanations",
    }[language]
    aid_goal = {
        "explain": "a clear, intuitive step-by-step conceptual explanation",
        "notes": "structured exam-ready study notes with crisp definitions and subsections",
        "summary": "a concise rapid-revision summary highlighting essential concepts",
    }[aid_type]

    system_prompt = (
        "You are an expert university tutor creating accurate study material. "
        "Do not invent syllabus topics, citations, URLs, or claim video timestamps that "
        "were not provided. Output strict JSON matching AIStudyAidOutput."
    )
    user_prompt = (
        f"Write {aid_goal} at difficulty='{difficulty}' in {lang_label}.\n"
        f"GROUNDING_MODE: {grounding_mode}\n\n"
        f"{context_block}\n"
        "Return strict JSON only."
    )

    output, meta = base_llm_client.generate_structured_json(
        db,
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        output_schema=AIStudyAidOutput,
        prompt_version=STUDY_AID_PROMPT_VERSION,
        cache_ttl_hours=336,
    )
    content_dict = output.model_dump(mode="json")
    digest = _hash_text(json.dumps(content_dict, sort_keys=True, separators=(",", ":")))
    model_name = str(meta.get("model") or "gemini")[:80]

    if existing is None:
        row = TopicStudyAid(
            topic_id=topic_id,
            owner_user_id=scope_owner_id,
            aid_type=aid_type,
            difficulty=difficulty,
            language=language,
            content_json=content_dict,
            grounding_mode=grounding_mode,
            grounding_sources_json=sources,
            model_name=model_name,
            prompt_version=STUDY_AID_PROMPT_VERSION,
            content_hash=digest,
        )
        db.add(row)
    else:
        existing.content_json = content_dict
        existing.grounding_mode = grounding_mode
        existing.grounding_sources_json = sources
        existing.model_name = model_name
        existing.prompt_version = STUDY_AID_PROMPT_VERSION
        existing.content_hash = digest
        row = existing

    db.commit()
    db.refresh(row)
    return _serialize_study_aid(row, cached_from_db=False)


# ---------- G3: Practice Questions & Attempts ----------
def _serialize_question_public(row: PracticeQuestion) -> dict[str, Any]:
    """Pre-submission view strictly OMITTING correct_option_index and explanation."""
    return {
        "id": row.id,
        "topic_id": row.topic_id,
        "difficulty": row.difficulty,
        "language": row.language,
        "stem": row.stem,
        "options": list(row.options_json),
        "grounding_mode": row.grounding_mode,
        "source_reference": row.source_reference,
        "created_at": row.created_at,
    }


def list_practice_questions(
    db: Session, *, topic_id: uuid.UUID, user: User | None
) -> list[dict[str, Any]]:
    """Read-only question bank without revealing answer keys or explanations."""
    _topic, _unit, _subj, _sv, scope_owner_id = _resolve_scope_owner(
        db, topic_id=topic_id, user=user
    )
    rows = list(
        db.execute(
            select(PracticeQuestion)
            .where(
                PracticeQuestion.topic_id == topic_id,
                _scope_clause(PracticeQuestion.owner_user_id, scope_owner_id),
            )
            .order_by(desc(PracticeQuestion.created_at))
        )
        .scalars()
        .all()
    )
    return [_serialize_question_public(r) for r in rows]


def generate_practice_questions(
    db: Session,
    *,
    topic_id: uuid.UUID,
    user: User,
    count: int = 5,
    difficulty: str = "intermediate",
    language: str = "en",
) -> list[dict[str, Any]]:
    """Generate deduplicated topic-wise MCQs (never exposing answers pre-submission)."""
    topic, unit, subject, _sv, scope_owner_id = _resolve_scope_owner(
        db, topic_id=topic_id, user=user
    )
    context_block, grounding_mode, sources = _gather_grounding_context(
        db, topic=topic, unit=unit, subject=subject, user=user
    )

    existing_hashes = set(
        db.execute(
            select(PracticeQuestion.stem_hash).where(
                PracticeQuestion.topic_id == topic_id,
                _scope_clause(PracticeQuestion.owner_user_id, scope_owner_id),
            )
        )
        .scalars()
        .all()
    )

    lang_label = "English" if language == "en" else "Hindi (keeping technical terms clear)"
    system_prompt = (
        "You are an academic assessment designer. Create unambiguous multiple-choice questions "
        "with exactly 4 distinct options, 1 unambiguously correct answer (index 0..3), and a "
        "concise factual explanation. Never invent URLs or unprovided citations. Output strict "
        "JSON matching AIPracticeQuestionsOutput."
    )
    user_prompt = (
        f"Generate {count} distinct conceptual MCQs at difficulty='{difficulty}' in {lang_label}.\n"
        f"GROUNDING_MODE: {grounding_mode}\n"
        f"Avoid repeating already-existing questions (count={len(existing_hashes)}).\n\n"
        f"{context_block}\n"
        "Return strict JSON only."
    )

    output, meta = base_llm_client.generate_structured_json(
        db,
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        output_schema=AIPracticeQuestionsOutput,
        prompt_version=f"{PRACTICE_PROMPT_VERSION}_{len(existing_hashes)}",
        cache_ttl_hours=168,
    )
    model_name = str(meta.get("model") or "gemini")[:80]
    default_source = (
        str(sources[0].get("title"))[:200] if sources and sources[0].get("title") else None
    )

    created_rows: list[PracticeQuestion] = []
    for item in output.questions:
        cleaned_opts = [opt.strip() for opt in item.options if opt and opt.strip()]
        if len(cleaned_opts) != 4 or len({o.lower() for o in cleaned_opts}) != 4:
            continue
        stem = item.stem.strip()
        stem_hash = _hash_text(_normalize_stem(stem))
        if stem_hash in existing_hashes:
            continue
        existing_hashes.add(stem_hash)
        row = PracticeQuestion(
            topic_id=topic_id,
            owner_user_id=scope_owner_id,
            difficulty=difficulty,
            language=language,
            stem=stem,
            stem_hash=stem_hash,
            options_json=cleaned_opts,
            correct_option_index=item.correct_option_index,
            explanation=item.explanation.strip(),
            grounding_mode=grounding_mode,
            source_reference=item.source_reference.strip()
            if item.source_reference
            else default_source,
            model_name=model_name,
        )
        try:
            with db.begin_nested():
                db.add(row)
                db.flush()
            created_rows.append(row)
        except IntegrityError:
            # Concurrent duplicate stem inserted first; skip cleanly.
            continue

    db.commit()
    return [_serialize_question_public(r) for r in created_rows]


def _serialize_attempt(row: PracticeAttempt) -> dict[str, Any]:
    pct = round((row.score / row.total_questions) * 100.0, 1) if row.total_questions > 0 else 0.0
    return {
        "id": row.id,
        "topic_id": row.topic_id,
        "score": row.score,
        "total_questions": row.total_questions,
        "accuracy_percent": pct,
        "submitted_at": row.submitted_at,
        "answers": list(row.answers_json or []),
        "progress_modified": False,
        "progress_note": (
            "Quiz attempts are tracked separately and never automatically mark a syllabus "
            "topic as completed."
        ),
    }


def submit_practice_attempt(
    db: Session,
    *,
    topic_id: uuid.UUID,
    user: User,
    answers: list[dict[str, Any]],
) -> dict[str, Any]:
    """Grade MCQ attempt strictly server-side; NEVER mutates UserProgress or StudyPlanTask."""
    _topic, _unit, _subj, _sv, scope_owner_id = _resolve_scope_owner(
        db, topic_id=topic_id, user=user
    )
    if not answers:
        raise AppError(
            code="EMPTY_ATTEMPT",
            message="Provide at least one answer to submit a practice attempt.",
            status_code=400,
        )

    # Deduplicate submitted question IDs (last answer wins only if distinct check fails -> reject)
    q_ids = [a["question_id"] for a in answers]
    if len(set(q_ids)) != len(q_ids):
        raise AppError(
            code="DUPLICATE_QUESTION_ANSWER",
            message="Each question may only be answered once per attempt.",
            status_code=400,
        )

    q_rows = {
        q.id: q
        for q in db.execute(
            select(PracticeQuestion).where(
                PracticeQuestion.id.in_(q_ids),
                PracticeQuestion.topic_id == topic_id,
                _scope_clause(PracticeQuestion.owner_user_id, scope_owner_id),
            )
        )
        .scalars()
        .all()
    }
    if len(q_rows) != len(q_ids):
        raise AppError(
            code="INVALID_QUESTION_ID",
            message="One or more submitted questions do not belong to this accessible topic.",
            status_code=400,
        )

    graded: list[dict[str, Any]] = []
    score = 0
    for ans in answers:
        q = q_rows[ans["question_id"]]
        selected = int(ans["selected_option_index"])
        is_ok = selected == q.correct_option_index
        if is_ok:
            score += 1
        graded.append(
            {
                "question_id": str(q.id),
                "stem": q.stem,
                "options": list(q.options_json),
                "selected_option_index": selected,
                "correct_option_index": q.correct_option_index,
                "is_correct": is_ok,
                "explanation": q.explanation,
                "source_reference": q.source_reference,
            }
        )

    attempt = PracticeAttempt(
        user_id=user.id,
        topic_id=topic_id,
        score=score,
        total_questions=len(graded),
        answers_json=graded,
    )
    db.add(attempt)
    db.commit()
    db.refresh(attempt)
    return _serialize_attempt(attempt)


def list_practice_attempts(db: Session, *, topic_id: uuid.UUID, user: User) -> list[dict[str, Any]]:
    """Return ONLY the requesting user's own practice attempt history for a topic."""
    _resolve_scope_owner(db, topic_id=topic_id, user=user)
    rows = list(
        db.execute(
            select(PracticeAttempt)
            .where(
                PracticeAttempt.user_id == user.id,
                PracticeAttempt.topic_id == topic_id,
            )
            .order_by(desc(PracticeAttempt.submitted_at))
        )
        .scalars()
        .all()
    )
    return [_serialize_attempt(r) for r in rows]
