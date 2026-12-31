"""Personalised study planner: real-syllabus scheduling, optional AI tips, full CRUD.

Strict invariants:
- Plans use ONLY genuine syllabus topics and real linked `resource_topics` (never fabricated).
- AI suggestions (`generation_meta_json`) are clearly separated from manual student edits
  (`manual_edits_count`, `version_number`).
- Gracefully degrades when GEMINI_API_KEY is unset or quota-exceeded.
- Strict ownership enforcement on every read/write/delete (IDOR returns 404).
- Never modifies AI `coverage_evidence` or silently overwrites `user_progress`.
"""

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.exceptions import AppError
from app.models.academic import Semester, Subject, SyllabusVersion, Topic, Unit
from app.models.learning_path import TopicResourceRecommendation, UserSelectedSubject
from app.models.planner import StudyPlan, StudyPlanSubject, StudyPlanTask, UserProgress
from app.models.resource import Resource, ResourceTopic
from app.models.user import User
from app.schemas.planner import AIStudyTipsOutput
from app.services import integrity
from app.services.ai import base_llm_client

_DEFAULT_MINUTES_BY_DIFF = {
    "beginner": 75,
    "balanced": 60,
    "intensive": 45,
}
_AI_TIPS_SYSTEM_PROMPT = (
    "You are an academic study planner coach. Provide concise pacing, prioritization, and "
    "revision advice strictly for the listed syllabus subjects and schedule parameters. "
    "Do NOT invent video titles, book editions, URLs, or new syllabus topics."
)


def _check_syllabus_access(
    db: Session, *, syllabus_version_id: uuid.UUID, user: User
) -> SyllabusVersion:
    sv = db.get(SyllabusVersion, syllabus_version_id)
    if sv is None or sv.is_archived:
        raise AppError(code="NOT_FOUND", message="Syllabus version not found.", status_code=404)
    if sv.visibility != "public_official" and user.role != "admin" and sv.owner_user_id != user.id:
        raise AppError(code="NOT_FOUND", message="Syllabus version not found.", status_code=404)
    return sv


def _get_owned_plan(db: Session, *, plan_id: uuid.UUID, user: User) -> StudyPlan:
    plan = db.get(StudyPlan, plan_id)
    if plan is None:
        raise AppError(code="NOT_FOUND", message="Study plan not found.", status_code=404)
    if user.role != "admin" and plan.user_id != user.id:
        raise AppError(code="NOT_FOUND", message="Study plan not found.", status_code=404)
    return plan


def _pick_real_recommended_resource(
    db: Session,
    *,
    user_id: uuid.UUID,
    topic_id: uuid.UUID,
    preferred_language: str,
) -> dict[str, Any]:
    """Prefer saved Phase C recommendation (zero quota), else existing ResourceTopic link."""
    rec = (
        db.execute(
            select(TopicResourceRecommendation)
            .where(
                TopicResourceRecommendation.user_id == user_id,
                TopicResourceRecommendation.topic_id == topic_id,
                TopicResourceRecommendation.preferred_language == preferred_language,
                TopicResourceRecommendation.resource_id.is_not(None),
            )
            .order_by(
                # primary before supplementary, verified before unverified
                TopicResourceRecommendation.role.asc(),
                TopicResourceRecommendation.rank_order.asc(),
            )
            .limit(1)
        )
        .scalars()
        .first()
    )
    if rec is not None and rec.resource_id is not None:
        return {
            "resource_id": rec.resource_id,
            "video_resource_id": rec.video_resource_id,
            "timestamp_sec": rec.timestamp_start_sec,
            "role": rec.role,
        }

    rows = db.execute(
        select(Resource, ResourceTopic)
        .join(ResourceTopic, ResourceTopic.resource_id == Resource.id)
        .where(
            ResourceTopic.topic_id == topic_id,
            ResourceTopic.subtopic_id.is_(None),
            Resource.is_active.is_(True),
        )
    ).all()
    if not rows:
        return {
            "resource_id": None,
            "video_resource_id": None,
            "timestamp_sec": None,
            "role": None,
        }

    def _rank(pair: tuple[Resource, ResourceTopic]) -> tuple[int, int, int, float]:
        res, rt = pair
        lang_match = (
            0 if (preferred_language == "both" or res.language == preferred_language) else 1
        )
        ver_rank = (
            0
            if rt.human_verification_status == "verified"
            else (1 if res.verification_status == "verified" else 2)
        )
        free_rank = 0 if res.cost_type == "free" else 1
        return (lang_match, ver_rank, free_rank, -float(rt.relevance_score))

    rows.sort(key=_rank)
    return {
        "resource_id": rows[0][0].id,
        "video_resource_id": None,
        "timestamp_sec": None,
        "role": None,
    }


def _maybe_generate_ai_tips(
    db: Session,
    *,
    subject_labels: list[str],
    topic_count: int,
    daily_hours: Decimal,
    total_days: int,
    difficulty: str,
    use_ai_tips: bool,
) -> tuple[str, dict[str, Any] | None]:
    if not use_ai_tips:
        return "disabled_by_user", None
    if not get_settings().gemini_api_key:
        return "skipped_gemini_unconfigured", None
    try:
        user_prompt = (
            f"SUBJECTS: {', '.join(subject_labels[:12])}\n"
            f"TOPIC_COUNT: {topic_count}\n"
            f"DAILY_STUDY_HOURS: {daily_hours}\n"
            f"DAYS_AVAILABLE: {total_days}\n"
            f"DIFFICULTY_PREFERENCE: {difficulty}\n"
            "Return concise JSON pacing/revision tips without inventing topics or resources."
        )
        tips, meta = base_llm_client.generate_structured_json(
            db,
            system_prompt=_AI_TIPS_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            output_schema=AIStudyTipsOutput,
            prompt_version="study_tips_v1",
            cache_ttl_hours=72,
        )
        return "generated", {**tips.model_dump(), "model": meta.get("model")}
    except AppError as exc:
        return f"unavailable_{exc.code.lower()}", None


def _available_study_dates(
    start_date: date, target_completion_date: date, allowed_days: set[int]
) -> list[date]:
    days: list[date] = []
    cur = start_date
    while cur <= target_completion_date:
        if cur.weekday() in allowed_days:
            days.append(cur)
        cur += timedelta(days=1)
    # Fallback safely to start_date if user picked a weekday absent in a very short window
    return days if days else [start_date]


def generate_study_plan(
    db: Session,
    *,
    user: User,
    syllabus_version_id: uuid.UUID,
    subject_id: uuid.UUID | None,
    subject_ids: list[uuid.UUID] | None = None,
    title: str,
    daily_study_hours: Decimal,
    hours_mode: str = "daily",
    weekly_study_hours: Decimal | None = None,
    study_days_of_week: list[int] | None = None,
    start_date: date,
    target_completion_date: date,
    preferred_language: str,
    difficulty_preference: str,
    priority_subject_ids: list[uuid.UUID],
    include_revision_and_buffer: bool = True,
    exclude_completed_topics: bool = True,
    use_ai_tips: bool = True,
) -> dict[str, Any]:
    """Generate a real syllabus-backed study plan with multi-subject & weekly support."""
    _check_syllabus_access(db, syllabus_version_id=syllabus_version_id, user=user)
    if target_completion_date < start_date:
        raise AppError(
            code="INVALID_DATE_RANGE",
            message="target_completion_date must be on or after start_date.",
            status_code=400,
        )

    sem_ids = list(
        db.execute(select(Semester.id).where(Semester.syllabus_version_id == syllabus_version_id))
        .scalars()
        .all()
    )
    subj_stmt = select(Subject).where(
        Subject.semester_id.in_(sem_ids), Subject.is_archived.is_(False)
    )
    if subject_ids:
        subj_stmt = subj_stmt.where(Subject.id.in_(list(dict.fromkeys(subject_ids))))
    elif subject_id is not None:
        subj_stmt = subj_stmt.where(Subject.id == subject_id)
    else:
        # Default to user's saved selected subjects for this syllabus version when present
        saved_ids = list(
            db.execute(
                select(UserSelectedSubject.subject_id).where(
                    UserSelectedSubject.user_id == user.id,
                    UserSelectedSubject.syllabus_version_id == syllabus_version_id,
                )
            )
            .scalars()
            .all()
        )
        if saved_ids:
            subj_stmt = subj_stmt.where(Subject.id.in_(saved_ids))

    subjects = list(db.execute(subj_stmt.order_by(Subject.code.asc())).scalars().all())
    if not subjects:
        raise AppError(
            code="NO_SUBJECTS_AVAILABLE",
            message="No subjects were found for the selected syllabus scope.",
            status_code=400,
        )

    # Order subjects putting student's priority subjects first
    priority_map = {sid: idx for idx, sid in enumerate(priority_subject_ids)}
    subjects.sort(key=lambda s: (priority_map.get(s.id, 10_000), s.code))
    subject_order = {s.id: idx for idx, s in enumerate(subjects)}
    subject_by_id = {s.id: s for s in subjects}

    units = list(
        db.execute(
            select(Unit)
            .where(Unit.subject_id.in_(subject_by_id.keys()), Unit.is_archived.is_(False))
            .order_by(Unit.unit_number.asc())
        )
        .scalars()
        .all()
    )
    unit_by_id = {u.id: u for u in units}
    all_topics = (
        list(
            db.execute(
                select(Topic).where(
                    Topic.unit_id.in_(unit_by_id.keys()), Topic.is_archived.is_(False)
                )
            )
            .scalars()
            .all()
        )
        if unit_by_id
        else []
    )
    if not all_topics:
        raise AppError(
            code="NO_TOPICS_AVAILABLE",
            message="No syllabus topics exist yet under the selected subject/syllabus.",
            status_code=400,
        )

    # Exclude already-completed topics unless student explicitly chooses to revise them
    completed_topic_ids: set[uuid.UUID] = set()
    if exclude_completed_topics:
        completed_topic_ids = set(
            db.execute(
                select(UserProgress.topic_id).where(
                    UserProgress.user_id == user.id,
                    UserProgress.topic_id.in_([t.id for t in all_topics]),
                    UserProgress.subtopic_id.is_(None),
                    UserProgress.status == "completed",
                )
            )
            .scalars()
            .all()
        )
    topics = [t for t in all_topics if t.id not in completed_topic_ids]
    if not topics:
        raise AppError(
            code="ALL_TOPICS_COMPLETED",
            message=(
                "All topics in the selected scope are already completed. "
                "Enable revision scheduling to build a revision plan."
            ),
            status_code=400,
        )

    topics.sort(
        key=lambda t: (
            subject_order[unit_by_id[t.unit_id].subject_id],
            unit_by_id[t.unit_id].unit_number,
            t.display_order,
            t.title,
        )
    )

    clean_days = (
        sorted({int(d) for d in study_days_of_week if 0 <= int(d) <= 6})
        if study_days_of_week
        else [0, 1, 2, 3, 4, 5, 6]
    )
    if not clean_days:
        clean_days = [0, 1, 2, 3, 4, 5, 6]

    allowed_dates = _available_study_dates(start_date, target_completion_date, set(clean_days))
    total_days = len(allowed_dates)
    if hours_mode == "weekly" and weekly_study_hours is not None:
        effective_daily_hours = Decimal(
            f"{min(16.0, float(weekly_study_hours) / max(1, len(clean_days))):.2f}"
        )
    else:
        effective_daily_hours = daily_study_hours
    daily_minutes_cap = max(30, int(float(effective_daily_hours) * 60))
    default_mins = _DEFAULT_MINUTES_BY_DIFF.get(difficulty_preference, 60)

    scheduled_items: list[dict[str, Any]] = []
    current_day_idx = 0
    used_today = 0

    def _schedule_one(
        *,
        topic_id: uuid.UUID,
        task_type: str,
        minutes: int,
        rec_info: dict[str, Any],
        note: str | None,
    ) -> None:
        nonlocal current_day_idx, used_today
        if used_today > 0 and used_today + minutes > daily_minutes_cap:
            current_day_idx = min(total_days - 1, current_day_idx + 1)
            used_today = 0
        sched_date = allowed_dates[current_day_idx]
        week_num = max(1, ((sched_date - start_date).days // 7) + 1)
        scheduled_items.append(
            {
                "topic_id": topic_id,
                "recommended_resource_id": rec_info["resource_id"],
                "recommended_video_resource_id": rec_info["video_resource_id"],
                "recommended_timestamp_sec": rec_info["timestamp_sec"],
                "resource_role": rec_info["role"],
                "task_type": task_type,
                "scheduled_date": sched_date,
                "week_number": week_num,
                "estimated_minutes": minutes,
                "notes": note,
            }
        )
        used_today += minutes

    total_required_minutes = 0
    empty_rec = {
        "resource_id": None,
        "video_resource_id": None,
        "timestamp_sec": None,
        "role": None,
    }
    for idx, topic in enumerate(topics, start=1):
        learn_mins = int(topic.estimated_minutes or default_mins)
        rec_info = _pick_real_recommended_resource(
            db,
            user_id=user.id,
            topic_id=topic.id,
            preferred_language=preferred_language,
        )
        _schedule_one(
            topic_id=topic.id,
            task_type="learn",
            minutes=learn_mins,
            rec_info=rec_info,
            note="Study syllabus topic using your saved learning-path resource."
            if rec_info["resource_id"]
            else "No resource linked yet — discover or attach compliant material.",
        )
        total_required_minutes += learn_mins

        if include_revision_and_buffer and idx % 3 == 0:
            rev_mins = max(25, int(learn_mins * 0.5))
            _schedule_one(
                topic_id=topic.id,
                task_type="revision",
                minutes=rev_mins,
                rec_info=rec_info,
                note="Spaced revision checkpoint across the last 3 topics.",
            )
            total_required_minutes += rev_mins

    if include_revision_and_buffer and topics:
        buf_mins = 45 if difficulty_preference != "intensive" else 30
        _schedule_one(
            topic_id=topics[-1].id,
            task_type="buffer",
            minutes=buf_mins,
            rec_info=empty_rec,
            note="Buffer & mock-exam recap slot before target completion date.",
        )
        total_required_minutes += buf_mins

    total_capacity_minutes = total_days * daily_minutes_cap
    over_capacity = total_required_minutes > total_capacity_minutes

    ai_status, ai_tips = _maybe_generate_ai_tips(
        db,
        subject_labels=[f"{s.code} {s.title}" for s in subjects],
        topic_count=len(topics),
        daily_hours=effective_daily_hours,
        total_days=total_days,
        difficulty=difficulty_preference,
        use_ai_tips=use_ai_tips,
    )

    single_subject_id = subjects[0].id if len(subjects) == 1 else None
    plan = StudyPlan(
        user_id=user.id,
        syllabus_version_id=syllabus_version_id,
        subject_id=single_subject_id,
        title=title.strip(),
        daily_study_hours=effective_daily_hours,
        hours_mode=hours_mode,
        weekly_study_hours=weekly_study_hours if hours_mode == "weekly" else None,
        study_days_of_week=clean_days,
        start_date=start_date,
        target_completion_date=target_completion_date,
        preferred_language=preferred_language,
        difficulty_preference=difficulty_preference,
        status="active",
        version_number=1,
        generation_meta_json={
            "generator": "deterministic_scheduler_v2",
            "origin": "ai_suggested",
            "manual_edits_count": 0,
            "excluded_completed_count": len(completed_topic_ids),
            "priority_subject_ids": [str(s) for s in priority_subject_ids],
            "total_required_minutes": total_required_minutes,
            "total_capacity_minutes": total_capacity_minutes,
            "warning_over_capacity": over_capacity,
            "ai_advice_status": ai_status,
            "ai_tips": ai_tips,
        },
    )
    db.add(plan)
    db.flush()

    for p_idx, subj in enumerate(subjects):
        db.add(
            StudyPlanSubject(
                study_plan_id=plan.id,
                subject_id=subj.id,
                priority_order=p_idx,
            )
        )

    for order_idx, item in enumerate(scheduled_items):
        db.add(
            StudyPlanTask(
                study_plan_id=plan.id,
                topic_id=item["topic_id"],
                recommended_resource_id=item["recommended_resource_id"],
                recommended_video_resource_id=item["recommended_video_resource_id"],
                recommended_timestamp_sec=item["recommended_timestamp_sec"],
                resource_role=item["resource_role"],
                task_type=item["task_type"],
                task_status="pending",
                scheduled_date=item["scheduled_date"],
                week_number=item["week_number"],
                estimated_minutes=item["estimated_minutes"],
                is_completed=False,
                display_order=order_idx,
                notes=item["notes"],
            )
        )
    db.commit()
    return get_study_plan_detail(db, user=user, plan_id=plan.id)


def _summarize_plan(db: Session, plan: StudyPlan) -> dict[str, Any]:
    today = date.today()
    rows = list(
        db.execute(select(StudyPlanTask).where(StudyPlanTask.study_plan_id == plan.id))
        .scalars()
        .all()
    )
    total = len(rows)
    done = sum(1 for r in rows if r.is_completed)
    in_prog = sum(1 for r in rows if r.task_status == "in_progress")
    pending = sum(1 for r in rows if r.task_status == "pending")
    overdue = sum(1 for r in rows if not r.is_completed and r.scheduled_date < today)
    mins = sum(r.estimated_minutes for r in rows)
    rem_mins = sum(r.estimated_minutes for r in rows if not r.is_completed)

    subj_rows = db.execute(
        select(StudyPlanSubject.subject_id, Subject.code)
        .join(Subject, Subject.id == StudyPlanSubject.subject_id)
        .where(StudyPlanSubject.study_plan_id == plan.id)
        .order_by(StudyPlanSubject.priority_order.asc(), Subject.code.asc())
    ).all()
    return {
        "id": plan.id,
        "user_id": plan.user_id,
        "syllabus_version_id": plan.syllabus_version_id,
        "subject_id": plan.subject_id,
        "subject_ids": [r[0] for r in subj_rows],
        "subject_codes": [r[1] for r in subj_rows],
        "title": plan.title,
        "daily_study_hours": plan.daily_study_hours,
        "hours_mode": plan.hours_mode,
        "weekly_study_hours": plan.weekly_study_hours,
        "study_days_of_week": plan.study_days_of_week,
        "start_date": plan.start_date,
        "target_completion_date": plan.target_completion_date,
        "preferred_language": plan.preferred_language,
        "difficulty_preference": plan.difficulty_preference,
        "status": plan.status,
        "version_number": plan.version_number,
        "generation_meta_json": plan.generation_meta_json,
        "total_tasks": total,
        "completed_tasks": done,
        "in_progress_tasks": in_prog,
        "pending_tasks": pending,
        "overdue_tasks": overdue,
        "completion_percent": round((done / total) * 100, 1) if total > 0 else 0.0,
        "total_estimated_minutes": mins,
        "remaining_estimated_minutes": rem_mins,
        "created_at": plan.created_at,
        "updated_at": plan.updated_at,
    }


def list_study_plans(db: Session, *, user: User) -> list[dict[str, Any]]:
    plans = list(
        db.execute(
            select(StudyPlan)
            .where(StudyPlan.user_id == user.id)
            .order_by(desc(StudyPlan.updated_at))
        )
        .scalars()
        .all()
    )
    return [_summarize_plan(db, p) for p in plans]


def get_study_plan_detail(db: Session, *, user: User, plan_id: uuid.UUID) -> dict[str, Any]:
    plan = _get_owned_plan(db, plan_id=plan_id, user=user)
    summary = _summarize_plan(db, plan)

    rows = db.execute(
        select(StudyPlanTask, Topic, Unit, Subject)
        .join(Topic, Topic.id == StudyPlanTask.topic_id)
        .join(Unit, Unit.id == Topic.unit_id)
        .join(Subject, Subject.id == Unit.subject_id)
        .where(StudyPlanTask.study_plan_id == plan.id)
        .order_by(
            StudyPlanTask.week_number.asc(),
            StudyPlanTask.scheduled_date.asc(),
            StudyPlanTask.display_order.asc(),
        )
    ).all()

    res_ids = {
        rid
        for tk, *_ in rows
        for rid in (tk.recommended_resource_id, tk.recommended_video_resource_id)
        if rid is not None
    }
    res_by_id = (
        {
            r.id: r
            for r in db.execute(select(Resource).where(Resource.id.in_(res_ids))).scalars().all()
        }
        if res_ids
        else {}
    )

    today = date.today()
    edited_task_ids = set((plan.generation_meta_json or {}).get("edited_task_ids", []))
    tasks_out: list[dict[str, Any]] = []
    weeks_agg: dict[int, dict[str, Any]] = {}

    for tk, topic, unit, subj in rows:
        rec = res_by_id.get(tk.recommended_resource_id) if tk.recommended_resource_id else None
        vid = (
            res_by_id.get(tk.recommended_video_resource_id)
            if tk.recommended_video_resource_id
            else None
        )
        vid_url = vid.url if vid else None
        if vid_url and tk.recommended_timestamp_sec and "youtube.com/watch" in vid_url:
            sep = "&" if "?" in vid_url else "?"
            vid_url = f"{vid_url}{sep}t={int(tk.recommended_timestamp_sec)}s"
        tasks_out.append(
            {
                "id": tk.id,
                "study_plan_id": tk.study_plan_id,
                "topic_id": tk.topic_id,
                "topic_title": topic.title,
                "unit_number": unit.unit_number,
                "unit_title": unit.title,
                "subject_id": subj.id,
                "subject_code": subj.code,
                "subject_title": subj.title,
                "subtopic_id": tk.subtopic_id,
                "recommended_resource_id": tk.recommended_resource_id,
                "recommended_resource_title": rec.title if rec else None,
                "recommended_resource_url": rec.url if rec else None,
                "recommended_resource_cost_type": rec.cost_type if rec else None,
                "recommended_video_resource_id": tk.recommended_video_resource_id,
                "recommended_video_title": vid.title if vid else None,
                "recommended_video_url": vid_url,
                "recommended_timestamp_sec": tk.recommended_timestamp_sec,
                "resource_role": tk.resource_role,
                "task_type": tk.task_type,
                "task_status": tk.task_status,
                "scheduled_date": tk.scheduled_date,
                "week_number": tk.week_number,
                "estimated_minutes": tk.estimated_minutes,
                "is_completed": tk.is_completed,
                "is_overdue": (not tk.is_completed and tk.scheduled_date < today),
                "completed_at": tk.completed_at,
                "display_order": tk.display_order,
                "notes": tk.notes,
                "is_student_edited": str(tk.id) in edited_task_ids,
            }
        )
        wk = weeks_agg.setdefault(
            tk.week_number,
            {
                "week_number": tk.week_number,
                "total_tasks": 0,
                "completed_tasks": 0,
                "total_minutes": 0,
            },
        )
        wk["total_tasks"] += 1
        wk["total_minutes"] += tk.estimated_minutes
        if tk.is_completed:
            wk["completed_tasks"] += 1

    return {
        **summary,
        "tasks": tasks_out,
        "weeks_summary": [weeks_agg[k] for k in sorted(weeks_agg.keys())],
    }


def _mark_manual_edit(plan: StudyPlan, task_id: uuid.UUID | None = None) -> None:
    meta = dict(plan.generation_meta_json or {})
    meta["manual_edits_count"] = int(meta.get("manual_edits_count", 0)) + 1
    if task_id is not None:
        edited = list(meta.get("edited_task_ids", []))
        if str(task_id) not in edited:
            edited.append(str(task_id))
        meta["edited_task_ids"] = edited
    plan.generation_meta_json = meta


def update_study_plan(
    db: Session,
    *,
    user: User,
    plan_id: uuid.UUID,
    updates: dict[str, Any],
) -> dict[str, Any]:
    plan = _get_owned_plan(db, plan_id=plan_id, user=user)
    new_target = updates.get("target_completion_date")
    if new_target is not None and new_target < plan.start_date:
        raise AppError(
            code="INVALID_DATE_RANGE",
            message="target_completion_date must be on or after start_date.",
            status_code=400,
        )
    for field in (
        "title",
        "daily_study_hours",
        "hours_mode",
        "weekly_study_hours",
        "study_days_of_week",
        "target_completion_date",
        "preferred_language",
        "difficulty_preference",
        "status",
    ):
        if field in updates and updates[field] is not None:
            setattr(plan, field, updates[field])
    plan.version_number += 1
    _mark_manual_edit(plan)
    db.commit()
    return get_study_plan_detail(db, user=user, plan_id=plan.id)


def delete_study_plan(db: Session, *, user: User, plan_id: uuid.UUID) -> None:
    plan = _get_owned_plan(db, plan_id=plan_id, user=user)
    db.delete(plan)
    db.commit()


def create_task(
    db: Session,
    *,
    user: User,
    plan_id: uuid.UUID,
    topic_id: uuid.UUID,
    subtopic_id: uuid.UUID | None,
    recommended_resource_id: uuid.UUID | None,
    task_type: str,
    scheduled_date: date,
    week_number: int | None,
    estimated_minutes: int,
    notes: str | None,
) -> dict[str, Any]:
    plan = _get_owned_plan(db, plan_id=plan_id, user=user)
    integrity.validate_topic_subtopic_pair(db, topic_id=topic_id, subtopic_id=subtopic_id)
    if db.get(Topic, topic_id) is None:
        raise AppError(code="NOT_FOUND", message="Topic not found.", status_code=404)
    if recommended_resource_id is not None and db.get(Resource, recommended_resource_id) is None:
        raise AppError(code="NOT_FOUND", message="Resource not found.", status_code=404)

    computed_week = week_number or max(1, ((scheduled_date - plan.start_date).days // 7) + 1)
    max_order = int(
        db.execute(
            select(func.coalesce(func.max(StudyPlanTask.display_order), 0)).where(
                StudyPlanTask.study_plan_id == plan.id
            )
        ).scalar_one()
    )
    tk = StudyPlanTask(
        study_plan_id=plan.id,
        topic_id=topic_id,
        subtopic_id=subtopic_id,
        recommended_resource_id=recommended_resource_id,
        task_type=task_type,
        scheduled_date=scheduled_date,
        week_number=computed_week,
        estimated_minutes=estimated_minutes,
        is_completed=False,
        display_order=max_order + 1,
        notes=notes,
    )
    db.add(tk)
    db.flush()
    _mark_manual_edit(plan, task_id=tk.id)
    db.commit()
    return get_study_plan_detail(db, user=user, plan_id=plan.id)


def update_task(
    db: Session,
    *,
    user: User,
    plan_id: uuid.UUID,
    task_id: uuid.UUID,
    updates: dict[str, Any],
) -> dict[str, Any]:
    plan = _get_owned_plan(db, plan_id=plan_id, user=user)
    tk = db.get(StudyPlanTask, task_id)
    if tk is None or tk.study_plan_id != plan.id:
        raise AppError(code="NOT_FOUND", message="Task not found.", status_code=404)

    for field in (
        "task_type",
        "scheduled_date",
        "week_number",
        "estimated_minutes",
        "display_order",
        "notes",
    ):
        if field in updates and updates[field] is not None:
            setattr(tk, field, updates[field])
    if (
        "scheduled_date" in updates
        and updates["scheduled_date"] is not None
        and "week_number" not in updates
    ):
        tk.week_number = max(1, ((updates["scheduled_date"] - plan.start_date).days // 7) + 1)
    new_status: str | None = None
    if "task_status" in updates and updates["task_status"] is not None:
        new_status = str(updates["task_status"])
        tk.task_status = new_status
        tk.is_completed = new_status == "completed"
        tk.completed_at = datetime.now(UTC) if tk.is_completed else None
    elif "is_completed" in updates and updates["is_completed"] is not None:
        tk.is_completed = bool(updates["is_completed"])
        new_status = "completed" if tk.is_completed else "pending"
        tk.task_status = new_status
        tk.completed_at = datetime.now(UTC) if tk.is_completed else None

    # Optionally synchronize independent student UserProgress (preserves notes & self-rating!)
    if new_status is not None and updates.get("sync_topic_progress", True):
        sub_clause = (
            UserProgress.subtopic_id == tk.subtopic_id
            if tk.subtopic_id is not None
            else UserProgress.subtopic_id.is_(None)
        )
        prog = db.execute(
            select(UserProgress).where(
                UserProgress.user_id == user.id,
                UserProgress.topic_id == tk.topic_id,
                sub_clause,
            )
        ).scalar_one_or_none()
        now = datetime.now(UTC)
        mapped_status = (
            "completed"
            if new_status == "completed"
            else ("in_progress" if new_status == "in_progress" else "not_started")
        )
        mapped_pct = (
            100 if mapped_status == "completed" else (50 if mapped_status == "in_progress" else 0)
        )
        if prog is None:
            db.add(
                UserProgress(
                    user_id=user.id,
                    syllabus_version_id=plan.syllabus_version_id,
                    topic_id=tk.topic_id,
                    subtopic_id=tk.subtopic_id,
                    status=mapped_status,
                    completion_percent=mapped_pct,
                    completed_at=now if mapped_status == "completed" else None,
                    last_studied_at=now if mapped_status != "not_started" else None,
                )
            )
        else:
            prog.status = mapped_status
            prog.completion_percent = mapped_pct
            prog.completed_at = now if mapped_status == "completed" else None
            if mapped_status != "not_started":
                prog.last_studied_at = now

    _mark_manual_edit(plan, task_id=tk.id)
    db.commit()
    return get_study_plan_detail(db, user=user, plan_id=plan.id)


def list_plan_tasks_filtered(
    db: Session,
    *,
    user: User,
    plan_id: uuid.UUID,
    view: str = "all",
    target_date: date | None = None,
) -> list[dict[str, Any]]:
    detail = get_study_plan_detail(db, user=user, plan_id=plan_id)
    tasks = detail["tasks"]
    today = target_date or date.today()
    if view == "daily":
        return [t for t in tasks if t["scheduled_date"] == today]
    if view == "weekly":
        week_end = today + timedelta(days=6)
        return [t for t in tasks if today <= t["scheduled_date"] <= week_end]
    if view == "overdue":
        return [t for t in tasks if t["is_overdue"]]
    return tasks


def delete_task(db: Session, *, user: User, plan_id: uuid.UUID, task_id: uuid.UUID) -> None:
    plan = _get_owned_plan(db, plan_id=plan_id, user=user)
    tk = db.get(StudyPlanTask, task_id)
    if tk is None or tk.study_plan_id != plan.id:
        raise AppError(code="NOT_FOUND", message="Task not found.", status_code=404)
    db.delete(tk)
    _mark_manual_edit(plan)
    db.commit()
