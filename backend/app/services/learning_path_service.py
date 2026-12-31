"""Phase C: Automated multi-subject resource discovery, ranking, mapping & supplementary engine.

Key invariants:
- Reuses Phase A schema (`user_selected_subjects`, `resource_generation_runs`,
  `resource_generation_subject_items`, `subject_playlist_candidates`,
  `topic_resource_recommendations`) and existing `coverage_evidence`, `resources`,
  `playlists`, `playlist_videos`, `background_jobs`, and `youtube_pool` quota.
- Primary playlists and recommendations are STRICTLY user-scoped
  (`(user_id, subject_id, preferred_language)`).
- Strict 4-state discovery model:
  - `not_searched`: discovery not completed (including quota/provider interruptions).
  - `candidate_found_unverified`: plausible match from metadata/chapters/title without Tier-1
    transcript or human verification.
  - `verified`: ONLY backed by an existing `coverage_evidence` row with Tier-1 compliant
    transcript evidence OR explicit human `confirmed`/`corrected` verification.
  - `no_reliable_resource_found`: ONLY after BOTH primary and supplementary discovery
    genuinely completed with zero reliable matches.
- Never fabricates video URLs, timestamps, transcripts, or coverage claims.
"""

from __future__ import annotations

import logging
import re
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.core.url_validator import validate_safe_external_url
from app.integrations import nptel_swayam_catalog, youtube_client
from app.models.academic import Semester, Subject, SyllabusVersion, Topic, Unit
from app.models.coverage import CoverageEvidence
from app.models.learning_path import (
    ResourceGenerationRun,
    ResourceGenerationSubjectItem,
    SubjectPlaylistCandidate,
    TopicResourceRecommendation,
    UserSelectedSubject,
)
from app.models.planner import UserProgress
from app.models.resource import Playlist, PlaylistVideo, Resource
from app.models.user import User
from app.services import (
    job_queue_service,
    link_checker_service,
    playlist_service,
    transcript_service,
)
from app.services.academic_service import _assert_can_view_syllabus_version
from app.services.ai import resource_discovery_service

logger = logging.getLogger(__name__)

_TOKEN_RE = re.compile(r"[\w\u0900-\u097F]+", re.UNICODE)
_STOPWORDS = frozenset(
    {
        "and",
        "the",
        "for",
        "with",
        "from",
        "into",
        "that",
        "this",
        "using",
        "based",
        "introduction",
        "intro",
        "basics",
        "basic",
        "overview",
        "unit",
        "chapter",
        "lecture",
        "part",
        "course",
        "syllabus",
        "study",
        "concepts",
        "concept",
        "fundamentals",
        "fundamental",
        "methods",
        "method",
        "types",
        "type",
        "its",
        "are",
        "their",
    }
)
_TIER1_EVIDENCE = frozenset({"tier1_transcript_verified", "tier1_transcript_unverified"})
_MAX_CANDIDATE_PLAYLISTS_TO_SYNC = 3
_MAX_SUPPLEMENTARY_YT_SEARCHES = 12
_WEAK_PRIMARY_SCORE_THRESHOLD = 0.40
_MIN_TOPIC_MATCH_SCORE = 0.25
_MAX_VIDEOS_PER_TOPIC = 3
_MAX_LINK_CHECK_BATCH = 50


def _tokenize(text: str | None) -> set[str]:
    if not text:
        return set()
    return {
        tok for tok in _TOKEN_RE.findall(text.lower()) if len(tok) > 1 and tok not in _STOPWORDS
    }


def _language_matches(resource_lang: str | None, preferred: str) -> bool:
    rl = (resource_lang or "en").lower()
    if preferred == "both":
        return rl in {"en", "hi", "hinglish"}
    if preferred == "hi":
        return rl in {"hi", "hinglish"}
    return rl == "en"


def _clickable_url(raw_url: str | None, timestamp_start_sec: int | None) -> str | None:
    if not raw_url:
        return None
    try:
        validate_safe_external_url(raw_url, allow_book_piracy_check=False)
    except AppError:
        return None
    if (
        timestamp_start_sec is not None
        and timestamp_start_sec > 0
        and "youtube.com/watch" in raw_url
    ):
        sep = "&" if "?" in raw_url else "?"
        return f"{raw_url}{sep}t={int(timestamp_start_sec)}s"
    return raw_url


def _is_verified_backing(ev: CoverageEvidence | None) -> bool:
    if ev is None:
        return False
    return ev.evidence_tier in _TIER1_EVIDENCE or ev.human_verification_status in {
        "confirmed",
        "corrected",
    }


def _best_verified_evidence(
    db: Session, *, topic_id: uuid.UUID, resource_ids: list[uuid.UUID]
) -> CoverageEvidence | None:
    """Return the strongest existing DB coverage_evidence row eligible for 'verified' status."""
    if not resource_ids:
        return None
    rows = list(
        db.execute(
            select(CoverageEvidence).where(
                CoverageEvidence.topic_id == topic_id,
                CoverageEvidence.is_current.is_(True),
                or_(
                    CoverageEvidence.resource_id.in_(resource_ids),
                    CoverageEvidence.video_resource_id.in_(resource_ids),
                ),
                or_(
                    CoverageEvidence.evidence_tier.in_(tuple(_TIER1_EVIDENCE)),
                    CoverageEvidence.human_verification_status.in_(("confirmed", "corrected")),
                ),
            )
        )
        .scalars()
        .all()
    )
    if not rows:
        return None
    # Prefer human-confirmed/corrected or fully_covered Tier-1 evidence
    rank = {"fully_covered": 3, "partially_covered": 2, "unknown_not_verified": 1, "missing": 0}
    rows.sort(
        key=lambda e: (
            1 if e.human_verification_status in {"confirmed", "corrected"} else 0,
            rank.get(e.effective_coverage_status, 0),
            float(e.ai_confidence_score),
        ),
        reverse=True,
    )
    best = rows[0]
    if best.effective_coverage_status not in {"fully_covered", "partially_covered"}:
        return None
    return best


def _get_accessible_syllabus_version(
    db: Session, *, version_id: uuid.UUID, user: User
) -> SyllabusVersion:
    sv = db.get(SyllabusVersion, version_id)
    if sv is None:
        raise AppError(code="NOT_FOUND", message="Syllabus version not found.", status_code=404)
    _assert_can_view_syllabus_version(sv, user)
    return sv


def _assert_subject_access(
    db: Session, *, subject_id: uuid.UUID, user: User
) -> tuple[Subject, Semester, SyllabusVersion]:
    subj = db.get(Subject, subject_id)
    if subj is None or subj.is_archived:
        raise AppError(code="NOT_FOUND", message="Subject not found.", status_code=404)
    sem = db.get(Semester, subj.semester_id)
    if sem is None or sem.is_archived:
        raise AppError(code="NOT_FOUND", message="Subject not found.", status_code=404)
    sv = db.get(SyllabusVersion, sem.syllabus_version_id)
    if sv is None:
        raise AppError(code="NOT_FOUND", message="Subject not found.", status_code=404)
    _assert_can_view_syllabus_version(sv, user)
    return subj, sem, sv


def _recompute_run_aggregates(db: Session, run_id: uuid.UUID) -> ResourceGenerationRun:
    """Derive parent run status and counters strictly from its independent child items."""
    run = db.get(ResourceGenerationRun, run_id)
    if run is None:
        raise AppError(code="NOT_FOUND", message="Generation run not found.", status_code=404)
    items = list(
        db.execute(
            select(ResourceGenerationSubjectItem).where(
                ResourceGenerationSubjectItem.run_id == run.id
            )
        )
        .scalars()
        .all()
    )
    run.total_subjects = len(items)
    run.completed_subjects = sum(1 for i in items if i.status == "completed")
    run.failed_subjects = sum(1 for i in items if i.status == "failed")
    run.quota_limited_subjects = sum(1 for i in items if i.status == "quota_limited")
    run.youtube_units_used = sum(int(i.youtube_units_used or 0) for i in items)

    statuses = {i.status for i in items}
    errors = [
        f"{i.error_code}: {i.error_message}"
        for i in items
        if i.error_code and i.error_message and i.status in {"failed", "quota_limited", "partial"}
    ]
    run.error_summary = "; ".join(errors[:5])[:1500] if errors else None

    if not items:
        run.status = "completed"
        run.completed_at = datetime.now(UTC)
    elif "running" in statuses:
        run.status = "running"
        run.completed_at = None
    elif "queued" in statuses:
        run.status = "running" if (statuses - {"queued"}) else "queued"
        run.completed_at = None
    else:
        run.completed_at = datetime.now(UTC)
        if statuses == {"completed"}:
            run.status = "completed"
        elif statuses == {"quota_limited"}:
            run.status = "quota_limited"
        elif statuses == {"failed"}:
            run.status = "failed"
        else:
            run.status = "partial"
    return run


# ---------- Orchestration APIs ----------
def start_generation_run(
    db: Session,
    *,
    user: User,
    syllabus_version_id: uuid.UUID,
    subject_ids: list[uuid.UUID] | None = None,
    preferred_language: str | None = None,
) -> dict[str, Any]:
    """Create or reuse an idempotent multi-subject generation run from persisted selections."""
    sv = _get_accessible_syllabus_version(db, version_id=syllabus_version_id, user=user)
    effective_lang = preferred_language or user.preferred_language or "en"
    if effective_lang not in {"en", "hi", "both"}:
        raise AppError(
            code="INVALID_LANGUAGE",
            message="preferred_language must be 'en', 'hi', or 'both'.",
            status_code=400,
        )

    persisted_rows = list(
        db.execute(
            select(UserSelectedSubject)
            .join(Subject, Subject.id == UserSelectedSubject.subject_id)
            .join(Semester, Semester.id == Subject.semester_id)
            .where(
                UserSelectedSubject.user_id == user.id,
                UserSelectedSubject.syllabus_version_id == sv.id,
                Semester.syllabus_version_id == sv.id,
                Semester.is_archived.is_(False),
                Subject.is_archived.is_(False),
            )
            .order_by(UserSelectedSubject.priority_order.asc())
        )
        .scalars()
        .all()
    )
    persisted_ids = [r.subject_id for r in persisted_rows]
    persisted_set = set(persisted_ids)

    if not persisted_ids:
        raise AppError(
            code="NO_SELECTED_SUBJECTS",
            message="Select and confirm at least one subject before generating resources.",
            status_code=400,
        )

    if subject_ids is not None:
        deduped_req = list(dict.fromkeys(subject_ids))
        if not deduped_req:
            raise AppError(
                code="NO_SELECTED_SUBJECTS",
                message="Provide at least one selected subject to generate resources.",
                status_code=400,
            )
        unselected = [str(sid) for sid in deduped_req if sid not in persisted_set]
        if unselected:
            raise AppError(
                code="SUBJECT_NOT_SELECTED",
                message=(
                    "Requested subjects must match your persisted subject selections "
                    "for this syllabus version."
                ),
                status_code=400,
                details={"unselected_subject_ids": unselected},
            )
        target_subject_ids = deduped_req
    else:
        target_subject_ids = persisted_ids

    target_set = set(target_subject_ids)

    # Idempotency: reuse identical active run for same (user, syllabus_version, language, subjects)
    active_runs = list(
        db.execute(
            select(ResourceGenerationRun)
            .where(
                ResourceGenerationRun.user_id == user.id,
                ResourceGenerationRun.syllabus_version_id == sv.id,
                ResourceGenerationRun.preferred_language == effective_lang,
                ResourceGenerationRun.status.in_(("queued", "running")),
            )
            .order_by(ResourceGenerationRun.created_at.desc())
        )
        .scalars()
        .all()
    )
    for existing_run in active_runs:
        existing_subject_ids = {
            r[0]
            for r in db.execute(
                select(ResourceGenerationSubjectItem.subject_id).where(
                    ResourceGenerationSubjectItem.run_id == existing_run.id
                )
            ).all()
        }
        if existing_subject_ids == target_set:
            return serialize_generation_run(db, user=user, run_id=existing_run.id, reused=True)

    # Persist language preference if caller explicitly passed one
    if preferred_language is not None and user.preferred_language != effective_lang:
        user.preferred_language = effective_lang

    now = datetime.now(UTC)
    run = ResourceGenerationRun(
        user_id=user.id,
        syllabus_version_id=sv.id,
        preferred_language=effective_lang,
        status="queued",
        total_subjects=len(target_subject_ids),
        started_at=now,
    )
    db.add(run)
    db.flush()

    created_items: list[ResourceGenerationSubjectItem] = []
    for sid in target_subject_ids:
        item = ResourceGenerationSubjectItem(
            run_id=run.id,
            subject_id=sid,
            status="queued",
            stage="queued",
            started_at=now,
        )
        db.add(item)
        created_items.append(item)
    db.commit()

    # Enqueue independent per-subject jobs safely so a single failure never loses other items
    for item in created_items:
        dedup_val = f"{user.id}:{sv.id}:{item.subject_id}:{effective_lang}"
        try:
            sp = db.begin_nested()
            job, _ = job_queue_service.enqueue_job(
                db,
                job_type="generate_subject_resources",
                payload={
                    "run_id": str(run.id),
                    "item_id": str(item.id),
                    "user_id": str(user.id),
                    "syllabus_version_id": str(sv.id),
                    "subject_id": str(item.subject_id),
                    "preferred_language": effective_lang,
                    "dedup_scope": dedup_val,
                },
                requested_by_user_id=user.id,
                dedup_key="dedup_scope",
                dedup_value=dedup_val,
            )
            item.background_job_id = job.id
            sp.commit()
        except Exception as exc:  # noqa: BLE001
            sp.rollback()
            item.status = "failed"
            item.stage = "interrupted"
            item.error_code = "ENQUEUE_FAILED"
            item.error_message = f"Could not enqueue discovery job ({type(exc).__name__})."
            item.completed_at = datetime.now(UTC)
            logger.error(
                "Failed to enqueue subject generation job",
                extra={
                    "extra_data": {
                        "run_id": str(run.id),
                        "subject_id": str(item.subject_id),
                        "error_type": type(exc).__name__,
                    }
                },
            )
    _recompute_run_aggregates(db, run.id)
    db.commit()
    return serialize_generation_run(db, user=user, run_id=run.id, reused=False)


def retry_subject_item(
    db: Session,
    *,
    user: User,
    run_id: uuid.UUID,
    subject_id: uuid.UUID,
) -> dict[str, Any]:
    """Safely re-enqueue a failed, quota_limited, or partial subject item."""
    run = db.get(ResourceGenerationRun, run_id)
    if run is None or (user.role != "admin" and run.user_id != user.id):
        raise AppError(code="NOT_FOUND", message="Generation run not found.", status_code=404)

    item = db.execute(
        select(ResourceGenerationSubjectItem).where(
            ResourceGenerationSubjectItem.run_id == run.id,
            ResourceGenerationSubjectItem.subject_id == subject_id,
        )
    ).scalar_one_or_none()
    if item is None:
        raise AppError(code="NOT_FOUND", message="Subject run item not found.", status_code=404)
    if item.status not in {"failed", "quota_limited", "partial"}:
        raise AppError(
            code="ITEM_NOT_RETRYABLE",
            message=f"Cannot retry subject item in status '{item.status}'.",
            status_code=409,
        )

    dedup_val = (
        f"{run.user_id}:{run.syllabus_version_id}:{item.subject_id}:{run.preferred_language}"
    )
    job, _ = job_queue_service.enqueue_job(
        db,
        job_type="generate_subject_resources",
        payload={
            "run_id": str(run.id),
            "item_id": str(item.id),
            "user_id": str(run.user_id),
            "syllabus_version_id": str(run.syllabus_version_id),
            "subject_id": str(item.subject_id),
            "preferred_language": run.preferred_language,
            "dedup_scope": dedup_val,
        },
        requested_by_user_id=user.id,
        dedup_key="dedup_scope",
        dedup_value=dedup_val,
    )
    item.background_job_id = job.id
    item.status = "queued"
    item.stage = "queued"
    item.error_code = None
    item.error_message = None
    item.completed_at = None
    _recompute_run_aggregates(db, run.id)
    db.commit()
    return serialize_generation_run(db, user=user, run_id=run.id, reused=False)


# ---------- Stage A: Topic Preparation ----------
def _prepare_subject_topics(
    db: Session, *, subject: Subject
) -> tuple[list[Unit], list[dict[str, Any]]]:
    """Load units and topics strictly in academic order without merging distinct topics."""
    units = list(
        db.execute(
            select(Unit)
            .where(Unit.subject_id == subject.id, Unit.is_archived.is_(False))
            .order_by(Unit.display_order.asc(), Unit.unit_number.asc())
        )
        .scalars()
        .all()
    )
    prepared: list[dict[str, Any]] = []
    for unit in units:
        topics = list(
            db.execute(
                select(Topic)
                .where(Topic.unit_id == unit.id, Topic.is_archived.is_(False))
                .order_by(Topic.display_order.asc(), Topic.title.asc())
            )
            .scalars()
            .all()
        )
        for topic in topics:
            keywords = [str(k) for k in (topic.keywords_json or []) if str(k).strip()]
            tokens = _tokenize(topic.title) | _tokenize(" ".join(keywords))
            prepared.append(
                {
                    "unit": unit,
                    "topic": topic,
                    "tokens": tokens,
                    "title_tokens": _tokenize(topic.title),
                    "search_query": f"{topic.title} {subject.title}",
                }
            )
    return units, prepared


# ---------- Stage B: YouTube Candidate Discovery ----------
def _build_playlist_queries(subject: Subject, preferred_language: str) -> list[tuple[str, str]]:
    base = subject.title.strip()
    if preferred_language == "hi":
        return [
            (f"{base} full course playlist hindi", "hi"),
            (f"{base} complete lectures", "hi"),
        ]
    if preferred_language == "both":
        return [
            (f"{base} full course playlist", "en"),
            (f"{base} full course playlist hindi", "hi"),
        ]
    return [(f"{base} full course playlist", "en")]


def _discover_playlist_candidates(
    db: Session,
    *,
    actor: User,
    subject: Subject,
    preferred_language: str,
) -> tuple[list[Resource], str | None, str | None]:
    """DB-first + quota-aware YouTube playlist discovery.

    Returns (playlist_resources, error_code_if_degraded, error_message_if_degraded).
    """
    candidates_by_id: dict[uuid.UUID, Resource] = {}

    # 1. Existing DB playlists matching subject title/code (zero quota)
    title_tokens = list(_tokenize(subject.title))
    filters = [Resource.title.ilike(f"%{subject.title.strip()}%")]
    if subject.code.strip():
        filters.append(Resource.title.ilike(f"%{subject.code.strip()}%"))
    for tok in title_tokens[:3]:
        if len(tok) >= 4:
            filters.append(Resource.title.ilike(f"%{tok}%"))

    db_playlists = list(
        db.execute(
            select(Resource)
            .where(
                Resource.is_active.is_(True),
                Resource.resource_type == "youtube_playlist",
                or_(*filters),
            )
            .limit(12)
        )
        .scalars()
        .all()
    )
    for res in db_playlists:
        candidates_by_id[res.id] = res

    # 2. Quota-aware YouTube Data API v3 playlist searches
    degraded_code: str | None = None
    degraded_msg: str | None = None
    queries = _build_playlist_queries(subject, preferred_language)
    for q_text, q_lang in queries:
        try:
            items = youtube_client.search_resources(
                db,
                query=q_text,
                resource_kind="playlist",
                language=q_lang,
                max_results=6,
            )
            for raw in items:
                res = resource_discovery_service._upsert_youtube_playlist(  # noqa: SLF001
                    db,
                    search_item=raw,
                    fallback_lang=q_lang,
                    created_by=actor.id,
                )
                if res is not None:
                    candidates_by_id[res.id] = res
            db.commit()
        except AppError as exc:
            degraded_code = exc.code
            degraded_msg = exc.message
            if exc.code in {"YOUTUBE_NOT_CONFIGURED", "PROVIDER_QUOTA_EXCEEDED"}:
                break

    return list(candidates_by_id.values()), degraded_code, degraded_msg


# ---------- Stage C: Matching & Transparent Candidate Ranking ----------
def _match_topic_against_video(
    topic_entry: dict[str, Any],
    video: Resource,
    chapters: list[dict[str, Any]],
    *,
    db: Session,
) -> dict[str, Any] | None:
    """Match a single topic against a video using evidence hierarchy (never invents timestamps)."""
    topic: Topic = topic_entry["topic"]
    topic_tokens: set[str] = topic_entry["tokens"]
    title_tokens: set[str] = topic_entry["title_tokens"] or topic_tokens
    if not topic_tokens:
        return None

    # First check if a Tier-1 / human-verified coverage_evidence row already exists
    verified_ev = _best_verified_evidence(db, topic_id=topic.id, resource_ids=[video.id])
    if verified_ev is not None:
        return {
            "video": video,
            "discovery_status": "verified",
            "coverage_evidence": verified_ev,
            "timestamp_start_sec": verified_ev.timestamp_start_sec,
            "match_score": float(verified_ev.ai_confidence_score),
            "match_reason": (
                f"Backed by {verified_ev.evidence_tier}"
                + (
                    f" (human: {verified_ev.human_verification_status})"
                    if verified_ev.human_verification_status != "unverified"
                    else ""
                )
            ),
        }

    # Next check official description chapters for a supported timestamp
    best_chapter: dict[str, Any] | None = None
    best_chapter_score = 0.0
    for ch in chapters:
        ch_tokens = _tokenize(ch.get("text"))
        if not ch_tokens:
            continue
        overlap = len(title_tokens & ch_tokens) / max(1, len(title_tokens))
        if overlap > best_chapter_score:
            best_chapter_score = overlap
            best_chapter = ch

    if best_chapter is not None and best_chapter_score >= 0.45:
        return {
            "video": video,
            "discovery_status": "candidate_found_unverified",
            "coverage_evidence": None,
            "timestamp_start_sec": int(best_chapter["start_sec"]),
            "match_score": round(min(0.95, 0.55 + 0.4 * best_chapter_score), 3),
            "match_reason": (
                f"Description chapter match: '{best_chapter['text'][:100]}' "
                "(unverified: no Tier-1 transcript or human review yet)."
            ),
        }

    # Metadata/title/description lexical match (NEVER marks verified, NO invented timestamps)
    v_title_tokens = _tokenize(video.title)
    v_desc_tokens = _tokenize(video.description)
    t_overlap = len(title_tokens & v_title_tokens) / max(1, len(title_tokens))
    d_overlap = len(topic_tokens & v_desc_tokens) / max(1, len(topic_tokens))
    score = round(min(1.0, (0.72 * t_overlap) + (0.28 * d_overlap)), 3)

    if score >= _MIN_TOPIC_MATCH_SCORE:
        matched_words = sorted((title_tokens & v_title_tokens) | (topic_tokens & v_desc_tokens))
        return {
            "video": video,
            "discovery_status": "candidate_found_unverified",
            "coverage_evidence": None,
            "timestamp_start_sec": None,
            "match_score": score,
            "match_reason": (
                f"Title/description match on [{', '.join(matched_words[:6])}] "
                "(unverified: metadata only)."
            ),
        }
    return None


def _score_playlist_candidate(
    db: Session,
    *,
    subject: Subject,
    playlist_res: Resource,
    playlist: Playlist | None,
    units: list[Unit],
    prepared_topics: list[dict[str, Any]],
    preferred_language: str,
) -> dict[str, Any]:
    """Compute transparent, interpretable 0–100 playlist ranking score."""
    subj_tokens = _tokenize(f"{subject.code} {subject.title}")
    pl_tokens = _tokenize(f"{playlist_res.title} {playlist_res.description or ''}")
    subj_overlap = len(subj_tokens & pl_tokens) / max(1, len(subj_tokens)) if subj_tokens else 0.0
    subject_pts = round(25.0 * min(1.0, subj_overlap), 2)

    pvs = []
    if playlist is not None:
        pvs = list(
            db.execute(
                select(Resource)
                .join(PlaylistVideo, PlaylistVideo.video_resource_id == Resource.id)
                .where(PlaylistVideo.playlist_id == playlist.id, Resource.is_active.is_(True))
                .order_by(PlaylistVideo.position.asc())
            )
            .scalars()
            .all()
        )

    chapters_by_vid = {
        v.id: transcript_service.parse_description_chapters(v.description) for v in pvs
    }
    verified_topic_ids: set[uuid.UUID] = set()
    candidate_topic_ids: set[uuid.UUID] = set()
    covered_unit_ids: set[uuid.UUID] = set()
    topic_matches: dict[uuid.UUID, list[dict[str, Any]]] = {}

    for entry in prepared_topics:
        tid = entry["topic"].id
        matches: list[dict[str, Any]] = []
        for video in pvs:
            m = _match_topic_against_video(entry, video, chapters_by_vid[video.id], db=db)
            if m is not None:
                matches.append(m)
        if matches:
            matches.sort(
                key=lambda x: (
                    1 if x["discovery_status"] == "verified" else 0,
                    1 if x["timestamp_start_sec"] is not None else 0,
                    x["match_score"],
                ),
                reverse=True,
            )
            topic_matches[tid] = matches[:_MAX_VIDEOS_PER_TOPIC]
            covered_unit_ids.add(entry["unit"].id)
            if any(m["discovery_status"] == "verified" for m in matches):
                verified_topic_ids.add(tid)
            else:
                candidate_topic_ids.add(tid)

    total_topics = len(prepared_topics)
    matched_topics = len(verified_topic_ids) + len(candidate_topic_ids)
    # Verified topics carry full weight; unverified metadata matches carry partial weight
    weighted_overlap = (
        (len(verified_topic_ids) + (0.75 * len(candidate_topic_ids))) / max(1, total_topics)
        if total_topics > 0
        else 0.0
    )
    topic_pts = round(35.0 * min(1.0, weighted_overlap), 2)

    unit_pts = round(15.0 * (len(covered_unit_ids) / max(1, len(units))), 2) if units else 0.0
    lang_match = _language_matches(playlist_res.language, preferred_language)
    lang_pts = 15.0 if lang_match else 0.0

    vid_count = playlist.video_count if playlist is not None else len(pvs)
    is_unavailable = playlist_res.availability_status == "unavailable"
    completeness_pts = 0.0 if is_unavailable else round(min(10.0, (vid_count / 10.0) * 10.0), 2)

    total_score = round(
        min(100.0, subject_pts + topic_pts + unit_pts + lang_pts + completeness_pts), 2
    )
    reason = (
        f"Score {total_score:.1f}/100 "
        f"(subject {subject_pts:.1f}/25, topics {topic_pts:.1f}/35 "
        f"[{len(verified_topic_ids)} verified, "
        f"{len(candidate_topic_ids)} unverified/{total_topics}], "
        f"units {unit_pts:.1f}/15 [{len(covered_unit_ids)}/{len(units)}], "
        f"language {lang_pts:.0f}/15, completeness {completeness_pts:.1f}/10). "
        "Note: metadata similarity does not prove verified topic coverage."
    )
    return {
        "playlist_resource": playlist_res,
        "playlist": playlist,
        "videos": pvs,
        "topic_matches": topic_matches,
        "verified_topic_count": len(verified_topic_ids),
        "candidate_topic_count": len(candidate_topic_ids),
        "matched_topic_count": matched_topics,
        "total_topics": total_topics,
        "coverage_score": Decimal(f"{total_score:.2f}"),
        "language_match": lang_match,
        "selection_reason": reason,
    }


def _persist_candidates(
    db: Session,
    *,
    user_id: uuid.UUID,
    syllabus_version_id: uuid.UUID,
    subject_id: uuid.UUID,
    preferred_language: str,
    run_id: uuid.UUID,
    ranked: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """Upsert user-scoped candidates & atomically update primary flag."""
    if not ranked:
        return None

    # Clear existing primary flag in this exact user-scoped context BEFORE setting new primary
    db.execute(
        update(SubjectPlaylistCandidate)
        .where(
            SubjectPlaylistCandidate.user_id == user_id,
            SubjectPlaylistCandidate.subject_id == subject_id,
            SubjectPlaylistCandidate.preferred_language == preferred_language,
            SubjectPlaylistCandidate.is_primary.is_(True),
        )
        .values(is_primary=False)
    )
    db.flush()

    now = datetime.now(UTC)
    for pos, cand in enumerate(ranked, start=1):
        pl_res: Resource = cand["playlist_resource"]
        existing = db.execute(
            select(SubjectPlaylistCandidate).where(
                SubjectPlaylistCandidate.user_id == user_id,
                SubjectPlaylistCandidate.subject_id == subject_id,
                SubjectPlaylistCandidate.preferred_language == preferred_language,
                SubjectPlaylistCandidate.playlist_resource_id == pl_res.id,
            )
        ).scalar_one_or_none()
        is_primary = pos == 1
        if existing is not None:
            existing.syllabus_version_id = syllabus_version_id
            existing.generation_run_id = run_id
            existing.is_primary = is_primary
            existing.rank_position = pos
            existing.verified_topic_count = cand["verified_topic_count"]
            existing.candidate_topic_count = cand["candidate_topic_count"]
            existing.total_topics = cand["total_topics"]
            existing.coverage_score = cand["coverage_score"]
            existing.language_match = cand["language_match"]
            existing.selection_reason = cand["selection_reason"]
            existing.evaluated_at = now
        else:
            db.add(
                SubjectPlaylistCandidate(
                    user_id=user_id,
                    syllabus_version_id=syllabus_version_id,
                    subject_id=subject_id,
                    preferred_language=preferred_language,
                    generation_run_id=run_id,
                    playlist_resource_id=pl_res.id,
                    is_primary=is_primary,
                    rank_position=pos,
                    verified_topic_count=cand["verified_topic_count"],
                    candidate_topic_count=cand["candidate_topic_count"],
                    total_topics=cand["total_topics"],
                    coverage_score=cand["coverage_score"],
                    language_match=cand["language_match"],
                    selection_reason=cand["selection_reason"],
                    evaluated_at=now,
                )
            )
    db.flush()
    return ranked[0]


# ---------- Stage E: Primary Playlist Worker Handler ----------
def execute_generate_subject_resources(db: Session, *, payload: dict[str, Any]) -> None:
    """Worker handler for `generate_subject_resources` (Stages A–E + enqueues Stage F)."""
    run_id = uuid.UUID(str(payload["run_id"]))
    item_id = uuid.UUID(str(payload["item_id"]))
    user_id = uuid.UUID(str(payload["user_id"]))
    sv_id = uuid.UUID(str(payload["syllabus_version_id"]))
    subject_id = uuid.UUID(str(payload["subject_id"]))
    preferred_language = str(payload.get("preferred_language") or "en")

    item = db.get(ResourceGenerationSubjectItem, item_id)
    run = db.get(ResourceGenerationRun, run_id)
    actor = db.get(User, user_id)
    subject = db.get(Subject, subject_id)
    if item is None or run is None or actor is None or subject is None:
        raise AppError(
            code="INVALID_JOB_PAYLOAD", message="Generation context missing.", status_code=400
        )

    quota_before = int(youtube_client.get_youtube_quota_snapshot(db)["units_used"])
    now = datetime.now(UTC)
    item.status = "running"
    item.stage = "discovering_playlists"
    item.error_code = None
    item.error_message = None
    item.started_at = item.started_at or now
    run.status = "running"
    db.commit()

    def _finish_quota_delta() -> None:
        quota_after = int(youtube_client.get_youtube_quota_snapshot(db)["units_used"])
        item.youtube_units_used = max(0, quota_after - quota_before)
        _recompute_run_aggregates(db, run.id)

    try:
        # Stage A: Prepare topics in strict academic order
        units, prepared_topics = _prepare_subject_topics(db, subject=subject)
        if not prepared_topics:
            item.status = "completed"
            item.stage = "completed"
            item.completed_at = datetime.now(UTC)
            _finish_quota_delta()
            db.commit()
            return

        # Stage B: Discover candidate playlists (DB-first + quota-aware YouTube API)
        candidates, degraded_code, degraded_msg = _discover_playlist_candidates(
            db, actor=actor, subject=subject, preferred_language=preferred_language
        )

        # Preliminary ordering before syncing to spend read units on the strongest candidates
        subj_tokens = _tokenize(f"{subject.code} {subject.title}")
        candidates.sort(
            key=lambda r: (
                1 if _language_matches(r.language, preferred_language) else 0,
                len(subj_tokens & _tokenize(f"{r.title} {r.description or ''}")),
            ),
            reverse=True,
        )

        # Stage C: Sync items for top candidate playlists (graceful on private/deleted playlists)
        item.stage = "syncing_videos"
        db.commit()
        synced_count = 0
        for pl_res in candidates[:_MAX_CANDIDATE_PLAYLISTS_TO_SYNC]:
            pl_row = db.execute(
                select(Playlist).where(Playlist.resource_id == pl_res.id)
            ).scalar_one_or_none()
            if pl_row is not None and pl_row.sync_status == "synced" and pl_row.video_count > 0:
                synced_count += 1
                continue
            try:
                playlist_service.sync_playlist_from_youtube(
                    db,
                    actor=actor,
                    playlist_resource_id=pl_res.id,
                    max_pages=2,
                )
                synced_count += 1
            except AppError as exc:
                if exc.code in {"YOUTUBE_NOT_CONFIGURED", "PROVIDER_QUOTA_EXCEEDED"}:
                    degraded_code = degraded_code or exc.code
                    degraded_msg = degraded_msg or exc.message
                    break
                logger.warning(
                    "Skipping playlist sync failure",
                    extra={
                        "extra_data": {
                            "playlist_resource_id": str(pl_res.id),
                            "error_code": exc.code,
                        }
                    },
                )

        # Rank all candidates transparently
        ranked: list[dict[str, Any]] = []
        for pl_res in candidates:
            pl_row = db.execute(
                select(Playlist).where(Playlist.resource_id == pl_res.id)
            ).scalar_one_or_none()
            ranked.append(
                _score_playlist_candidate(
                    db,
                    subject=subject,
                    playlist_res=pl_res,
                    playlist=pl_row,
                    units=units,
                    prepared_topics=prepared_topics,
                    preferred_language=preferred_language,
                )
            )
        ranked.sort(
            key=lambda c: (
                float(c["coverage_score"]),
                c["verified_topic_count"],
                c["matched_topic_count"],
                1 if c["language_match"] else 0,
            ),
            reverse=True,
        )

        # Stage D: No candidates AND blocked by quota/unconfigured -> honest failure
        if not ranked and degraded_code:
            item.status = (
                "quota_limited" if degraded_code == "PROVIDER_QUOTA_EXCEEDED" else "failed"
            )
            item.stage = "interrupted"
            item.error_code = degraded_code
            item.error_message = degraded_msg
            item.completed_at = datetime.now(UTC)
            _finish_quota_delta()
            db.commit()
            return

        item.stage = "mapping_topics"
        db.commit()
        primary = _persist_candidates(
            db,
            user_id=user_id,
            syllabus_version_id=sv_id,
            subject_id=subject_id,
            preferred_language=preferred_language,
            run_id=run_id,
            ranked=ranked,
        )
        item.primary_playlist_resource_id = (
            primary["playlist_resource"].id if primary is not None else None
        )

        # Stage E: Persist video-level mappings for this generation_run_id
        uncovered_topic_ids: list[str] = []
        mapped_resource_ids: set[uuid.UUID] = set()
        now_map = datetime.now(UTC)

        # Clear any partial rows from a retried attempt of THIS SAME run only (preserves history!)
        db.query(TopicResourceRecommendation).filter(
            TopicResourceRecommendation.user_id == user_id,
            TopicResourceRecommendation.subject_id == subject_id,
            TopicResourceRecommendation.preferred_language == preferred_language,
            TopicResourceRecommendation.generation_run_id == run_id,
            TopicResourceRecommendation.role == "primary",
        ).delete(synchronize_session=False)

        if primary is not None:
            pl_res_id = primary["playlist_resource"].id
            mapped_resource_ids.add(pl_res_id)
            topic_matches: dict[uuid.UUID, list[dict[str, Any]]] = primary["topic_matches"]
            for entry in prepared_topics:
                tid = entry["topic"].id
                matches = topic_matches.get(tid) or []
                if not matches:
                    uncovered_topic_ids.append(str(tid))
                    continue
                # Trigger supplementary search when primary only has weak unverified matches
                has_strong_primary = any(
                    m["discovery_status"] == "verified"
                    or float(m["match_score"]) >= _WEAK_PRIMARY_SCORE_THRESHOLD
                    for m in matches
                )
                if not has_strong_primary:
                    uncovered_topic_ids.append(str(tid))
                for idx, m in enumerate(matches):
                    vid_res: Resource = m["video"]
                    mapped_resource_ids.add(vid_res.id)
                    ev: CoverageEvidence | None = m["coverage_evidence"]
                    status = m["discovery_status"]
                    if status == "verified" and not _is_verified_backing(ev):
                        status = "candidate_found_unverified"
                        ev = None
                    db.add(
                        TopicResourceRecommendation(
                            user_id=user_id,
                            syllabus_version_id=sv_id,
                            subject_id=subject_id,
                            topic_id=tid,
                            preferred_language=preferred_language,
                            generation_run_id=run_id,
                            role="primary",
                            discovery_status=status,
                            resource_id=pl_res_id,
                            video_resource_id=vid_res.id,
                            coverage_evidence_id=ev.id if ev is not None else None,
                            timestamp_start_sec=m["timestamp_start_sec"],
                            match_score=Decimal(
                                f"{min(1.0, max(0.0, float(m['match_score']))):.3f}"
                            ),
                            match_reason=m["match_reason"],
                            search_attempted_at=now_map,
                            rank_order=idx,
                        )
                    )
        else:
            uncovered_topic_ids = [str(e["topic"].id) for e in prepared_topics]

        # Non-fatal link availability check on newly mapped primary resources
        if mapped_resource_ids:
            try:
                link_checker_service.check_resources_batch(
                    db, resource_ids=list(mapped_resource_ids)[:_MAX_LINK_CHECK_BATCH]
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "Non-fatal link check skipped",
                    extra={"extra_data": {"error_type": type(exc).__name__}},
                )

        # Stage F: Enqueue supplementary discovery for uncovered topics
        if uncovered_topic_ids:
            supp_dedup = f"supp:{run_id}:{subject_id}"
            supp_job, _ = job_queue_service.enqueue_job(
                db,
                job_type="discover_supplementary_resources",
                payload={
                    "run_id": str(run_id),
                    "item_id": str(item.id),
                    "user_id": str(user_id),
                    "syllabus_version_id": str(sv_id),
                    "subject_id": str(subject_id),
                    "preferred_language": preferred_language,
                    "primary_playlist_resource_id": (
                        str(item.primary_playlist_resource_id)
                        if item.primary_playlist_resource_id
                        else None
                    ),
                    "uncovered_topic_ids": uncovered_topic_ids,
                    "primary_degraded_code": degraded_code,
                    "primary_degraded_msg": degraded_msg,
                    "dedup_scope": supp_dedup,
                },
                requested_by_user_id=user_id,
                dedup_key="dedup_scope",
                dedup_value=supp_dedup,
            )
            item.background_job_id = supp_job.id
            item.stage = "discovering_supplementary"
            item.status = "running"
            item.error_code = degraded_code
            item.error_message = degraded_msg
        else:
            item.stage = "completed"
            item.status = "partial" if degraded_code else "completed"
            item.error_code = degraded_code
            item.error_message = degraded_msg
            item.completed_at = datetime.now(UTC)

        _finish_quota_delta()
        db.commit()
    except Exception as exc:
        item.status = (
            "quota_limited"
            if isinstance(exc, AppError) and exc.code == "PROVIDER_QUOTA_EXCEEDED"
            else "failed"
        )
        item.stage = "interrupted"
        item.error_code = exc.code if isinstance(exc, AppError) else type(exc).__name__
        item.error_message = (
            exc.message if isinstance(exc, AppError) else "Resource generation failed unexpectedly."
        )
        item.completed_at = datetime.now(UTC)
        _finish_quota_delta()
        db.commit()
        raise


# ---------- Stage F: Supplementary Resource Discovery Handler ----------
def execute_discover_supplementary_resources(db: Session, *, payload: dict[str, Any]) -> None:
    """Worker handler for `discover_supplementary_resources` (fills uncovered syllabus gaps)."""
    run_id = uuid.UUID(str(payload["run_id"]))
    item_id = uuid.UUID(str(payload["item_id"]))
    user_id = uuid.UUID(str(payload["user_id"]))
    sv_id = uuid.UUID(str(payload["syllabus_version_id"]))
    subject_id = uuid.UUID(str(payload["subject_id"]))
    preferred_language = str(payload.get("preferred_language") or "en")
    primary_pid_raw = payload.get("primary_playlist_resource_id")
    primary_pid = uuid.UUID(str(primary_pid_raw)) if primary_pid_raw else None
    uncovered_ids = [uuid.UUID(str(tid)) for tid in (payload.get("uncovered_topic_ids") or [])]
    degraded_code: str | None = payload.get("primary_degraded_code")
    degraded_msg: str | None = payload.get("primary_degraded_msg")

    item = db.get(ResourceGenerationSubjectItem, item_id)
    run = db.get(ResourceGenerationRun, run_id)
    actor = db.get(User, user_id)
    subject = db.get(Subject, subject_id)
    if item is None or run is None or actor is None or subject is None:
        raise AppError(
            code="INVALID_JOB_PAYLOAD", message="Supplementary context missing.", status_code=400
        )

    quota_before = int(youtube_client.get_youtube_quota_snapshot(db)["units_used"])
    item.stage = "discovering_supplementary"
    item.status = "running"
    db.commit()

    # Exclude primary playlist AND videos already in primary playlist
    excluded_resource_ids: set[uuid.UUID] = set()
    if primary_pid is not None:
        excluded_resource_ids.add(primary_pid)
        pl = db.execute(
            select(Playlist).where(Playlist.resource_id == primary_pid)
        ).scalar_one_or_none()
        if pl is not None:
            excluded_resource_ids.update(
                db.execute(
                    select(PlaylistVideo.video_resource_id).where(
                        PlaylistVideo.playlist_id == pl.id
                    )
                )
                .scalars()
                .all()
            )

    # Clear partial supplementary rows from retry of THIS SAME run only
    db.query(TopicResourceRecommendation).filter(
        TopicResourceRecommendation.user_id == user_id,
        TopicResourceRecommendation.subject_id == subject_id,
        TopicResourceRecommendation.preferred_language == preferred_language,
        TopicResourceRecommendation.generation_run_id == run_id,
        TopicResourceRecommendation.role == "supplementary",
    ).delete(synchronize_session=False)

    yt_searches_used = 0
    interrupted_code = degraded_code
    interrupted_msg = degraded_msg
    checked_resources: set[uuid.UUID] = set()
    quota_exhausted = False
    now_search = datetime.now(UTC)

    for tid in uncovered_ids:
        topic = db.get(Topic, tid)
        if topic is None or topic.is_archived:
            continue
        topic_tokens = _tokenize(topic.title) | _tokenize(
            " ".join(str(k) for k in (topic.keywords_json or []))
        )
        found_for_topic: dict[uuid.UUID, dict[str, Any]] = {}
        topic_search_completed = True

        # 1. Curated DB resources (NPTEL, SWAYAM, YouTube videos/playlists — zero quota)
        db_filters = [Resource.title.ilike(f"%{topic.title.strip()}%")]
        for tok in sorted(topic_tokens, key=len, reverse=True)[:2]:
            if len(tok) >= 4:
                db_filters.append(Resource.title.ilike(f"%{tok}%"))

        db_matches = list(
            db.execute(
                select(Resource)
                .where(
                    Resource.is_active.is_(True),
                    Resource.resource_type.in_(
                        ("youtube_video", "youtube_playlist", "nptel_course", "swayam_course")
                    ),
                    or_(*db_filters),
                )
                .limit(15)
            )
            .scalars()
            .all()
        )
        for res in db_matches:
            if res.id in excluded_resource_ids:
                continue
            r_tokens = _tokenize(f"{res.title} {res.description or ''}")
            overlap = len(topic_tokens & r_tokens) / max(1, len(topic_tokens))
            if overlap < _MIN_TOPIC_MATCH_SCORE:
                continue
            ev = _best_verified_evidence(db, topic_id=topic.id, resource_ids=[res.id])
            if ev is not None:
                found_for_topic[res.id] = {
                    "resource": res,
                    "status": "verified",
                    "ev": ev,
                    "score": float(ev.ai_confidence_score),
                    "reason": (
                        f"Supplementary {res.external_provider} resource backed by "
                        f"{ev.evidence_tier}."
                    ),
                }
            else:
                found_for_topic[res.id] = {
                    "resource": res,
                    "status": "candidate_found_unverified",
                    "ev": None,
                    "score": round(min(0.9, overlap), 3),
                    "reason": (
                        f"Supplementary {res.external_provider} candidate matching '{topic.title}' "
                        "(unverified: no Tier-1 transcript or human review yet)."
                    ),
                }

        # 2. Bounded YouTube API v3 video search for gaps lacking strong matches
        yt_snap = youtube_client.get_youtube_quota_snapshot(db)
        yt_search_cost = 100
        yt_has_headroom = int(yt_snap.get("remaining", 0)) >= yt_search_cost
        if (
            not found_for_topic
            and not quota_exhausted
            and yt_searches_used < _MAX_SUPPLEMENTARY_YT_SEARCHES
            and yt_has_headroom
        ):
            yt_lang = "hi" if preferred_language == "hi" else "en"
            yt_query = f"{topic.title} {subject.title}" + (" hindi" if yt_lang == "hi" else "")
            try:
                raw_items = youtube_client.search_resources(
                    db,
                    query=yt_query,
                    resource_kind="video",
                    language=yt_lang,
                    max_results=4,
                )
                yt_searches_used += 1
                for raw in raw_items:
                    v_res = resource_discovery_service._upsert_youtube_video(  # noqa: SLF001
                        db,
                        video_item=raw,
                        fallback_lang=yt_lang,
                        created_by=actor.id,
                    )
                    if v_res is None or v_res.id in excluded_resource_ids:
                        continue
                    r_tokens = _tokenize(f"{v_res.title} {v_res.description or ''}")
                    overlap = len(topic_tokens & r_tokens) / max(1, len(topic_tokens))
                    if overlap < _MIN_TOPIC_MATCH_SCORE:
                        continue
                    ev = _best_verified_evidence(db, topic_id=topic.id, resource_ids=[v_res.id])
                    if ev is not None:
                        found_for_topic[v_res.id] = {
                            "resource": v_res,
                            "status": "verified",
                            "ev": ev,
                            "score": float(ev.ai_confidence_score),
                            "reason": f"Supplementary YouTube video backed by {ev.evidence_tier}.",
                        }
                    else:
                        found_for_topic[v_res.id] = {
                            "resource": v_res,
                            "status": "candidate_found_unverified",
                            "ev": None,
                            "score": round(min(0.9, overlap), 3),
                            "reason": (
                                f"Supplementary YouTube match for '{topic.title}' "
                                "(unverified: metadata only)."
                            ),
                        }
                db.commit()
            except AppError as exc:
                topic_search_completed = False
                interrupted_code = exc.code
                interrupted_msg = exc.message
                if exc.code in {"PROVIDER_QUOTA_EXCEEDED", "YOUTUBE_NOT_CONFIGURED"}:
                    quota_exhausted = True
        elif not found_for_topic and (
            quota_exhausted
            or yt_searches_used >= _MAX_SUPPLEMENTARY_YT_SEARCHES
            or not yt_has_headroom
        ):
            topic_search_completed = False
            if not interrupted_code and not yt_has_headroom:
                interrupted_code = "PROVIDER_QUOTA_EXCEEDED"
                interrupted_msg = (
                    "YouTube daily quota headroom is too low for more supplementary searches; "
                    "remaining topics left as not_searched."
                )
            elif not interrupted_code and yt_searches_used >= _MAX_SUPPLEMENTARY_YT_SEARCHES:
                interrupted_code = "SUPPLEMENTARY_CAP_REACHED"
                interrupted_msg = (
                    f"Supplementary YouTube search cap ({_MAX_SUPPLEMENTARY_YT_SEARCHES} topics) "
                    "reached to preserve daily quota; remaining topics left as not_searched."
                )

        if found_for_topic:
            ordered = sorted(
                found_for_topic.values(),
                key=lambda x: (
                    1 if x["status"] == "verified" else 0,
                    1 if _language_matches(x["resource"].language, preferred_language) else 0,
                    x["score"],
                ),
                reverse=True,
            )[:_MAX_VIDEOS_PER_TOPIC]
            for idx, m in enumerate(ordered):
                res: Resource = m["resource"]
                checked_resources.add(res.id)
                ev = m["ev"]
                status = m["status"]
                if status == "verified" and not _is_verified_backing(ev):
                    status = "candidate_found_unverified"
                    ev = None
                db.add(
                    TopicResourceRecommendation(
                        user_id=user_id,
                        syllabus_version_id=sv_id,
                        subject_id=subject_id,
                        topic_id=tid,
                        preferred_language=preferred_language,
                        generation_run_id=run_id,
                        role="supplementary",
                        discovery_status=status,
                        resource_id=res.id,
                        video_resource_id=res.id if res.resource_type == "youtube_video" else None,
                        coverage_evidence_id=ev.id if ev is not None else None,
                        timestamp_start_sec=None,
                        match_score=Decimal(f"{min(1.0, max(0.0, float(m['score']))):.3f}"),
                        match_reason=m["reason"],
                        search_attempted_at=now_search,
                        rank_order=idx,
                    )
                )
        elif topic_search_completed:
            has_existing_primary = db.execute(
                select(TopicResourceRecommendation.id).where(
                    TopicResourceRecommendation.user_id == user_id,
                    TopicResourceRecommendation.subject_id == subject_id,
                    TopicResourceRecommendation.preferred_language == preferred_language,
                    TopicResourceRecommendation.generation_run_id == run_id,
                    TopicResourceRecommendation.topic_id == tid,
                    TopicResourceRecommendation.role == "primary",
                    TopicResourceRecommendation.resource_id.is_not(None),
                )
            ).first()
            if has_existing_primary is None:
                # Safeguard #1: mark no_reliable_resource_found only after both stages finish
                db.add(
                    TopicResourceRecommendation(
                        user_id=user_id,
                        syllabus_version_id=sv_id,
                        subject_id=subject_id,
                        topic_id=tid,
                        preferred_language=preferred_language,
                        generation_run_id=run_id,
                        role="supplementary",
                        discovery_status="no_reliable_resource_found",
                        resource_id=None,
                        video_resource_id=None,
                        coverage_evidence_id=None,
                        match_reason=(
                            "Primary playlist and supplementary discovery completed with no "
                            "sufficiently reliable candidate."
                        ),
                        search_attempted_at=now_search,
                        rank_order=0,
                    )
                )
        else:
            # Interrupted by quota/provider error or cap -> keep honest not_searched!
            db.add(
                TopicResourceRecommendation(
                    user_id=user_id,
                    syllabus_version_id=sv_id,
                    subject_id=subject_id,
                    topic_id=tid,
                    preferred_language=preferred_language,
                    generation_run_id=run_id,
                    role="supplementary",
                    discovery_status="not_searched",
                    resource_id=None,
                    video_resource_id=None,
                    coverage_evidence_id=None,
                    match_reason=(
                        "Supplementary search was paused or skipped due to quota or provider "
                        "limits."
                    ),
                    search_attempted_at=None,
                    rank_order=0,
                )
            )

    if checked_resources:
        try:
            link_checker_service.check_resources_batch(
                db, resource_ids=list(checked_resources)[:_MAX_LINK_CHECK_BATCH]
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "Non-fatal supplementary link check skipped",
                extra={"extra_data": {"error_type": type(exc).__name__}},
            )

    quota_after = int(youtube_client.get_youtube_quota_snapshot(db)["units_used"])
    item.youtube_units_used = int(item.youtube_units_used or 0) + max(0, quota_after - quota_before)
    if interrupted_code == "PROVIDER_QUOTA_EXCEEDED":
        item.status = "quota_limited"
    elif interrupted_code:
        item.status = "partial"
    else:
        item.status = "completed"
    item.stage = "completed" if item.status == "completed" else "interrupted"
    item.error_code = interrupted_code
    item.error_message = interrupted_msg
    item.completed_at = datetime.now(UTC)
    _recompute_run_aggregates(db, run.id)
    db.commit()


# ---------- Read / Serialization APIs ----------
def list_user_generation_runs(db: Session, *, user: User) -> list[dict[str, Any]]:
    runs = list(
        db.execute(
            select(ResourceGenerationRun)
            .where(ResourceGenerationRun.user_id == user.id)
            .order_by(ResourceGenerationRun.created_at.desc())
            .limit(30)
        )
        .scalars()
        .all()
    )
    return [serialize_generation_run(db, user=user, run_id=r.id, reused=False) for r in runs]


def serialize_generation_run(
    db: Session, *, user: User, run_id: uuid.UUID, reused: bool = False
) -> dict[str, Any]:
    run = db.get(ResourceGenerationRun, run_id)
    if run is None or (user.role != "admin" and run.user_id != user.id):
        raise AppError(code="NOT_FOUND", message="Generation run not found.", status_code=404)

    rows = db.execute(
        select(ResourceGenerationSubjectItem, Subject)
        .join(Subject, Subject.id == ResourceGenerationSubjectItem.subject_id)
        .where(ResourceGenerationSubjectItem.run_id == run.id)
        .order_by(Subject.code.asc())
    ).all()

    pl_ids = [
        item.primary_playlist_resource_id
        for item, _ in rows
        if item.primary_playlist_resource_id is not None
    ]
    pl_map: dict[uuid.UUID, Resource] = {}
    if pl_ids:
        pl_map = {
            r.id: r
            for r in db.execute(select(Resource).where(Resource.id.in_(pl_ids))).scalars().all()
        }

    items_out = []
    for item, subj in rows:
        pl_res = (
            pl_map.get(item.primary_playlist_resource_id)
            if item.primary_playlist_resource_id
            else None
        )
        items_out.append(
            {
                "id": item.id,
                "subject_id": subj.id,
                "subject_code": subj.code,
                "subject_title": subj.title,
                "background_job_id": item.background_job_id,
                "status": item.status,
                "stage": item.stage,
                "youtube_units_used": int(item.youtube_units_used or 0),
                "primary_playlist_resource_id": item.primary_playlist_resource_id,
                "primary_playlist_title": pl_res.title if pl_res is not None else None,
                "primary_playlist_url": _clickable_url(pl_res.url, None)
                if pl_res is not None
                else None,
                "error_code": item.error_code,
                "error_message": item.error_message,
                "started_at": item.started_at,
                "completed_at": item.completed_at,
            }
        )

    return {
        "id": run.id,
        "user_id": run.user_id,
        "syllabus_version_id": run.syllabus_version_id,
        "preferred_language": run.preferred_language,
        "status": run.status,
        "total_subjects": run.total_subjects,
        "completed_subjects": run.completed_subjects,
        "failed_subjects": run.failed_subjects,
        "quota_limited_subjects": run.quota_limited_subjects,
        "youtube_units_used": run.youtube_units_used,
        "error_summary": run.error_summary,
        "started_at": run.started_at,
        "completed_at": run.completed_at,
        "created_at": run.created_at,
        "updated_at": run.updated_at,
        "reused_existing_run": reused,
        "items": items_out,
        "youtube_quota": youtube_client.get_youtube_quota_snapshot(db),
    }


def _serialize_playlist_candidate(
    cand: SubjectPlaylistCandidate, pl_res: Resource, pl_row: Playlist | None
) -> dict[str, Any]:
    return {
        "id": cand.id,
        "playlist_resource_id": pl_res.id,
        "title": pl_res.title,
        "channel_title": (pl_row.channel_title if pl_row else None) or pl_res.author_or_instructor,
        "url": _clickable_url(pl_res.url, None) or pl_res.url,
        "thumbnail_url": pl_res.thumbnail_url,
        "language": pl_res.language,
        "video_count": pl_row.video_count if pl_row else 0,
        "is_primary": cand.is_primary,
        "rank_position": cand.rank_position,
        "verified_topic_count": cand.verified_topic_count,
        "candidate_topic_count": cand.candidate_topic_count,
        "total_topics": cand.total_topics,
        "coverage_score": float(cand.coverage_score),
        "language_match": cand.language_match,
        "availability_status": pl_res.availability_status,
        "selection_reason": cand.selection_reason,
        "evaluated_at": cand.evaluated_at,
    }


def get_subject_learning_path(
    db: Session,
    *,
    user: User,
    subject_id: uuid.UUID,
    preferred_language: str | None = None,
) -> dict[str, Any]:
    """Return user-scoped subject learning path: primary playlist, alternatives, topic mappings."""
    subj, _sem, sv = _assert_subject_access(db, subject_id=subject_id, user=user)
    if preferred_language:
        effective_lang = preferred_language
    else:
        # Prefer the user's most recent run language for this subject before falling back.
        recent_run_lang = db.execute(
            select(ResourceGenerationRun.preferred_language)
            .join(
                ResourceGenerationSubjectItem,
                ResourceGenerationSubjectItem.run_id == ResourceGenerationRun.id,
            )
            .where(
                ResourceGenerationRun.user_id == user.id,
                ResourceGenerationSubjectItem.subject_id == subj.id,
            )
            .order_by(ResourceGenerationRun.created_at.desc())
            .limit(1)
        ).scalar_one_or_none()
        effective_lang = recent_run_lang or user.preferred_language or "en"

    latest_item_row = db.execute(
        select(ResourceGenerationSubjectItem, ResourceGenerationRun)
        .join(
            ResourceGenerationRun,
            ResourceGenerationRun.id == ResourceGenerationSubjectItem.run_id,
        )
        .where(
            ResourceGenerationRun.user_id == user.id,
            ResourceGenerationRun.preferred_language == effective_lang,
            ResourceGenerationSubjectItem.subject_id == subj.id,
        )
        .order_by(ResourceGenerationRun.created_at.desc())
        .limit(1)
    ).first()
    latest_item = latest_item_row[0] if latest_item_row else None
    latest_run = latest_item_row[1] if latest_item_row else None

    cand_rows = db.execute(
        select(SubjectPlaylistCandidate, Resource, Playlist)
        .join(Resource, Resource.id == SubjectPlaylistCandidate.playlist_resource_id)
        .outerjoin(Playlist, Playlist.resource_id == Resource.id)
        .where(
            SubjectPlaylistCandidate.user_id == user.id,
            SubjectPlaylistCandidate.subject_id == subj.id,
            SubjectPlaylistCandidate.preferred_language == effective_lang,
        )
        .order_by(
            SubjectPlaylistCandidate.is_primary.desc(), SubjectPlaylistCandidate.rank_position.asc()
        )
    ).all()

    primary_pl = None
    alt_pls: list[dict[str, Any]] = []
    for cand, pl_res, pl_row in cand_rows:
        out = _serialize_playlist_candidate(cand, pl_res, pl_row)
        if cand.is_primary and primary_pl is None:
            primary_pl = out
        else:
            alt_pls.append(out)

    units, prepared_topics = _prepare_subject_topics(db, subject=subj)

    # Fetch recommendations strictly for the latest run in this user/subject/language context
    rec_rows: list[TopicResourceRecommendation] = []
    if latest_run is not None:
        rec_rows = list(
            db.execute(
                select(TopicResourceRecommendation)
                .where(
                    TopicResourceRecommendation.user_id == user.id,
                    TopicResourceRecommendation.subject_id == subj.id,
                    TopicResourceRecommendation.preferred_language == effective_lang,
                    TopicResourceRecommendation.generation_run_id == latest_run.id,
                )
                .order_by(TopicResourceRecommendation.rank_order.asc())
            )
            .scalars()
            .all()
        )

    res_ids = {
        r.video_resource_id or r.resource_id
        for r in rec_rows
        if (r.video_resource_id or r.resource_id)
    }
    ev_ids = {r.coverage_evidence_id for r in rec_rows if r.coverage_evidence_id}
    res_map = (
        {
            r.id: r
            for r in db.execute(select(Resource).where(Resource.id.in_(res_ids))).scalars().all()
        }
        if res_ids
        else {}
    )
    ev_map = (
        {
            e.id: e
            for e in db.execute(select(CoverageEvidence).where(CoverageEvidence.id.in_(ev_ids)))
            .scalars()
            .all()
        }
        if ev_ids
        else {}
    )

    # Real playlist video positions (e.g. Video 14, Video 15) from playlist_videos — never guessed!
    video_pos_map: dict[tuple[uuid.UUID, uuid.UUID], int] = {}
    prim_pl_res_ids = {
        r.resource_id
        for r in rec_rows
        if r.role == "primary" and r.resource_id is not None and r.video_resource_id is not None
    }
    if prim_pl_res_ids:
        pos_rows = db.execute(
            select(Playlist.resource_id, PlaylistVideo.video_resource_id, PlaylistVideo.position)
            .join(PlaylistVideo, PlaylistVideo.playlist_id == Playlist.id)
            .where(Playlist.resource_id.in_(prim_pl_res_ids))
        ).all()
        for pl_rid, vid_rid, pos in pos_rows:
            if pos is not None:
                video_pos_map[(pl_rid, vid_rid)] = int(pos)

    recs_by_topic: dict[uuid.UUID, list[TopicResourceRecommendation]] = {}
    for rec in rec_rows:
        recs_by_topic.setdefault(rec.topic_id, []).append(rec)

    # Independent student progress (READ-ONLY — zero quota / zero regeneration!)
    all_topic_ids = [e["topic"].id for e in prepared_topics]
    prog_by_topic: dict[uuid.UUID, UserProgress] = {}
    if all_topic_ids:
        for pr in (
            db.execute(
                select(UserProgress).where(
                    UserProgress.user_id == user.id,
                    UserProgress.topic_id.in_(all_topic_ids),
                    UserProgress.subtopic_id.is_(None),
                )
            )
            .scalars()
            .all()
        ):
            prog_by_topic[pr.topic_id] = pr

    completed_topics_cnt = 0
    in_progress_topics_cnt = 0
    pct_sum = 0
    last_studied_max: datetime | None = None
    continue_topic_id: uuid.UUID | None = None
    last_studied_topic_id: uuid.UUID | None = None

    summary = {
        "total_topics": len(prepared_topics),
        "verified": 0,
        "candidate_found_unverified": 0,
        "not_searched": 0,
        "no_reliable_resource_found": 0,
        "supplementary_count": 0,
    }

    unit_buckets: dict[uuid.UUID, dict[str, Any]] = {
        u.id: {
            "unit_id": u.id,
            "unit_number": u.unit_number,
            "title": u.title,
            "topics": [],
        }
        for u in units
    }

    for entry in prepared_topics:
        topic: Topic = entry["topic"]
        unit: Unit = entry["unit"]
        t_recs = recs_by_topic.get(topic.id) or []
        prim_out: list[dict[str, Any]] = []
        supp_out: list[dict[str, Any]] = []
        statuses: set[str] = set()

        for rec in t_recs:
            statuses.add(rec.discovery_status)
            target_id = rec.video_resource_id or rec.resource_id
            res = res_map.get(target_id) if target_id else None
            ev = ev_map.get(rec.coverage_evidence_id) if rec.coverage_evidence_id else None
            raw_url = res.url if res is not None else None
            item_dict = {
                "id": rec.id,
                "role": rec.role,
                "discovery_status": rec.discovery_status,
                "resource_id": rec.resource_id,
                "video_resource_id": rec.video_resource_id,
                "title": res.title if res is not None else None,
                "channel_title": res.author_or_instructor if res is not None else None,
                "thumbnail_url": res.thumbnail_url if res is not None else None,
                "video_position": (
                    video_pos_map.get((rec.resource_id, rec.video_resource_id))
                    if (rec.resource_id is not None and rec.video_resource_id is not None)
                    else None
                ),
                "provider": res.external_provider if res is not None else None,
                "resource_type": res.resource_type if res is not None else None,
                "language": res.language if res is not None else None,
                "url": raw_url,
                "clickable_url": _clickable_url(raw_url, rec.timestamp_start_sec),
                "timestamp_start_sec": rec.timestamp_start_sec,
                "duration_seconds": res.duration_seconds if res is not None else None,
                "availability_status": res.availability_status if res is not None else None,
                "match_score": float(rec.match_score) if rec.match_score is not None else None,
                "match_reason": rec.match_reason,
                "search_attempted_at": rec.search_attempted_at,
                "coverage_evidence_id": rec.coverage_evidence_id,
                "evidence_tier": ev.evidence_tier if ev is not None else None,
                "ai_coverage_status": ev.ai_coverage_status if ev is not None else None,
                "human_verification_status": ev.human_verification_status
                if ev is not None
                else None,
                "transcript_excerpt": ev.transcript_excerpt if ev is not None else None,
                "timestamp_end_sec": ev.timestamp_end_sec if ev is not None else None,
            }
            if rec.role == "primary":
                prim_out.append(item_dict)
            else:
                if rec.resource_id is not None:
                    summary["supplementary_count"] += 1
                supp_out.append(item_dict)

        # Derive honest overall topic discovery status (never upgrades unverified to verified!)
        if "verified" in statuses:
            overall = "verified"
        elif "candidate_found_unverified" in statuses:
            overall = "candidate_found_unverified"
        elif "no_reliable_resource_found" in statuses:
            overall = "no_reliable_resource_found"
        else:
            overall = "not_searched"
        summary[overall] += 1

        pr = prog_by_topic.get(topic.id)
        p_status = pr.status if pr is not None else "not_started"
        p_pct = int(pr.completion_percent) if pr is not None else 0
        pct_sum += p_pct
        if p_status == "completed":
            completed_topics_cnt += 1
        elif p_status in {"in_progress", "needs_revision"}:
            in_progress_topics_cnt += 1
        if (
            pr is not None
            and pr.last_studied_at is not None
            and (last_studied_max is None or pr.last_studied_at > last_studied_max)
        ):
            last_studied_max = pr.last_studied_at
            last_studied_topic_id = topic.id
        if continue_topic_id is None and p_status != "completed":
            continue_topic_id = topic.id

        unit_buckets[unit.id]["topics"].append(
            {
                "topic_id": topic.id,
                "title": topic.title,
                "display_order": topic.display_order,
                "estimated_minutes": topic.estimated_minutes,
                "overall_discovery_status": overall,
                "progress_status": p_status,
                "completion_percent": p_pct,
                "last_studied_at": pr.last_studied_at if pr is not None else None,
                "completed_at": pr.completed_at if pr is not None else None,
                "personal_notes": pr.personal_notes if pr is not None else None,
                "primary_recommendations": prim_out,
                "supplementary_recommendations": supp_out,
                "official_search_links": nptel_swayam_catalog.build_official_search_links(
                    f"{topic.title} {subj.title}"
                ),
            }
        )

    total_t = len(prepared_topics)
    progress_summary = {
        "total_topics": total_t,
        "completed_topics": completed_topics_cnt,
        "in_progress_topics": in_progress_topics_cnt,
        "pending_topics": max(0, total_t - completed_topics_cnt - in_progress_topics_cnt),
        "completion_percent": round(pct_sum / total_t, 1) if total_t > 0 else 0.0,
        "last_studied_at": last_studied_max.isoformat() if last_studied_max else None,
        "continue_topic_id": str(continue_topic_id or last_studied_topic_id)
        if (continue_topic_id or last_studied_topic_id)
        else None,
        "last_studied_topic_id": str(last_studied_topic_id) if last_studied_topic_id else None,
    }

    return {
        "subject_id": subj.id,
        "subject_code": subj.code,
        "subject_title": subj.title,
        "syllabus_version_id": sv.id,
        "preferred_language": effective_lang,
        "latest_run_id": latest_run.id if latest_run is not None else None,
        "latest_run_status": latest_run.status if latest_run is not None else None,
        "latest_item_status": latest_item.status if latest_item is not None else None,
        "latest_item_stage": latest_item.stage if latest_item is not None else None,
        "latest_item_error_code": latest_item.error_code if latest_item is not None else None,
        "latest_item_error_message": latest_item.error_message if latest_item is not None else None,
        "primary_playlist": primary_pl,
        "alternative_playlists": alt_pls,
        "summary_counts": summary,
        "progress_summary": progress_summary,
        "playback_tracking_supported": False,
        "playback_tracking_note": (
            "External YouTube links do not report reliable playback position. "
            "Study progress is tracked independently and never auto-completed on link click."
        ),
        "units": list(unit_buckets.values()),
        "youtube_quota": youtube_client.get_youtube_quota_snapshot(db),
    }


def select_primary_playlist(
    db: Session,
    *,
    user: User,
    subject_id: uuid.UUID,
    playlist_resource_id: uuid.UUID,
    preferred_language: str,
    confirmed: bool,
) -> dict[str, Any]:
    """Explicitly promote a candidate playlist to primary (row-locked transaction).

    Safety guarantees:
    - Never silently replaces the primary playlist (`confirmed=True` required).
    - Uses SELECT ... FOR UPDATE on the user/subject/language candidate scope to handle
      concurrent switches safely against partial unique index
      `uq_subject_playlist_primary_per_ctx`.
    - Preserves all alternative candidates, historical `coverage_evidence`, `user_progress`,
      and `study_plan_tasks`.
    - Consumes zero YouTube API quota.
    """
    if not confirmed:
        raise AppError(
            code="CONFIRMATION_REQUIRED",
            message=(
                "Explicit confirmation is required before changing your primary playlist "
                "(confirmed=true)."
            ),
            status_code=400,
        )

    _subj, _sem, sv = _assert_subject_access(db, subject_id=subject_id, user=user)

    pl_res = db.get(Resource, playlist_resource_id)
    if pl_res is None or not pl_res.is_active or pl_res.resource_type != "youtube_playlist":
        raise AppError(
            code="NOT_FOUND",
            message="Target playlist resource was not found.",
            status_code=404,
        )
    pl_meta = db.execute(
        select(Playlist).where(Playlist.resource_id == pl_res.id)
    ).scalar_one_or_none()
    if pl_meta is None:
        raise AppError(
            code="NOT_FOUND",
            message="Target playlist metadata was not found.",
            status_code=404,
        )

    # Lock all candidate rows for this (user, subject, language) scope.
    candidates = list(
        db.execute(
            select(SubjectPlaylistCandidate)
            .where(
                SubjectPlaylistCandidate.user_id == user.id,
                SubjectPlaylistCandidate.subject_id == subject_id,
                SubjectPlaylistCandidate.preferred_language == preferred_language,
            )
            .with_for_update()
        )
        .scalars()
        .all()
    )

    target_cand = next(
        (c for c in candidates if c.playlist_resource_id == playlist_resource_id), None
    )

    # Clear existing primary FIRST & flush to satisfy uq_subject_playlist_primary_per_ctx.
    for c in candidates:
        if c.is_primary and c.playlist_resource_id != playlist_resource_id:
            c.is_primary = False
    db.flush()

    if target_cand is not None:
        target_cand.is_primary = True
        target_cand.rank_position = 1
        target_cand.selection_reason = (
            "Explicitly selected by student as primary playlist "
            f"({target_cand.coverage_score}/100)."
        )
    else:
        total_topics = int(
            db.execute(
                select(func.count(Topic.id))
                .join(Unit, Unit.id == Topic.unit_id)
                .where(Unit.subject_id == subject_id, Topic.is_archived.is_(False))
            ).scalar_one()
        )
        target_cand = SubjectPlaylistCandidate(
            user_id=user.id,
            syllabus_version_id=sv.id,
            subject_id=subject_id,
            preferred_language=preferred_language,
            playlist_resource_id=playlist_resource_id,
            is_primary=True,
            rank_position=1,
            verified_topic_count=0,
            candidate_topic_count=0,
            total_topics=total_topics,
            coverage_score=Decimal("0.00"),
            language_match=_language_matches(pl_res.language, preferred_language),
            selection_reason="Explicitly selected by student as primary playlist.",
        )
        db.add(target_cand)
        candidates.append(target_cand)

    # Re-number alternatives cleanly starting at rank 2 (preserving all rows!)
    alts = [c for c in candidates if c.playlist_resource_id != playlist_resource_id]
    alts.sort(key=lambda c: (-float(c.coverage_score), c.rank_position))
    for idx, alt in enumerate(alts, start=2):
        alt.rank_position = idx

    db.commit()
    return get_subject_learning_path(
        db, user=user, subject_id=subject_id, preferred_language=preferred_language
    )
