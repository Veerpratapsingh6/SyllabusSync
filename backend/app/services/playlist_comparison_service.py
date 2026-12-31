"""Evidence-based playlist comparison, greedy combine engine, and resource evaluation.

Strict architectural invariants:
- Reuses Phase 6 `coverage_evidence` rows strictly; never fabricates coverage or infers
  topic coverage from video titles alone.
- Strictly separates `missing_topics` (confirmed absent via inspectable evidence on every
  compared playlist) from `unknown_topics` (insufficient/unanalyzed evidence).
- Clearly separates verified/factual metadata from AI-generated assessments.
- Enforces syllabus/university visibility rules and strict user ownership on saved comparisons.
- Never mutates `user_progress`.
"""

import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.models.academic import Semester, Subject, SyllabusVersion, Topic, Unit
from app.models.coverage import CoverageEvidence
from app.models.planner import SavedPlaylistComparison, UserProgress
from app.models.resource import (
    Playlist,
    PlaylistVideo,
    Resource,
    ResourceTopic,
    ResourceTranscript,
)
from app.models.user import User
from app.services import playlist_service, transcript_service

_TIER_RANK = {
    "tier1_transcript_verified": 0,
    "tier1_transcript_unverified": 1,
    "official_syllabus_toc": 2,
    "tier2_chapters_description": 3,
    "tier3_title_metadata_only": 4,
    "none_insufficient": 5,
}
_STATUS_RANK = {
    "fully_covered": 0,
    "partially_covered": 1,
    "unknown_not_verified": 2,
    "missing": 3,
}


def ensure_subject_accessible(db: Session, *, subject_id: uuid.UUID, user: User | None) -> Subject:
    """Enforce syllabus/university visibility: public official or owner/admin only."""
    subject = db.get(Subject, subject_id)
    if subject is None or subject.is_archived:
        raise AppError(code="NOT_FOUND", message="Subject not found.", status_code=404)
    sem = db.get(Semester, subject.semester_id)
    if sem is None:
        raise AppError(code="NOT_FOUND", message="Subject not found.", status_code=404)
    sv = db.get(SyllabusVersion, sem.syllabus_version_id)
    if sv is None or sv.is_archived:
        raise AppError(code="NOT_FOUND", message="Subject not found.", status_code=404)
    if sv.visibility != "public_official" and (
        user is None or (user.role != "admin" and sv.owner_user_id != user.id)
    ):
        raise AppError(code="NOT_FOUND", message="Subject not found.", status_code=404)
    return subject


def _source_origin(ev: CoverageEvidence | None) -> str:
    if ev is None:
        return "insufficient_evidence"
    if ev.human_verification_status in {"confirmed", "corrected"}:
        return "verified_human"
    if ev.evidence_tier in {"tier3_title_metadata_only", "none_insufficient"}:
        return "insufficient_evidence"
    return "ai_evidence"


def _pick_best_evidence(items: list[CoverageEvidence]) -> CoverageEvidence | None:
    if not items:
        return None
    items_sorted = sorted(
        items,
        key=lambda ev: (
            0 if ev.human_verification_status in {"confirmed", "corrected"} else 1,
            _STATUS_RANK.get(ev.effective_coverage_status, 9),
            _TIER_RANK.get(ev.evidence_tier, 9),
            -float(ev.ai_confidence_score),
        ),
    )
    return items_sorted[0]


def _playlist_overall_status_for_topic(cell_statuses: list[str]) -> str:
    if "fully_covered" in cell_statuses:
        return "fully_covered"
    if "partially_covered" in cell_statuses:
        return "partially_covered"
    if cell_statuses and all(s == "missing" for s in cell_statuses):
        return "missing"
    return "unknown_not_verified"


def compare_playlists(
    db: Session,
    *,
    subject_id: uuid.UUID,
    playlist_resource_ids: list[uuid.UUID],
    user: User | None = None,
    preferred_language: str | None = None,
    language_filter: str | None = None,
    cost_filter: str | None = None,
) -> dict[str, Any]:
    """Compare 2–6 playlists against a subject's syllabus topics using real evidence."""
    subject = ensure_subject_accessible(db, subject_id=subject_id, user=user)

    unique_ids = list(dict.fromkeys(playlist_resource_ids))
    if not (2 <= len(unique_ids) <= 6):
        raise AppError(
            code="INVALID_PLAYLIST_COUNT",
            message="Select between 2 and 6 distinct playlists to compare.",
            status_code=400,
        )

    pl_resources: list[tuple[Resource, Playlist]] = []
    for pid in unique_ids:
        res = db.get(Resource, pid)
        if res is None or not res.is_active or res.resource_type != "youtube_playlist":
            raise AppError(
                code="NOT_FOUND",
                message=f"Playlist resource {pid} was not found.",
                status_code=404,
            )
        pl = db.execute(select(Playlist).where(Playlist.resource_id == res.id)).scalar_one_or_none()
        if pl is None:
            raise AppError(
                code="NOT_FOUND",
                message=f"Playlist metadata for {pid} was not found.",
                status_code=404,
            )
        if language_filter and res.language != language_filter:
            continue
        if cost_filter and res.cost_type != cost_filter:
            continue
        pl_resources.append((res, pl))

    if len(pl_resources) < 2:
        raise AppError(
            code="INSUFFICIENT_PLAYLISTS_AFTER_FILTER",
            message="At least 2 playlists must match the selected filters to compare.",
            status_code=400,
        )

    # Fetch syllabus units & topics
    units = list(
        db.execute(
            select(Unit)
            .where(Unit.subject_id == subject.id, Unit.is_archived.is_(False))
            .order_by(Unit.unit_number.asc())
        )
        .scalars()
        .all()
    )
    unit_by_id = {u.id: u for u in units}
    topics = (
        list(
            db.execute(
                select(Topic)
                .where(Topic.unit_id.in_(unit_by_id.keys()), Topic.is_archived.is_(False))
                .order_by(Topic.unit_id.asc(), Topic.display_order.asc(), Topic.title.asc())
            )
            .scalars()
            .all()
        )
        if unit_by_id
        else []
    )
    topics.sort(key=lambda t: (unit_by_id[t.unit_id].unit_number, t.display_order, t.title))
    topic_ids = [t.id for t in topics]

    # Map each playlist to its ordered video resource IDs + metadata
    videos_by_playlist: dict[uuid.UUID, set[uuid.UUID]] = {}
    all_video_ids: set[uuid.UUID] = set()
    for res, pl in pl_resources:
        v_ids = set(
            db.execute(
                select(PlaylistVideo.video_resource_id).where(PlaylistVideo.playlist_id == pl.id)
            )
            .scalars()
            .all()
        )
        videos_by_playlist[res.id] = v_ids
        all_video_ids.update(v_ids)

    all_lookup_rids = set(all_video_ids) | {res.id for res, _ in pl_resources}
    res_meta_by_id = (
        {
            r.id: r
            for r in db.execute(select(Resource).where(Resource.id.in_(all_lookup_rids)))
            .scalars()
            .all()
        }
        if all_lookup_rids
        else {}
    )

    # Fetch all current coverage_evidence rows referencing these topics & playlists/videos
    ev_rows = (
        list(
            db.execute(
                select(CoverageEvidence).where(
                    CoverageEvidence.topic_id.in_(topic_ids),
                    CoverageEvidence.is_current.is_(True),
                    CoverageEvidence.subtopic_id.is_(None),
                    (
                        CoverageEvidence.resource_id.in_(all_lookup_rids)
                        | CoverageEvidence.video_resource_id.in_(all_lookup_rids)
                    ),
                )
            )
            .scalars()
            .all()
        )
        if topic_ids and all_lookup_rids
        else []
    )

    # Index evidence rows per (topic_id, playlist_resource_id)
    ev_index: dict[tuple[uuid.UUID, uuid.UUID], list[CoverageEvidence]] = {}
    video_to_playlists: dict[uuid.UUID, list[uuid.UUID]] = {}
    for pl_res, _pl in pl_resources:
        for vid in videos_by_playlist[pl_res.id]:
            video_to_playlists.setdefault(vid, []).append(pl_res.id)
    pl_id_set = {res.id for res, _ in pl_resources}

    for ev in ev_rows:
        target_pls: set[uuid.UUID] = set()
        if ev.resource_id in pl_id_set:
            target_pls.add(ev.resource_id)
        if ev.resource_id in video_to_playlists:
            target_pls.update(video_to_playlists[ev.resource_id])
        if ev.video_resource_id and ev.video_resource_id in video_to_playlists:
            target_pls.update(video_to_playlists[ev.video_resource_id])
        for pid in target_pls:
            ev_index.setdefault((ev.topic_id, pid), []).append(ev)

    # Independent read-only student progress for signed-in user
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

    # Build topic matrix & per-playlist aggregates
    total_topics = len(topics)
    pl_stats: dict[uuid.UUID, dict[str, int]] = {
        res.id: {
            "fully_covered": 0,
            "partially_covered": 0,
            "missing": 0,
            "unknown_not_verified": 0,
            "evidence_backed": 0,
            "human_verified": 0,
        }
        for res, _ in pl_resources
    }
    topic_matrix: list[dict[str, Any]] = []
    missing_topics: list[dict[str, Any]] = []
    unknown_topics: list[dict[str, Any]] = []

    for topic in topics:
        unit = unit_by_id[topic.unit_id]
        cells: list[dict[str, Any]] = []
        cell_statuses: list[str] = []

        for pl_res, _pl in pl_resources:
            best_ev = _pick_best_evidence(ev_index.get((topic.id, pl_res.id), []))
            if best_ev is None:
                eff_status = "unknown_not_verified"
                ai_status = "unknown_not_verified"
                hum_status = "unverified"
                ev_tier = "none_insufficient"
                reason = "NOT_YET_ANALYZED"
                origin = "insufficient_evidence"
                best_vid_id = None
                best_vid = None
                ts_start = None
                ts_end = None
                excerpt = None
                ai_conf = None
                sem_sim = None
            else:
                eff_status = best_ev.effective_coverage_status
                ai_status = best_ev.ai_coverage_status
                hum_status = best_ev.human_verification_status
                ev_tier = best_ev.evidence_tier
                reason = best_ev.coverage_reason_code
                origin = _source_origin(best_ev)
                best_vid_id = (
                    best_ev.video_resource_id
                    if best_ev.video_resource_id is not None
                    else (best_ev.resource_id if best_ev.resource_id != pl_res.id else None)
                )
                best_vid = res_meta_by_id.get(best_vid_id) if best_vid_id else None
                ts_start = best_ev.timestamp_start_sec
                ts_end = best_ev.timestamp_end_sec
                excerpt = best_ev.transcript_excerpt
                ai_conf = best_ev.ai_confidence_score
                sem_sim = best_ev.semantic_similarity_score

            pl_stats[pl_res.id][eff_status] += 1
            if ev_tier in {
                "tier1_transcript_verified",
                "tier1_transcript_unverified",
                "official_syllabus_toc",
                "tier2_chapters_description",
            }:
                pl_stats[pl_res.id]["evidence_backed"] += 1
            if hum_status in {"confirmed", "corrected"}:
                pl_stats[pl_res.id]["human_verified"] += 1

            cell_statuses.append(eff_status)
            cells.append(
                {
                    "playlist_resource_id": pl_res.id,
                    "ai_coverage_status": ai_status,
                    "effective_coverage_status": eff_status,
                    "human_verification_status": hum_status,
                    "evidence_tier": ev_tier,
                    "coverage_reason_code": reason,
                    "source_origin": origin,
                    "ai_confidence_score": ai_conf,
                    "semantic_similarity_score": sem_sim,
                    "best_video_resource_id": best_vid_id,
                    "best_video_title": best_vid.title if best_vid else None,
                    "best_video_url": best_vid.url if best_vid else None,
                    "best_video_duration_seconds": best_vid.duration_seconds if best_vid else None,
                    "timestamp_start_sec": ts_start,
                    "timestamp_end_sec": ts_end,
                    "transcript_excerpt": excerpt,
                }
            )

        overall = _playlist_overall_status_for_topic(cell_statuses)
        if overall == "missing":
            missing_topics.append(
                {
                    "topic_id": topic.id,
                    "topic_title": topic.title,
                    "unit_number": unit.unit_number,
                    "reason": (
                        "Confirmed absent via inspectable evidence across compared playlists."
                    ),
                }
            )
        elif overall == "unknown_not_verified":
            unknown_topics.append(
                {
                    "topic_id": topic.id,
                    "topic_title": topic.title,
                    "unit_number": unit.unit_number,
                    "reason": "Insufficient inspectable evidence; never treated as Missing.",
                }
            )

        prog = progress_by_topic.get(topic.id)
        prog_out = (
            {
                "status": prog.status,
                "completion_percent": prog.completion_percent,
            }
            if prog is not None
            else ({"status": "not_started", "completion_percent": 0} if user else None)
        )
        topic_matrix.append(
            {
                "unit_id": unit.id,
                "unit_number": unit.unit_number,
                "unit_title": unit.title,
                "topic_id": topic.id,
                "topic_title": topic.title,
                "display_order": topic.display_order,
                "overall_status": overall,
                "cells": cells,
                "student_progress": prog_out,
            }
        )

    # Playlist evaluation scores separating verified facts from AI assessments
    playlist_scores: list[dict[str, Any]] = []
    title_by_pl_id = {res.id: res.title for res, _ in pl_resources}
    for res, pl in pl_resources:
        summary = playlist_service._summarize_playlist(db, pl, res)
        st = pl_stats[res.id]
        cov_pct = (
            round(((st["fully_covered"] + 0.5 * st["partially_covered"]) / total_topics) * 100, 1)
            if total_topics > 0
            else 0.0
        )
        ev_pct = round((st["evidence_backed"] / total_topics) * 100, 1) if total_topics > 0 else 0.0
        unknown_share = (
            round((st["unknown_not_verified"] / total_topics) * 100, 1) if total_topics > 0 else 0.0
        )
        suppress_pct = total_topics > 0 and unknown_share >= 50.0
        lang_match: bool | None = None
        if preferred_language:
            rl = (res.language or "en").lower()
            lang_match = (
                rl in {"en", "hi", "hinglish"}
                if preferred_language == "both"
                else (rl in {"hi", "hinglish"} if preferred_language == "hi" else rl == "en")
            )

        # Explainable comparison score (0..100):
        # - Weights evidence-backed & human-verified coverage highest (65 pts)
        # - Language compatibility (15 pts, neutral 10 pts if unspecified)
        # - Video sync / duration completeness (10 pts)
        # - Compliant transcript availability (10 pts)
        # Never uses YouTube view counts as proof of teaching quality.
        cov_points = (
            ((st["fully_covered"] + 0.5 * st["partially_covered"]) / total_topics) * 50.0
            if total_topics > 0
            else 0.0
        )
        human_points = (st["human_verified"] / total_topics) * 15.0 if total_topics > 0 else 0.0
        lang_points = (15.0 if lang_match else 0.0) if lang_match is not None else 10.0
        completeness_points = (5.0 if summary["video_count"] > 0 else 0.0) + (
            5.0 if summary["total_duration_seconds"] is not None else 0.0
        )
        vid_denom = max(1, summary["video_count"])
        cap_ratio = (
            round(summary["caption_ready_count"] / vid_denom, 2)
            if summary["video_count"] > 0
            else 0.0
        )
        tx_ratio = (
            round(summary["transcript_ready_count"] / vid_denom, 2)
            if summary["video_count"] > 0
            else 0.0
        )
        tx_points = min(10.0, tx_ratio * 10.0)
        comp_score = round(
            cov_points + human_points + lang_points + completeness_points + tx_points, 1
        )
        score_explanation = (
            f"Score {comp_score}/100: Evidence coverage {cov_points:.1f}/50, "
            f"Human verified {human_points:.1f}/15, "
            f"Language {lang_points:.0f}/15, "
            f"Completeness {completeness_points:.0f}/10, "
            f"Transcripts {tx_points:.1f}/10. "
            "View counts are excluded from scoring."
        )

        # Unit-wise coverage breakdown for this playlist
        unit_cov_map: dict[uuid.UUID, dict[str, Any]] = {}
        for u in units:
            unit_cov_map[u.id] = {
                "unit_id": str(u.id),
                "unit_number": u.unit_number,
                "unit_title": u.title,
                "total_topics": 0,
                "fully_covered": 0,
                "partially_covered": 0,
                "missing": 0,
                "unknown_not_verified": 0,
            }
        for row in topic_matrix:
            bucket = unit_cov_map.get(row["unit_id"])
            if bucket is None:
                continue
            bucket["total_topics"] += 1
            cell = next((c for c in row["cells"] if c["playlist_resource_id"] == res.id), None)
            c_status = cell["effective_coverage_status"] if cell else "unknown_not_verified"
            bucket[c_status] = bucket.get(c_status, 0) + 1

        playlist_scores.append(
            {
                "playlist_resource_id": res.id,
                "title": res.title,
                "channel_title": summary["channel_title"],
                "url": res.url,
                "language": res.language,
                "cost_type": res.cost_type,
                "difficulty_level": res.difficulty_level,
                "verification_status": res.verification_status,
                "sync_status": pl.sync_status,
                "video_count": summary["video_count"],
                "total_duration_seconds": summary["total_duration_seconds"],
                "total_topics": total_topics,
                "fully_covered_count": st["fully_covered"],
                "partially_covered_count": st["partially_covered"],
                "missing_count": st["missing"],
                "unknown_not_verified_count": st["unknown_not_verified"],
                "coverage_percent": cov_pct,
                "suppress_coverage_percentage": suppress_pct,
                "unknown_share_percent": unknown_share,
                "comparison_score": comp_score,
                "score_explanation": score_explanation,
                "language_match": lang_match,
                "unit_coverage": list(unit_cov_map.values()),
                "evidence_backed_percent": ev_pct,
                "human_verified_topic_count": st["human_verified"],
                "accessibility_caption_ratio": cap_ratio,
                "transcript_availability_ratio": tx_ratio,
                "quality_indicators": {
                    "has_synced_videos": summary["video_count"] > 0,
                    "has_known_durations": summary["total_duration_seconds"] is not None,
                    "has_compliant_transcripts": summary["transcript_ready_count"] > 0,
                    "caption_ready_videos": summary["caption_ready_count"],
                    "transcript_ready_videos": summary["transcript_ready_count"],
                    "is_free_resource": res.cost_type == "free",
                    "metadata_verified": res.verification_status == "verified",
                },
                "is_ai_assessment": True,
                "assessment_disclaimer": (
                    "Coverage percentages combine evidence-backed AI analysis and human "
                    "verifications only. Unknown topics are never counted as covered or missing."
                ),
            }
        )

    # Sort candidate playlists by explainable comparison_score descending (never by views!)
    playlist_scores.sort(
        key=lambda p: (
            -float(p["comparison_score"]),
            -int(p["human_verified_topic_count"]),
            -int(p["fully_covered_count"]),
            p["title"].lower(),
        )
    )

    # Greedy Combine Engine: maximize evidence-backed coverage, minimize playlist switches
    combine_plan, combine_summary = _build_combine_plan(
        topic_matrix=topic_matrix,
        title_by_pl_id=title_by_pl_id,
    )

    notices: list[str] = []
    if unknown_topics:
        notices.append(
            f"{len(unknown_topics)} topic(s) lack inspectable evidence across the selected "
            "playlists and are marked Unknown / Not Verified (never Missing)."
        )
    if any(p["video_count"] == 0 for p in playlist_scores):
        notices.append(
            "One or more selected playlists have not synced individual videos yet. Sync via "
            "official YouTube API to analyze durations, captions, and video-level evidence."
        )

    return {
        "subject_id": subject.id,
        "subject_code": subject.code,
        "subject_title": subject.title,
        "total_topics": total_topics,
        "playlists": playlist_scores,
        "topic_matrix": topic_matrix,
        "missing_topics": missing_topics,
        "unknown_topics": unknown_topics,
        "combine_plan": combine_plan,
        "combine_summary": combine_summary,
        "student_progress_counts": student_progress_counts,
        "notices": notices,
    }


def _build_combine_plan(
    *,
    topic_matrix: list[dict[str, Any]],
    title_by_pl_id: dict[uuid.UUID, str],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    chosen_playlists: set[uuid.UUID] = set()
    plan: list[dict[str, Any]] = []
    total_dur = 0
    dur_complete = True

    for row in topic_matrix:
        candidates = [
            c
            for c in row["cells"]
            if c["effective_coverage_status"] in {"fully_covered", "partially_covered"}
        ]
        if not candidates:
            continue
        candidates.sort(
            key=lambda c: (
                _STATUS_RANK.get(c["effective_coverage_status"], 9),
                0 if c["source_origin"] == "verified_human" else 1,
                _TIER_RANK.get(c["evidence_tier"], 9),
                0 if c["playlist_resource_id"] in chosen_playlists else 1,
                c["best_video_duration_seconds"]
                if c["best_video_duration_seconds"] is not None
                else 10**9,
            )
        )
        best = candidates[0]
        pid = best["playlist_resource_id"]
        chosen_playlists.add(pid)
        dur = best["best_video_duration_seconds"]
        if dur is not None:
            total_dur += dur
        else:
            dur_complete = False
        plan.append(
            {
                "topic_id": row["topic_id"],
                "topic_title": row["topic_title"],
                "unit_number": row["unit_number"],
                "chosen_playlist_resource_id": pid,
                "chosen_playlist_title": title_by_pl_id.get(pid, "Playlist"),
                "chosen_video_resource_id": best["best_video_resource_id"],
                "chosen_video_title": best["best_video_title"],
                "chosen_video_url": best["best_video_url"],
                "timestamp_start_sec": best["timestamp_start_sec"],
                "effective_status": best["effective_coverage_status"],
                "evidence_tier": best["evidence_tier"],
                "source_origin": best["source_origin"],
                "estimated_duration_seconds": dur,
            }
        )

    return plan, {
        "covered_topic_count": len(plan),
        "distinct_playlists_used": len(chosen_playlists),
        "estimated_total_duration_seconds": total_dur if plan and dur_complete else None,
        "partial_duration_sum_seconds": total_dur if plan else 0,
    }


def list_saved_comparisons(db: Session, *, user: User) -> list[SavedPlaylistComparison]:
    return list(
        db.execute(
            select(SavedPlaylistComparison)
            .where(SavedPlaylistComparison.user_id == user.id)
            .order_by(desc(SavedPlaylistComparison.updated_at))
        )
        .scalars()
        .all()
    )


def create_saved_comparison(
    db: Session,
    *,
    user: User,
    subject_id: uuid.UUID,
    name: str,
    playlist_resource_ids: list[uuid.UUID],
    notes: str | None = None,
) -> SavedPlaylistComparison:
    ensure_subject_accessible(db, subject_id=subject_id, user=user)
    unique_ids = list(dict.fromkeys(playlist_resource_ids))
    if not (2 <= len(unique_ids) <= 6):
        raise AppError(
            code="INVALID_PLAYLIST_COUNT",
            message="Saved comparisons require between 2 and 6 distinct playlists.",
            status_code=400,
        )
    for pid in unique_ids:
        res = db.get(Resource, pid)
        if res is None or not res.is_active or res.resource_type != "youtube_playlist":
            raise AppError(
                code="NOT_FOUND",
                message=f"Playlist resource {pid} not found.",
                status_code=404,
            )
    row = SavedPlaylistComparison(
        user_id=user.id,
        subject_id=subject_id,
        name=name.strip(),
        playlist_resource_ids=unique_ids,
        notes=notes.strip() if notes else None,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def delete_saved_comparison(db: Session, *, user: User, comparison_id: uuid.UUID) -> None:
    row = db.get(SavedPlaylistComparison, comparison_id)
    if row is None:
        raise AppError(code="NOT_FOUND", message="Saved comparison not found.", status_code=404)
    if user.role != "admin" and row.user_id != user.id:
        raise AppError(code="NOT_FOUND", message="Saved comparison not found.", status_code=404)
    db.delete(row)
    db.commit()


def evaluate_resource(db: Session, *, resource_id: uuid.UUID) -> dict[str, Any]:
    """Evaluate a single resource separating verified metadata from AI assessments."""
    res = db.get(Resource, resource_id)
    if res is None or not res.is_active:
        raise AppError(code="NOT_FOUND", message="Resource not found.", status_code=404)

    tx_rows = list(
        db.execute(
            select(ResourceTranscript).where(
                ResourceTranscript.resource_id == res.id,
                ResourceTranscript.verification_status != "rejected",
            )
        )
        .scalars()
        .all()
    )
    best_tx = transcript_service.get_best_transcript(db, resource_id=res.id)
    meta_toc = (res.metadata_json or {}).get("toc_text")
    evidence_tier = transcript_service.resolve_evidence_tier(
        best_tx, has_official_toc=bool(isinstance(meta_toc, str) and meta_toc.strip())
    )

    mappings = list(
        db.execute(select(ResourceTopic).where(ResourceTopic.resource_id == res.id)).scalars().all()
    )
    avg_relevance = (
        round(sum(float(m.relevance_score) for m in mappings) / len(mappings), 3)
        if mappings
        else None
    )

    ev_rows = list(
        db.execute(
            select(CoverageEvidence).where(
                (CoverageEvidence.resource_id == res.id)
                | (CoverageEvidence.video_resource_id == res.id),
                CoverageEvidence.is_current.is_(True),
            )
        )
        .scalars()
        .all()
    )
    ai_counts = {
        "fully_covered": 0,
        "partially_covered": 0,
        "missing": 0,
        "unknown_not_verified": 0,
    }
    human_counts = {"unverified": 0, "confirmed": 0, "corrected": 0, "disputed": 0}
    for ev in ev_rows:
        ai_counts[ev.ai_coverage_status] += 1
        human_counts[ev.human_verification_status] += 1

    caption_flag = playlist_service._parse_caption_bool(res.metadata_json)
    tx_count = int(
        db.execute(
            select(func.count())
            .select_from(ResourceTranscript)
            .where(
                ResourceTranscript.resource_id == res.id,
                ResourceTranscript.verification_status != "rejected",
            )
        ).scalar_one()
    )

    notices: list[str] = []
    if evidence_tier in {"tier3_title_metadata_only", "none_insufficient"}:
        notices.append(
            "Only title/metadata is currently available. Coverage claims cannot be confirmed "
            "without a compliant transcript or official syllabus TOC."
        )
    if res.cost_type != "free":
        notices.append(
            f"Access classification is '{res.cost_type}' ({res.legal_link_type}). "
            "SyllabusSync never links unauthorized copies."
        )

    return {
        "resource_id": res.id,
        "title": res.title,
        "resource_type": res.resource_type,
        "external_provider": res.external_provider,
        "url": res.url,
        "language": res.language,
        "difficulty_level": res.difficulty_level,
        "cost_type": res.cost_type,
        "legal_link_type": res.legal_link_type,
        "duration_seconds": res.duration_seconds,
        "verified_metadata": {
            "verification_status": res.verification_status,
            "verified_at": res.verified_at.isoformat() if res.verified_at else None,
            "metadata_source": res.metadata_source,
            "is_human_verified_resource": res.verification_status == "verified",
            "human_verified_topic_mappings": sum(
                1 for m in mappings if m.human_verification_status == "verified"
            ),
            "human_verification_counts": human_counts,
        },
        "accessibility": {
            "has_caption_metadata": caption_flag,
            "language": res.language,
            "compliant_transcript_count": tx_count,
            "best_transcript_source": best_tx.source_type if best_tx else None,
            "best_transcript_verified": (
                best_tx.verification_status == "verified" if best_tx else False
            ),
            "transcript_languages": sorted({t.language for t in tx_rows}),
        },
        "syllabus_alignment": {
            "linked_topic_count": len(mappings),
            "average_relevance_score": Decimal(f"{avg_relevance:.3f}")
            if avg_relevance is not None
            else None,
            "best_evidence_tier": evidence_tier,
        },
        "ai_assessment": {
            "is_ai_generated": True,
            "coverage_counts": ai_counts,
            "note": (
                "AI coverage assessments are independent of human verification and "
                "individual student progress."
            ),
        },
        "quality_indicators": {
            "is_free": res.cost_type == "free",
            "has_duration": res.duration_seconds is not None and res.duration_seconds > 0,
            "has_inspectable_evidence": evidence_tier
            in {
                "tier1_transcript_verified",
                "tier1_transcript_unverified",
                "official_syllabus_toc",
                "tier2_chapters_description",
            },
            "has_human_verified_evidence": (
                human_counts["confirmed"] > 0 or human_counts["corrected"] > 0
            ),
            "last_http_status": res.last_http_status,
        },
        "notices": notices,
    }
