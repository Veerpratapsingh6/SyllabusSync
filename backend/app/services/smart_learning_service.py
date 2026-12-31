"""Phase G deterministic services: G1 Workspace, G4 Smart Revision, G5 Analytics, G6 Next Topic.

Strict invariants:
- ZERO Gemini, YouTube, or Google Books API calls anywhere in this module.
- Strict authenticated ownership & private-syllabus isolation on every operation.
- Public official syllabi never expose another user's progress, notes, aids, or attempts.
- Revision scheduling requires `confirmed=True`, validates plan/topic/subject scope, prevents
  duplicate incomplete revision tasks, delegates to `study_planner_service.create_task()`,
  and NEVER resets completed `UserProgress`.
- Analytics strictly reflect persisted DB records; never fabricate watch time or playback.
"""

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.models.academic import Semester, Subject, Subtopic, SyllabusVersion, Topic, Unit
from app.models.coverage import CoverageEvidence
from app.models.learning_path import TopicResourceRecommendation, UserSelectedSubject
from app.models.learning_practice import PracticeAttempt
from app.models.planner import StudyPlan, StudyPlanSubject, StudyPlanTask, UserProgress
from app.models.resource import Resource
from app.models.user import User
from app.services import study_planner_service
from app.services.ai import (
    book_recommendation_service,
    coverage_analysis_service,
    learning_assistant_service,
)


def _with_youtube_ts(url: str | None, start_sec: int | None) -> str | None:
    if not url or start_sec is None or start_sec < 0:
        return url
    if "youtube.com/watch" in url or "youtu.be/" in url:
        sep = "&" if "?" in url else "?"
        return f"{url}{sep}t={int(start_sec)}s"
    return url


def _resolve_tz(tz_name: str | None) -> tuple[str, ZoneInfo]:
    label = (tz_name or "UTC").strip() or "UTC"
    try:
        return label, ZoneInfo(label)
    except ZoneInfoNotFoundError as exc:
        raise AppError(
            code="INVALID_TIMEZONE",
            message=f"Unknown IANA timezone '{label}'.",
            status_code=400,
        ) from exc


def _to_local_date(dt: datetime | None, tz: ZoneInfo) -> date | None:
    if dt is None:
        return None
    aware = dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)
    return aware.astimezone(tz).date()


def _compute_streaks(active_dates: set[date], today_local: date) -> tuple[int, int]:
    """Return (current_streak_days, longest_streak_days) from distinct active calendar dates."""
    if not active_dates:
        return 0, 0
    ordered = sorted(active_dates)
    longest = 1
    run = 1
    for idx in range(1, len(ordered)):
        if (ordered[idx] - ordered[idx - 1]).days == 1:
            run += 1
            if run > longest:
                longest = run
        else:
            run = 1

    # Current streak counts consecutive days ending today or yesterday
    cursor = today_local if today_local in active_dates else (today_local - timedelta(days=1))
    current = 0
    while cursor in active_dates:
        current += 1
        cursor -= timedelta(days=1)
    return current, longest


def _user_scoped_subjects(db: Session, *, user: User) -> list[Subject]:
    """Return user's active saved subjects (from UserSelectedSubject, fallback to progress)."""
    selected_ids = list(
        db.execute(
            select(UserSelectedSubject.subject_id)
            .where(UserSelectedSubject.user_id == user.id)
            .order_by(UserSelectedSubject.priority_order.asc())
        )
        .scalars()
        .all()
    )
    if not selected_ids:
        # Fallback: subjects where user has recorded progress
        prog_sids = list(
            db.execute(
                select(Unit.subject_id)
                .join(Topic, Topic.unit_id == Unit.id)
                .join(UserProgress, UserProgress.topic_id == Topic.id)
                .where(UserProgress.user_id == user.id)
                .distinct()
            )
            .scalars()
            .all()
        )
        selected_ids = prog_sids

    if not selected_ids:
        return []
    unique_ids = list(dict.fromkeys(selected_ids))
    subjs = list(
        db.execute(
            select(Subject)
            .where(Subject.id.in_(unique_ids), Subject.is_archived.is_(False))
            .order_by(Subject.code.asc())
        )
        .scalars()
        .all()
    )
    return subjs


# ---------- G1: Unified Topic Workspace ----------
def get_topic_workspace(db: Session, *, topic_id: uuid.UUID, user: User | None) -> dict[str, Any]:
    """Aggregate read-only topic learning workspace (zero external API or AI quota)."""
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

    subtopics = [
        {
            "id": str(st.id),
            "title": st.title,
            "description": st.description,
            "display_order": st.display_order,
        }
        for st in db.execute(
            select(Subtopic)
            .where(Subtopic.topic_id == topic.id)
            .order_by(Subtopic.display_order.asc())
        )
        .scalars()
        .all()
    ]

    # User-scoped Phase C mapped primary & supplementary resources (empty if signed out)
    primary_out: list[dict[str, Any]] = []
    supp_out: list[dict[str, Any]] = []
    if user is not None:
        rec_rows = list(
            db.execute(
                select(TopicResourceRecommendation)
                .where(
                    TopicResourceRecommendation.user_id == user.id,
                    TopicResourceRecommendation.topic_id == topic.id,
                    TopicResourceRecommendation.resource_id.is_not(None),
                )
                .order_by(TopicResourceRecommendation.rank_order.asc())
            )
            .scalars()
            .all()
        )
        res_ids = {r.resource_id for r in rec_rows if r.resource_id} | {
            r.video_resource_id for r in rec_rows if r.video_resource_id
        }
        res_map = (
            {
                r.id: r
                for r in db.execute(select(Resource).where(Resource.id.in_(res_ids)))
                .scalars()
                .all()
            }
            if res_ids
            else {}
        )
        for rec in rec_rows:
            if rec.resource_id is None:
                continue
            target_res = res_map.get(rec.video_resource_id or rec.resource_id)
            parent_res = res_map.get(rec.resource_id)
            url = target_res.url if target_res else (parent_res.url if parent_res else None)
            item = {
                "resource_id": rec.resource_id,
                "video_resource_id": rec.video_resource_id,
                "role": rec.role,
                "title": target_res.title
                if target_res
                else (parent_res.title if parent_res else None),
                "url": url,
                "clickable_url": _with_youtube_ts(url, rec.timestamp_start_sec),
                "provider": target_res.external_provider
                if target_res
                else (parent_res.external_provider if parent_res else None),
                "language": target_res.language
                if target_res
                else (parent_res.language if parent_res else None),
                "duration_seconds": target_res.duration_seconds if target_res else None,
                "timestamp_start_sec": rec.timestamp_start_sec,
                "discovery_status": rec.discovery_status,
                "match_reason": rec.match_reason,
            }
            if rec.role == "primary":
                primary_out.append(item)
            else:
                supp_out.append(item)

    # Read-only subject-relevant books (zero Google Books / Open Library calls!)
    books_data = book_recommendation_service.get_subject_books(db, subject_id=subject.id, user=user)

    # Coverage & human verification summaries (independent planes)
    ev_rows = list(
        db.execute(
            select(CoverageEvidence).where(
                CoverageEvidence.topic_id == topic.id,
                CoverageEvidence.is_current.is_(True),
                CoverageEvidence.subtopic_id.is_(None),
            )
        )
        .scalars()
        .all()
    )
    cov_counts = {
        "fully_covered": 0,
        "partially_covered": 0,
        "missing": 0,
        "unknown_not_verified": 0,
    }
    hum_counts = {"unverified": 0, "confirmed": 0, "corrected": 0, "disputed": 0}
    for ev in ev_rows:
        cov_counts[ev.effective_coverage_status] = (
            cov_counts.get(ev.effective_coverage_status, 0) + 1
        )
        hum_counts[ev.human_verification_status] = (
            hum_counts.get(ev.human_verification_status, 0) + 1
        )
    if not ev_rows:
        cov_counts["unknown_not_verified"] = 1

    # Personal UserProgress, saved AI study aids, and practice summary (strictly user-scoped)
    prog_out: dict[str, Any] | None = None
    study_aids: list[dict[str, Any]] = []
    q_count = 0
    att_count = 0
    latest_acc: float | None = None

    if user is not None:
        prog = db.execute(
            select(UserProgress).where(
                UserProgress.user_id == user.id,
                UserProgress.topic_id == topic.id,
                UserProgress.subtopic_id.is_(None),
            )
        ).scalar_one_or_none()
        prog_out = (
            {
                "status": prog.status,
                "completion_percent": prog.completion_percent,
                "confidence_self_rating": prog.confidence_self_rating,
                "personal_notes": prog.personal_notes,
                "last_studied_at": prog.last_studied_at.isoformat()
                if prog.last_studied_at
                else None,
                "completed_at": prog.completed_at.isoformat() if prog.completed_at else None,
            }
            if prog is not None
            else {
                "status": "not_started",
                "completion_percent": 0,
                "confidence_self_rating": None,
                "personal_notes": None,
                "last_studied_at": None,
                "completed_at": None,
            }
        )
        study_aids = learning_assistant_service.get_topic_study_aids(
            db, topic_id=topic.id, user=user
        )
        q_count = len(
            learning_assistant_service.list_practice_questions(db, topic_id=topic.id, user=user)
        )
        atts = list(
            db.execute(
                select(PracticeAttempt)
                .where(
                    PracticeAttempt.user_id == user.id,
                    PracticeAttempt.topic_id == topic.id,
                )
                .order_by(desc(PracticeAttempt.submitted_at))
            )
            .scalars()
            .all()
        )
        att_count = len(atts)
        if atts and atts[0].total_questions > 0:
            latest_acc = round((atts[0].score / atts[0].total_questions) * 100.0, 1)

    return {
        "topic_id": topic.id,
        "subject_id": subject.id,
        "subject_code": subject.code,
        "subject_title": subject.title,
        "syllabus_version_id": sv.id,
        "syllabus_visibility": sv.visibility,
        "unit_id": unit.id,
        "unit_number": unit.unit_number,
        "unit_title": unit.title,
        "title": topic.title,
        "description": topic.description,
        "difficulty_level": topic.difficulty_level,
        "estimated_minutes": topic.estimated_minutes,
        "keywords": list(topic.keywords_json or []),
        "subtopics": subtopics,
        "primary_resources": primary_out,
        "supplementary_resources": supp_out,
        "recommended_books": list(books_data.get("recommended_books") or [])[:6],
        "coverage_summary": cov_counts,
        "human_verification_summary": hum_counts,
        "student_progress": prog_out,
        "study_aids": study_aids,
        "practice_question_count": q_count,
        "practice_attempts_count": att_count,
        "latest_practice_accuracy": latest_acc,
        "playback_tracking_supported": False,
        "playback_tracking_note": (
            "External YouTube links do not report reliable playback position. "
            "Study progress and quiz performance are tracked independently."
        ),
    }


# ---------- G4: Smart Revision ----------
def get_revision_suggestions(
    db: Session,
    *,
    user: User,
    subject_id: uuid.UUID | None = None,
    limit: int = 15,
) -> list[dict[str, Any]]:
    """Deterministically rank topics needing revision (zero AI/YouTube calls)."""
    subjs = _user_scoped_subjects(db, user=user)
    if subject_id is not None:
        coverage_analysis_service.assert_subject_coverage_access(
            db, subject_id=subject_id, user=user
        )
        subj_obj = db.get(Subject, subject_id)
        subjs = [subj_obj] if subj_obj is not None else []
    if not subjs:
        return []

    subj_by_id = {s.id: s for s in subjs}
    units = list(
        db.execute(
            select(Unit).where(Unit.subject_id.in_(subj_by_id.keys()), Unit.is_archived.is_(False))
        )
        .scalars()
        .all()
    )
    unit_by_id = {u.id: u for u in units}
    if not unit_by_id:
        return []
    sem_ids = {s.semester_id for s in subjs}
    sem_to_sv = {
        s.id: s.syllabus_version_id
        for s in db.execute(select(Semester).where(Semester.id.in_(sem_ids))).scalars().all()
    }
    topics = list(
        db.execute(
            select(Topic).where(Topic.unit_id.in_(unit_by_id.keys()), Topic.is_archived.is_(False))
        )
        .scalars()
        .all()
    )
    topic_ids = [t.id for t in topics]
    if not topic_ids:
        return []

    prog_map = {
        p.topic_id: p
        for p in db.execute(
            select(UserProgress).where(
                UserProgress.user_id == user.id,
                UserProgress.topic_id.in_(topic_ids),
                UserProgress.subtopic_id.is_(None),
            )
        )
        .scalars()
        .all()
    }
    latest_attempt_map: dict[uuid.UUID, PracticeAttempt] = {}
    for att in (
        db.execute(
            select(PracticeAttempt)
            .where(
                PracticeAttempt.user_id == user.id,
                PracticeAttempt.topic_id.in_(topic_ids),
            )
            .order_by(desc(PracticeAttempt.submitted_at))
        )
        .scalars()
        .all()
    ):
        latest_attempt_map.setdefault(att.topic_id, att)

    pending_rev_tids = set(
        db.execute(
            select(StudyPlanTask.topic_id)
            .join(StudyPlan, StudyPlan.id == StudyPlanTask.study_plan_id)
            .where(
                StudyPlan.user_id == user.id,
                StudyPlan.status == "active",
                StudyPlanTask.topic_id.in_(topic_ids),
                StudyPlanTask.task_type == "revision",
                StudyPlanTask.is_completed.is_(False),
            )
        )
        .scalars()
        .all()
    )

    now_utc = datetime.now(UTC)
    suggestions: list[dict[str, Any]] = []
    for t in topics:
        pr = prog_map.get(t.id)
        att = latest_attempt_map.get(t.id)
        status = pr.status if pr is not None else "not_started"
        conf = pr.confidence_self_rating if pr is not None else None
        last_ts = (pr.last_studied_at or pr.completed_at) if pr is not None else None
        days_since: int | None = None
        if last_ts is not None:
            aware = last_ts if last_ts.tzinfo is not None else last_ts.replace(tzinfo=UTC)
            days_since = max(0, (now_utc - aware).days)
        quiz_acc: float | None = None
        if att is not None and att.total_questions > 0:
            quiz_acc = round((att.score / att.total_questions) * 100.0, 1)

        score = 0
        reasons: list[str] = []
        if status == "needs_revision":
            score += 60
            reasons.append("Flagged as Needs Revision.")
        if conf is not None and conf <= 2:
            score += 40 if conf == 1 else 30
            reasons.append(f"Low self-confidence rating ({conf}/5).")
        if quiz_acc is not None:
            if quiz_acc < 60.0:
                score += 35
                reasons.append(f"Weak latest quiz accuracy ({quiz_acc}%).")
            elif quiz_acc < 75.0:
                score += 20
                reasons.append(f"Moderate quiz accuracy ({quiz_acc}%) — worth reinforcing.")
        if status == "completed" and days_since is not None:
            if days_since >= 14:
                score += 25
                reasons.append(f"Completed {days_since} days ago — scheduled review recommended.")
            elif days_since >= 7:
                score += 12
                reasons.append(f"Completed {days_since} days ago — quick refresher suggested.")

        if score <= 0:
            continue

        unit = unit_by_id[t.unit_id]
        subj = subj_by_id[unit.subject_id]
        suggestions.append(
            {
                "topic_id": t.id,
                "topic_title": t.title,
                "subject_id": subj.id,
                "subject_code": subj.code,
                "subject_title": subj.title,
                "syllabus_version_id": sem_to_sv[subj.semester_id],
                "unit_number": unit.unit_number,
                "unit_title": unit.title,
                "priority_score": score,
                "reasons": reasons,
                "status": status,
                "confidence_self_rating": conf,
                "latest_quiz_accuracy": quiz_acc,
                "last_studied_at": last_ts,
                "days_since_studied": days_since,
                "has_pending_revision_task": t.id in pending_rev_tids,
            }
        )

    suggestions.sort(
        key=lambda x: (
            -x["priority_score"],
            -(x["days_since_studied"] or 0),
            x["subject_code"],
            x["unit_number"],
            x["topic_title"].lower(),
        )
    )
    return suggestions[: max(1, min(50, limit))]


def schedule_revision_task(
    db: Session,
    *,
    user: User,
    study_plan_id: uuid.UUID,
    topic_id: uuid.UUID,
    scheduled_date: date,
    estimated_minutes: int = 30,
    notes: str | None = None,
    confirmed: bool = False,
) -> dict[str, Any]:
    """Explicitly add a revision task to an owned study plan without altering UserProgress."""
    if not confirmed:
        raise AppError(
            code="CONFIRMATION_REQUIRED",
            message=(
                "Explicit confirmation is required before adding a revision task to your "
                "study plan (confirmed=true)."
            ),
            status_code=400,
        )

    plan = study_planner_service._get_owned_plan(db, plan_id=study_plan_id, user=user)
    topic, unit = coverage_analysis_service.assert_topic_coverage_access(
        db, topic_id=topic_id, user=user
    )
    subj = db.get(Subject, unit.subject_id)
    sem = db.get(Semester, subj.semester_id) if subj is not None else None
    if sem is None or sem.syllabus_version_id != plan.syllabus_version_id:
        raise AppError(
            code="TOPIC_NOT_IN_PLAN_SCOPE",
            message="This topic does not belong to the selected study plan's syllabus version.",
            status_code=400,
        )

    # Check subject scope when plan is restricted to specific subjects
    scoped_subject_ids = set(
        db.execute(
            select(StudyPlanSubject.subject_id).where(StudyPlanSubject.study_plan_id == plan.id)
        )
        .scalars()
        .all()
    )
    if not scoped_subject_ids and plan.subject_id is not None:
        scoped_subject_ids = {plan.subject_id}
    if scoped_subject_ids and unit.subject_id not in scoped_subject_ids:
        raise AppError(
            code="TOPIC_NOT_IN_PLAN_SCOPE",
            message="This topic's subject is not included in the selected study plan.",
            status_code=400,
        )

    # Prevent duplicate incomplete revision tasks on the same plan & topic
    dup = db.execute(
        select(StudyPlanTask.id).where(
            StudyPlanTask.study_plan_id == plan.id,
            StudyPlanTask.topic_id == topic.id,
            StudyPlanTask.task_type == "revision",
            StudyPlanTask.is_completed.is_(False),
        )
    ).scalar_one_or_none()
    if dup is not None:
        raise AppError(
            code="DUPLICATE_REVISION_TASK",
            message="An incomplete revision task already exists for this topic in that study plan.",
            status_code=409,
        )

    return study_planner_service.create_task(
        db,
        user=user,
        plan_id=plan.id,
        topic_id=topic.id,
        subtopic_id=None,
        recommended_resource_id=None,
        task_type="revision",
        scheduled_date=scheduled_date,
        week_number=None,
        estimated_minutes=estimated_minutes,
        notes=notes or "Smart Revision scheduled by student.",
    )


# ---------- G5: Learning Analytics ----------
def get_learning_analytics(db: Session, *, user: User, tz_name: str = "UTC") -> dict[str, Any]:
    """Compute factual, recorded-only analytics (never fabricating video watch time)."""
    tz_label, tz = _resolve_tz(tz_name)
    today_local = datetime.now(tz).date()

    subjs = _user_scoped_subjects(db, user=user)
    subj_ids = [s.id for s in subjs]
    units = (
        list(
            db.execute(
                select(Unit)
                .where(Unit.subject_id.in_(subj_ids), Unit.is_archived.is_(False))
                .order_by(Unit.unit_number.asc())
            )
            .scalars()
            .all()
        )
        if subj_ids
        else []
    )
    unit_ids = [u.id for u in units]
    topics = (
        list(
            db.execute(
                select(Topic).where(Topic.unit_id.in_(unit_ids), Topic.is_archived.is_(False))
            )
            .scalars()
            .all()
        )
        if unit_ids
        else []
    )
    topic_ids = [t.id for t in topics]

    all_user_progs = list(
        db.execute(
            select(UserProgress).where(
                UserProgress.user_id == user.id,
                UserProgress.subtopic_id.is_(None),
            )
        )
        .scalars()
        .all()
    )
    prog_by_topic = {p.topic_id: p for p in all_user_progs}

    topics_by_unit: dict[uuid.UUID, list[Topic]] = {}
    for t in topics:
        topics_by_unit.setdefault(t.unit_id, []).append(t)
    units_by_subj: dict[uuid.UUID, list[Unit]] = {}
    for u in units:
        units_by_subj.setdefault(u.subject_id, []).append(u)

    subj_analytics: list[dict[str, Any]] = []
    tot_c = tot_ip = tot_nr = tot_ns = 0
    for s in subjs:
        sc = sip = snr = sns = 0
        u_out: list[dict[str, Any]] = []
        for u in units_by_subj.get(s.id, []):
            ut = topics_by_unit.get(u.id, [])
            uc = uip = unr = uns = 0
            for t in ut:
                st = prog_by_topic[t.id].status if t.id in prog_by_topic else "not_started"
                if st == "completed":
                    uc += 1
                elif st == "in_progress":
                    uip += 1
                elif st == "needs_revision":
                    unr += 1
                else:
                    uns += 1
            ut_total = len(ut)
            sc += uc
            sip += uip
            snr += unr
            sns += uns
            u_out.append(
                {
                    "unit_id": u.id,
                    "unit_number": u.unit_number,
                    "unit_title": u.title,
                    "total_topics": ut_total,
                    "completed_topics": uc,
                    "in_progress_topics": uip,
                    "needs_revision_topics": unr,
                    "not_started_topics": uns,
                    "completion_percent": round((uc / ut_total) * 100.0, 1)
                    if ut_total > 0
                    else 0.0,
                }
            )
        stotal = sc + sip + snr + sns
        tot_c += sc
        tot_ip += sip
        tot_nr += snr
        tot_ns += sns
        subj_analytics.append(
            {
                "subject_id": s.id,
                "subject_code": s.code,
                "subject_title": s.title,
                "total_topics": stotal,
                "completed_topics": sc,
                "in_progress_topics": sip,
                "needs_revision_topics": snr,
                "not_started_topics": sns,
                "completion_percent": round((sc / stotal) * 100.0, 1) if stotal > 0 else 0.0,
                "units": u_out,
            }
        )

    # Planner workload (own plans only)
    tasks = list(
        db.execute(
            select(StudyPlanTask)
            .join(StudyPlan, StudyPlan.id == StudyPlanTask.study_plan_id)
            .where(StudyPlan.user_id == user.id)
        )
        .scalars()
        .all()
    )
    planned_min = sum(int(tk.estimated_minutes) for tk in tasks)
    completed_min = sum(int(tk.estimated_minutes) for tk in tasks if tk.is_completed)
    completed_tasks = sum(1 for tk in tasks if tk.is_completed)
    overdue_tasks = sum(
        1 for tk in tasks if not tk.is_completed and tk.scheduled_date < today_local
    )

    # Active study days vs consecutive streaks (from real recorded timestamps ONLY)
    active_dates: set[date] = set()
    for p in all_user_progs:
        d1 = _to_local_date(p.last_studied_at, tz)
        d2 = _to_local_date(p.completed_at, tz)
        if d1 is not None:
            active_dates.add(d1)
        if d2 is not None:
            active_dates.add(d2)
    for tk in tasks:
        dc = _to_local_date(tk.completed_at, tz)
        if dc is not None:
            active_dates.add(dc)

    attempts = list(
        db.execute(
            select(PracticeAttempt)
            .where(PracticeAttempt.user_id == user.id)
            .order_by(PracticeAttempt.submitted_at.asc())
        )
        .scalars()
        .all()
    )
    daily_buckets: dict[str, dict[str, int]] = {}
    acc_values: list[float] = []
    for att in attempts:
        ad = _to_local_date(att.submitted_at, tz)
        if ad is not None:
            active_dates.add(ad)
            day_key = ad.isoformat()
            bucket = daily_buckets.setdefault(
                day_key, {"score": 0, "total_questions": 0, "attempts_count": 0}
            )
            bucket["score"] += int(att.score)
            bucket["total_questions"] += int(att.total_questions)
            bucket["attempts_count"] += 1
        acc = round((att.score / att.total_questions) * 100.0, 1) if att.total_questions else 0.0
        acc_values.append(acc)

    # Daily weighted accuracy: total correct answers / total questions per local calendar date.
    trend: list[dict[str, Any]] = []
    for day_key in sorted(daily_buckets.keys()):
        b = daily_buckets[day_key]
        tq = b["total_questions"]
        trend.append(
            {
                "submitted_date": day_key,
                "score": b["score"],
                "total_questions": tq,
                "attempts_count": b["attempts_count"],
                "accuracy_percent": round((b["score"] / tq) * 100.0, 1) if tq > 0 else 0.0,
            }
        )

    cur_streak, long_streak = _compute_streaks(active_dates, today_local)
    total_topics = len(topic_ids)

    return {
        "timezone": tz_label,
        "total_subjects": len(subjs),
        "total_topics": total_topics,
        "completed_topics": tot_c,
        "in_progress_topics": tot_ip,
        "needs_revision_topics": tot_nr,
        "not_started_topics": tot_ns,
        "overall_completion_percent": round((tot_c / total_topics) * 100.0, 1)
        if total_topics > 0
        else 0.0,
        "planned_minutes_total": planned_min,
        "completed_minutes_total": completed_min,
        "remaining_minutes_total": max(0, planned_min - completed_min),
        "planned_tasks_total": len(tasks),
        "completed_tasks_total": completed_tasks,
        "overdue_tasks_count": overdue_tasks,
        "active_study_days": len(active_dates),
        "active_dates": sorted(d.isoformat() for d in active_dates),
        "current_streak_days": cur_streak,
        "longest_streak_days": long_streak,
        "practice_attempts_total": len(attempts),
        "average_quiz_accuracy": round(sum(acc_values) / len(acc_values), 1)
        if acc_values
        else None,
        "accuracy_trend": trend[-15:],
        "subjects": subj_analytics,
        "playback_tracking_supported": False,
        "analytics_note": (
            "Analytics reflect recorded study plans, manual topic progress, and quiz attempts "
            "only. External YouTube watch time and playback position are not tracked or fabricated."
        ),
    }


# ---------- G6: Next Best Action Recommendations ----------
def get_next_recommendations(db: Session, *, user: User, limit: int = 8) -> list[dict[str, Any]]:
    """Deterministically recommend what to study next (zero AI/YouTube calls)."""
    subjs = _user_scoped_subjects(db, user=user)
    if not subjs:
        return []
    subj_by_id = {s.id: s for s in subjs}
    units = list(
        db.execute(
            select(Unit)
            .where(Unit.subject_id.in_(subj_by_id.keys()), Unit.is_archived.is_(False))
            .order_by(Unit.unit_number.asc())
        )
        .scalars()
        .all()
    )
    unit_by_id = {u.id: u for u in units}
    if not unit_by_id:
        return []
    topics = list(
        db.execute(
            select(Topic)
            .where(Topic.unit_id.in_(unit_by_id.keys()), Topic.is_archived.is_(False))
            .order_by(Topic.display_order.asc(), Topic.title.asc())
        )
        .scalars()
        .all()
    )
    topic_ids = [t.id for t in topics]
    if not topic_ids:
        return []

    prog_map = {
        p.topic_id: p
        for p in db.execute(
            select(UserProgress).where(
                UserProgress.user_id == user.id,
                UserProgress.topic_id.in_(topic_ids),
                UserProgress.subtopic_id.is_(None),
            )
        )
        .scalars()
        .all()
    }
    today_utc = datetime.now(UTC).date()
    overdue_by_topic: dict[uuid.UUID, StudyPlanTask] = {}
    for tk in (
        db.execute(
            select(StudyPlanTask)
            .join(StudyPlan, StudyPlan.id == StudyPlanTask.study_plan_id)
            .where(
                StudyPlan.user_id == user.id,
                StudyPlan.status == "active",
                StudyPlanTask.topic_id.in_(topic_ids),
                StudyPlanTask.is_completed.is_(False),
                StudyPlanTask.scheduled_date < today_utc,
            )
            .order_by(StudyPlanTask.scheduled_date.asc())
        )
        .scalars()
        .all()
    ):
        overdue_by_topic.setdefault(tk.topic_id, tk)

    weak_quiz_map: dict[uuid.UUID, float] = {}
    for att in (
        db.execute(
            select(PracticeAttempt)
            .where(
                PracticeAttempt.user_id == user.id,
                PracticeAttempt.topic_id.in_(topic_ids),
            )
            .order_by(desc(PracticeAttempt.submitted_at))
        )
        .scalars()
        .all()
    ):
        if att.topic_id not in weak_quiz_map and att.total_questions > 0:
            weak_quiz_map[att.topic_id] = round((att.score / att.total_questions) * 100.0, 1)

    rec_by_topic: dict[uuid.UUID, TopicResourceRecommendation] = {}
    for rec in (
        db.execute(
            select(TopicResourceRecommendation)
            .where(
                TopicResourceRecommendation.user_id == user.id,
                TopicResourceRecommendation.topic_id.in_(topic_ids),
                TopicResourceRecommendation.resource_id.is_not(None),
            )
            .order_by(TopicResourceRecommendation.rank_order.asc())
        )
        .scalars()
        .all()
    ):
        # Prefer primary role over supplementary
        prev = rec_by_topic.get(rec.topic_id)
        if prev is None or (prev.role != "primary" and rec.role == "primary"):
            rec_by_topic[rec.topic_id] = rec

    lookup_rids = {
        r.video_resource_id or r.resource_id
        for r in rec_by_topic.values()
        if (r.video_resource_id or r.resource_id)
    }
    res_map = (
        {
            r.id: r
            for r in db.execute(select(Resource).where(Resource.id.in_(lookup_rids)))
            .scalars()
            .all()
        }
        if lookup_rids
        else {}
    )

    items: list[dict[str, Any]] = []
    for t in topics:
        pr = prog_map.get(t.id)
        status = pr.status if pr is not None else "not_started"
        conf = pr.confidence_self_rating if pr is not None else None
        overdue_tk = overdue_by_topic.get(t.id)
        quiz_acc = weak_quiz_map.get(t.id)
        rec = rec_by_topic.get(t.id)

        # Skip healthy completed topics (handled by Smart Revision if stale!)
        if (
            status == "completed"
            and overdue_tk is None
            and (conf is None or conf >= 3)
            and (quiz_acc is None or quiz_acc >= 60.0)
        ):
            continue

        if overdue_tk is not None:
            score, code = 100, "overdue_task"
            rationale = f"Overdue planner task (due {overdue_tk.scheduled_date.isoformat()})."
        elif status == "needs_revision":
            score, code = 90, "needs_revision"
            rationale = "Flagged as Needs Revision in your study progress."
        elif quiz_acc is not None and quiz_acc < 60.0:
            score, code = 85, "weak_quiz"
            rationale = f"Weak latest quiz performance ({quiz_acc}%) — review and re-practice."
        elif conf is not None and conf <= 2:
            score, code = 80, "low_confidence"
            rationale = f"Low self-confidence rating ({conf}/5)."
        elif status == "in_progress":
            score, code = 70, "in_progress"
            rationale = "Currently in progress — finish this topic next."
        else:
            unit = unit_by_id[t.unit_id]
            score = max(10, 60 - (unit.unit_number * 3))
            code = "next_pending"
            rationale = f"Next pending syllabus topic in Unit {unit.unit_number}."

        if rec is not None:
            score += 5

        target_res = res_map.get(rec.video_resource_id or rec.resource_id) if rec else None
        unit = unit_by_id[t.unit_id]
        subj = subj_by_id[unit.subject_id]
        items.append(
            {
                "topic_id": t.id,
                "topic_title": t.title,
                "subject_id": subj.id,
                "subject_code": subj.code,
                "subject_title": subj.title,
                "unit_number": unit.unit_number,
                "unit_title": unit.title,
                "priority_score": score,
                "reason_code": code,
                "rationale": rationale,
                "has_saved_resource": rec is not None,
                "primary_video_title": target_res.title if target_res else None,
                "primary_video_url": _with_youtube_ts(target_res.url, rec.timestamp_start_sec)
                if target_res and rec
                else None,
                "recommended_timestamp_sec": rec.timestamp_start_sec if rec else None,
                "overdue_task_id": overdue_tk.id if overdue_tk else None,
                "action_url": f"/subjects/{subj.id}/topics/{t.id}",
            }
        )

    items.sort(
        key=lambda x: (
            -x["priority_score"],
            x["subject_code"],
            x["unit_number"],
            x["topic_title"].lower(),
        )
    )
    return items[: max(1, min(20, limit))]
