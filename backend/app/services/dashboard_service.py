"""Student dashboard aggregation and independent personal progress service.

Strict invariants:
- Student progress (`user_progress`) is NEVER overwritten by AI coverage updates.
- AI coverage (`coverage_evidence`) distinguishes all 4 states cleanly:
  `fully_covered`, `partially_covered`, `missing`, `unknown_not_verified`.
- Human verification status is reported separately from AI confidence/verdicts.
- All personal queries are strictly scoped to the authenticated user.
"""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.models.academic import (
    AcademicRegulation,
    Department,
    Programme,
    Semester,
    Subject,
    SyllabusVersion,
    Topic,
    Unit,
    University,
)
from app.models.coverage import CoverageEvidence
from app.models.planner import (
    Bookmark,
    SavedPlaylistComparison,
    StudyPlan,
    StudyPlanTask,
    UserProgress,
)
from app.models.resource import Resource
from app.models.user import User, UserAcademicProfile
from app.services import integrity


def _topic_effective_status(items: list[CoverageEvidence]) -> str:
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


def _build_academic_context(db: Session, user: User) -> dict[str, Any]:
    prof = db.execute(
        select(UserAcademicProfile).where(UserAcademicProfile.user_id == user.id)
    ).scalar_one_or_none()
    if prof is None:
        return {"has_profile": False}

    univ = db.get(University, prof.university_id) if prof.university_id else None
    prog = db.get(Programme, prof.programme_id) if prof.programme_id else None
    dept = db.get(Department, prof.department_id) if prof.department_id else None
    reg = (
        db.get(AcademicRegulation, prof.academic_regulation_id)
        if prof.academic_regulation_id
        else None
    )
    sv = db.get(SyllabusVersion, prof.syllabus_version_id) if prof.syllabus_version_id else None
    sem = db.get(Semester, prof.current_semester_id) if prof.current_semester_id else None

    return {
        "university_id": prof.university_id,
        "university_name": univ.name if univ else None,
        "programme_id": prof.programme_id,
        "programme_name": prog.name if prog else None,
        "department_id": prof.department_id,
        "department_name": dept.name if dept else None,
        "academic_regulation_id": prof.academic_regulation_id,
        "academic_regulation_name": reg.name if reg else None,
        "syllabus_version_id": prof.syllabus_version_id,
        "syllabus_version_label": sv.version_label if sv else None,
        "current_semester_id": prof.current_semester_id,
        "current_semester_label": sem.label if sem else None,
        "custom_university_name": prof.custom_university_name,
        "has_profile": True,
    }


def get_student_dashboard(db: Session, *, user: User) -> dict[str, Any]:
    ctx = _build_academic_context(db, user)

    # Determine enrolled subjects from student's selected semester or syllabus version
    subjects: list[Subject] = []
    if ctx.get("current_semester_id"):
        subjects = list(
            db.execute(
                select(Subject)
                .where(
                    Subject.semester_id == ctx["current_semester_id"],
                    Subject.is_archived.is_(False),
                )
                .order_by(Subject.code.asc())
            )
            .scalars()
            .all()
        )
    elif ctx.get("syllabus_version_id"):
        sem_ids = list(
            db.execute(
                select(Semester.id).where(
                    Semester.syllabus_version_id == ctx["syllabus_version_id"]
                )
            )
            .scalars()
            .all()
        )
        if sem_ids:
            subjects = list(
                db.execute(
                    select(Subject)
                    .where(Subject.semester_id.in_(sem_ids), Subject.is_archived.is_(False))
                    .order_by(Subject.code.asc())
                )
                .scalars()
                .all()
            )

    subject_ids = [s.id for s in subjects]
    units = (
        list(
            db.execute(
                select(Unit).where(Unit.subject_id.in_(subject_ids), Unit.is_archived.is_(False))
            )
            .scalars()
            .all()
        )
        if subject_ids
        else []
    )
    unit_to_subject = {u.id: u.subject_id for u in units}
    topics = (
        list(
            db.execute(
                select(Topic).where(
                    Topic.unit_id.in_(unit_to_subject.keys()), Topic.is_archived.is_(False)
                )
            )
            .scalars()
            .all()
        )
        if unit_to_subject
        else []
    )
    topic_ids = [t.id for t in topics]
    topics_by_subject: dict[uuid.UUID, list[Topic]] = {s.id: [] for s in subjects}
    for t in topics:
        sid = unit_to_subject[t.unit_id]
        topics_by_subject.setdefault(sid, []).append(t)

    # Independent plane 1: Student progress
    prog_by_topic: dict[uuid.UUID, UserProgress] = {}
    if topic_ids:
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
        prog_by_topic = {p.topic_id: p for p in prog_rows}

    # Independent planes 2 & 3: AI coverage + human verification
    ev_by_topic: dict[uuid.UUID, list[CoverageEvidence]] = {}
    if topic_ids:
        ev_rows = list(
            db.execute(
                select(CoverageEvidence).where(
                    CoverageEvidence.topic_id.in_(topic_ids),
                    CoverageEvidence.is_current.is_(True),
                    CoverageEvidence.subtopic_id.is_(None),
                )
            )
            .scalars()
            .all()
        )
        for ev in ev_rows:
            ev_by_topic.setdefault(ev.topic_id, []).append(ev)

    total_prog = {"not_started": 0, "in_progress": 0, "completed": 0, "needs_revision": 0}
    total_ai = {
        "fully_covered": 0,
        "partially_covered": 0,
        "missing": 0,
        "unknown_not_verified": 0,
    }
    total_hum = {"unverified": 0, "confirmed": 0, "corrected": 0, "disputed": 0}

    subject_summaries: list[dict[str, Any]] = []
    for subj in subjects:
        s_topics = topics_by_subject.get(subj.id, [])
        s_prog = {"not_started": 0, "in_progress": 0, "completed": 0, "needs_revision": 0}
        s_ai = {
            "fully_covered": 0,
            "partially_covered": 0,
            "missing": 0,
            "unknown_not_verified": 0,
        }
        s_hum = {"unverified": 0, "confirmed": 0, "corrected": 0, "disputed": 0}
        pct_sum = 0
        for t in s_topics:
            p = prog_by_topic.get(t.id)
            p_status = p.status if p else "not_started"
            s_prog[p_status] += 1
            total_prog[p_status] += 1
            pct_sum += p.completion_percent if p else 0

            evs = ev_by_topic.get(t.id, [])
            eff = _topic_effective_status(evs)
            s_ai[eff] += 1
            total_ai[eff] += 1
            for ev in evs:
                s_hum[ev.human_verification_status] += 1
                total_hum[ev.human_verification_status] += 1

        comp_pct = round(pct_sum / len(s_topics), 1) if s_topics else 0.0
        subject_summaries.append(
            {
                "subject_id": subj.id,
                "code": subj.code,
                "title": subj.title,
                "credits": subj.credits,
                "subject_type": subj.subject_type,
                "total_topics": len(s_topics),
                "student_progress_counts": s_prog,
                "student_completion_percent": comp_pct,
                "ai_coverage_counts": s_ai,
                "human_verification_counts": s_hum,
            }
        )

    # Study plans & task metrics
    plans = list(
        db.execute(
            select(StudyPlan)
            .where(StudyPlan.user_id == user.id)
            .order_by(desc(StudyPlan.updated_at))
        )
        .scalars()
        .all()
    )
    active_plans_out: list[dict[str, Any]] = []
    total_tasks_all = 0
    completed_tasks_all = 0
    for pl in plans:
        t_total = int(
            db.execute(
                select(func.count())
                .select_from(StudyPlanTask)
                .where(StudyPlanTask.study_plan_id == pl.id)
            ).scalar_one()
        )
        t_done = int(
            db.execute(
                select(func.count())
                .select_from(StudyPlanTask)
                .where(
                    StudyPlanTask.study_plan_id == pl.id,
                    StudyPlanTask.is_completed.is_(True),
                )
            ).scalar_one()
        )
        total_tasks_all += t_total
        completed_tasks_all += t_done
        if pl.status == "active" and len(active_plans_out) < 5:
            meta = pl.generation_meta_json or {}
            origin = (
                "student_modified"
                if int(meta.get("manual_edits_count", 0)) > 0
                else ("ai_suggested" if meta.get("generator") else "student_manual")
            )
            active_plans_out.append(
                {
                    "id": pl.id,
                    "title": pl.title,
                    "status": pl.status,
                    "target_completion_date": pl.target_completion_date,
                    "total_tasks": t_total,
                    "completed_tasks": t_done,
                    "completion_percent": round((t_done / t_total) * 100, 1)
                    if t_total > 0
                    else 0.0,
                    "origin": origin,
                }
            )

    bookmark_count = int(
        db.execute(
            select(func.count()).select_from(Bookmark).where(Bookmark.user_id == user.id)
        ).scalar_one()
    )
    comparison_count = int(
        db.execute(
            select(func.count())
            .select_from(SavedPlaylistComparison)
            .where(SavedPlaylistComparison.user_id == user.id)
        ).scalar_one()
    )

    # Recent activity feed (strictly user-owned)
    activities: list[dict[str, Any]] = []
    recent_prog = db.execute(
        select(UserProgress, Topic.title)
        .join(Topic, Topic.id == UserProgress.topic_id)
        .where(UserProgress.user_id == user.id)
        .order_by(desc(UserProgress.updated_at))
        .limit(5)
    ).all()
    for p, t_title in recent_prog:
        activities.append(
            {
                "activity_type": "progress_update",
                "title": f"Updated progress: {t_title}",
                "subtitle": f"{p.status.replace('_', ' ').title()} ({p.completion_percent}%)",
                "timestamp": p.updated_at,
                "link": None,
            }
        )

    recent_tasks = db.execute(
        select(StudyPlanTask, Topic.title)
        .join(StudyPlan, StudyPlan.id == StudyPlanTask.study_plan_id)
        .join(Topic, Topic.id == StudyPlanTask.topic_id)
        .where(StudyPlan.user_id == user.id, StudyPlanTask.is_completed.is_(True))
        .order_by(desc(StudyPlanTask.completed_at))
        .limit(5)
    ).all()
    for tk, t_title in recent_tasks:
        if tk.completed_at is None:
            continue
        activities.append(
            {
                "activity_type": "task_completed",
                "title": f"Completed task: {t_title}",
                "subtitle": f"{tk.task_type.title()} • {tk.estimated_minutes} min",
                "timestamp": tk.completed_at,
                "link": f"/planner/{tk.study_plan_id}",
            }
        )

    recent_bms = db.execute(
        select(Bookmark, Resource.title)
        .join(Resource, Resource.id == Bookmark.resource_id)
        .where(Bookmark.user_id == user.id)
        .order_by(desc(Bookmark.created_at))
        .limit(3)
    ).all()
    for bm, r_title in recent_bms:
        activities.append(
            {
                "activity_type": "bookmark_added",
                "title": f"Bookmarked: {r_title}",
                "subtitle": bm.note[:80] if bm.note else None,
                "timestamp": bm.created_at,
                "link": "/resources",
            }
        )

    recent_cmps = list(
        db.execute(
            select(SavedPlaylistComparison)
            .where(SavedPlaylistComparison.user_id == user.id)
            .order_by(desc(SavedPlaylistComparison.created_at))
            .limit(3)
        )
        .scalars()
        .all()
    )
    for sc in recent_cmps:
        activities.append(
            {
                "activity_type": "comparison_saved",
                "title": f"Saved comparison: {sc.name}",
                "subtitle": f"{len(sc.playlist_resource_ids)} playlists compared",
                "timestamp": sc.created_at,
                "link": f"/compare/{sc.subject_id}",
            }
        )

    activities.sort(key=lambda a: a["timestamp"], reverse=True)

    notices: list[str] = []
    if not ctx.get("has_profile") or not ctx.get("syllabus_version_id"):
        notices.append(
            "Complete your academic profile (university, programme, syllabus version) "
            "to unlock enrolled subjects and syllabus-aware study planning."
        )
    if total_ai["unknown_not_verified"] > 0:
        notices.append(
            f"{total_ai['unknown_not_verified']} topic(s) are marked Unknown / Not Verified "
            "because inspectable transcript evidence is not yet available "
            "(never treated as Missing)."
        )

    return {
        "user_name": user.full_name,
        "user_role": user.role,
        "academic_context": ctx,
        "enrolled_subjects": subject_summaries,
        "total_topics": len(topics),
        "student_progress_counts": total_prog,
        "ai_coverage_counts": total_ai,
        "human_verification_counts": total_hum,
        "active_plans": active_plans_out,
        "study_stats": {
            "total_study_plans": len(plans),
            "active_study_plans": sum(1 for p in plans if p.status == "active"),
            "total_tasks": total_tasks_all,
            "completed_tasks": completed_tasks_all,
            "task_completion_percent": round((completed_tasks_all / total_tasks_all) * 100, 1)
            if total_tasks_all > 0
            else 0.0,
            "bookmarks_count": bookmark_count,
            "saved_comparisons_count": comparison_count,
        },
        "recent_activity": activities[:10],
        "notices": notices,
    }


def list_user_progress(
    db: Session,
    *,
    user: User,
    syllabus_version_id: uuid.UUID | None = None,
    subject_id: uuid.UUID | None = None,
) -> list[UserProgress]:
    stmt = select(UserProgress).where(UserProgress.user_id == user.id)
    if syllabus_version_id is not None:
        stmt = stmt.where(UserProgress.syllabus_version_id == syllabus_version_id)
    if subject_id is not None:
        topic_ids = (
            select(Topic.id)
            .join(Unit, Unit.id == Topic.unit_id)
            .where(Unit.subject_id == subject_id)
        )
        stmt = stmt.where(UserProgress.topic_id.in_(topic_ids))
    return list(db.execute(stmt.order_by(desc(UserProgress.updated_at))).scalars().all())


def upsert_user_progress(
    db: Session,
    *,
    user: User,
    syllabus_version_id: uuid.UUID,
    topic_id: uuid.UUID,
    subtopic_id: uuid.UUID | None,
    status: str,
    completion_percent: int,
    confidence_self_rating: int | None = None,
    personal_notes: str | None = None,
) -> UserProgress:
    """Create or update student's own personal progress (never touches AI coverage)."""
    sv = db.get(SyllabusVersion, syllabus_version_id)
    if sv is None or sv.is_archived:
        raise AppError(code="NOT_FOUND", message="Syllabus version not found.", status_code=404)
    if (
        sv.visibility != "public_official"
        and user.role != "admin"
        and sv.owner_user_id != user.id
    ):
        raise AppError(code="NOT_FOUND", message="Syllabus version not found.", status_code=404)

    integrity.validate_topic_subtopic_pair(db, topic_id=topic_id, subtopic_id=subtopic_id)
    topic = db.get(Topic, topic_id)
    if topic is None:
        raise AppError(code="NOT_FOUND", message="Topic not found.", status_code=404)

    # Verify topic actually belongs to this syllabus_version
    topic_sv_id = db.execute(
        select(Semester.syllabus_version_id)
        .join(Subject, Subject.semester_id == Semester.id)
        .join(Unit, Unit.subject_id == Subject.id)
        .where(Unit.id == topic.unit_id)
    ).scalar_one_or_none()
    if topic_sv_id != syllabus_version_id:
        raise AppError(
            code="HIERARCHY_TOPIC_VERSION_MISMATCH",
            message="Topic does not belong to the specified syllabus version.",
            status_code=400,
        )

    sub_clause = (
        UserProgress.subtopic_id == subtopic_id
        if subtopic_id is not None
        else UserProgress.subtopic_id.is_(None)
    )
    row = db.execute(
        select(UserProgress).where(
            UserProgress.user_id == user.id,
            UserProgress.topic_id == topic_id,
            sub_clause,
        )
    ).scalar_one_or_none()

    now = datetime.now(UTC)
    if row is None:
        row = UserProgress(
            user_id=user.id,
            syllabus_version_id=syllabus_version_id,
            topic_id=topic_id,
            subtopic_id=subtopic_id,
            status=status,
            completion_percent=completion_percent,
            confidence_self_rating=confidence_self_rating,
            personal_notes=personal_notes,
            completed_at=now if status == "completed" else None,
            last_studied_at=now if status != "not_started" else None,
        )
        db.add(row)
    else:
        row.status = status
        row.completion_percent = completion_percent
        row.confidence_self_rating = confidence_self_rating
        row.personal_notes = personal_notes
        row.completed_at = now if status == "completed" else None
        row.last_studied_at = now if status != "not_started" else row.last_studied_at

    db.commit()
    db.refresh(row)
    return row
