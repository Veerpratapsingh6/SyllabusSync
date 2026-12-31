"""Student dashboard aggregation and independent personal progress service.

Strict invariants:
- Student progress (`user_progress`) is NEVER overwritten by AI coverage updates.
- AI coverage (`coverage_evidence`) distinguishes all 4 states cleanly:
  `fully_covered`, `partially_covered`, `missing`, `unknown_not_verified`.
- Human verification status is reported separately from AI confidence/verdicts.
- All personal queries are strictly scoped to the authenticated user.
"""

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import desc, func, or_, select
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
from app.models.learning_path import (
    ResourceGenerationRun,
    ResourceGenerationSubjectItem,
    SubjectPlaylistCandidate,
    UserSelectedSubject,
)
from app.models.planner import (
    Bookmark,
    SavedPlaylistComparison,
    StudyPlan,
    StudyPlanTask,
    UserProgress,
)
from app.models.resource import Resource
from app.models.syllabus_upload import SyllabusUpload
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


def build_saved_subjects_summary(
    db: Session, *, user: User
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], str]:
    """Return (saved_syllabi, saved_subjects, setup_state) strictly from persisted DB records.

    Zero external API calls and zero YouTube quota consumed.
    """
    preferred_lang = user.preferred_language or "en"

    # Saved syllabus versions owned by user OR referenced by user's selected subjects
    sel_sv_ids = {
        r[0]
        for r in db.execute(
            select(UserSelectedSubject.syllabus_version_id).where(
                UserSelectedSubject.user_id == user.id
            )
        ).all()
    }
    sv_filters = [SyllabusVersion.owner_user_id == user.id]
    if sel_sv_ids:
        sv_filters.append(SyllabusVersion.id.in_(sel_sv_ids))
    sv_rows = list(
        db.execute(
            select(SyllabusVersion)
            .where(SyllabusVersion.is_archived.is_(False), or_(*sv_filters))
            .order_by(desc(SyllabusVersion.created_at))
        )
        .scalars()
        .all()
    )
    sv_map = {sv.id: sv for sv in sv_rows}

    saved_syllabi: list[dict[str, Any]] = []
    for sv in sv_rows:
        subj_cnt = int(
            db.execute(
                select(func.count(Subject.id))
                .join(Semester, Semester.id == Subject.semester_id)
                .where(
                    Semester.syllabus_version_id == sv.id,
                    Semester.is_archived.is_(False),
                    Subject.is_archived.is_(False),
                )
            ).scalar_one()
        )
        sel_cnt = int(
            db.execute(
                select(func.count(UserSelectedSubject.id)).where(
                    UserSelectedSubject.user_id == user.id,
                    UserSelectedSubject.syllabus_version_id == sv.id,
                )
            ).scalar_one()
        )
        saved_syllabi.append(
            {
                "id": sv.id,
                "version_label": sv.version_label,
                "visibility": sv.visibility,
                "approval_status": sv.approval_status,
                "source_upload_id": sv.source_upload_id,
                "subject_count": subj_cnt,
                "selected_count": sel_cnt,
                "created_at": sv.created_at,
            }
        )

    sel_rows = db.execute(
        select(UserSelectedSubject, Subject, Semester)
        .join(Subject, Subject.id == UserSelectedSubject.subject_id)
        .join(Semester, Semester.id == Subject.semester_id)
        .where(
            UserSelectedSubject.user_id == user.id,
            Semester.is_archived.is_(False),
            Subject.is_archived.is_(False),
        )
        .order_by(desc(UserSelectedSubject.created_at), UserSelectedSubject.priority_order.asc())
    ).all()

    saved_subjects: list[dict[str, Any]] = []
    seen_subj_ids: set[uuid.UUID] = set()
    has_in_progress_gen = False
    has_ready = False
    has_partial = False
    has_failed = False

    for sel, subj, sem in sel_rows:
        if subj.id in seen_subj_ids:
            continue
        seen_subj_ids.add(subj.id)
        sv_obj = sv_map.get(sel.syllabus_version_id) or db.get(
            SyllabusVersion, sel.syllabus_version_id
        )

        t_ids = list(
            db.execute(
                select(Topic.id)
                .join(Unit, Unit.id == Topic.unit_id)
                .where(
                    Unit.subject_id == subj.id,
                    Unit.is_archived.is_(False),
                    Topic.is_archived.is_(False),
                )
            )
            .scalars()
            .all()
        )
        completed_cnt = 0
        in_prog_cnt = 0
        needs_rev_cnt = 0
        last_studied: datetime | None = None
        pct_sum = 0
        if t_ids:
            p_rows = list(
                db.execute(
                    select(UserProgress).where(
                        UserProgress.user_id == user.id,
                        UserProgress.topic_id.in_(t_ids),
                        UserProgress.subtopic_id.is_(None),
                    )
                )
                .scalars()
                .all()
            )
            for p in p_rows:
                pct_sum += int(p.completion_percent or 0)
                if p.status == "completed":
                    completed_cnt += 1
                elif p.status == "in_progress":
                    in_prog_cnt += 1
                elif p.status == "needs_revision":
                    needs_rev_cnt += 1
                if p.last_studied_at and (last_studied is None or p.last_studied_at > last_studied):
                    last_studied = p.last_studied_at

        pending_cnt = max(0, len(t_ids) - completed_cnt - in_prog_cnt - needs_rev_cnt)
        comp_pct = round(pct_sum / len(t_ids), 1) if t_ids else 0.0

        # Latest saved generation run item for this user + subject
        latest_item_row = db.execute(
            select(ResourceGenerationSubjectItem, ResourceGenerationRun)
            .join(
                ResourceGenerationRun,
                ResourceGenerationRun.id == ResourceGenerationSubjectItem.run_id,
            )
            .where(
                ResourceGenerationRun.user_id == user.id,
                ResourceGenerationSubjectItem.subject_id == subj.id,
            )
            .order_by(desc(ResourceGenerationRun.created_at))
            .limit(1)
        ).first()
        latest_item = latest_item_row[0] if latest_item_row else None
        latest_run = latest_item_row[1] if latest_item_row else None
        effective_lang = latest_run.preferred_language if latest_run else preferred_lang

        # Existing primary playlist (strictly user-scoped)
        cand_row = db.execute(
            select(SubjectPlaylistCandidate, Resource)
            .join(Resource, Resource.id == SubjectPlaylistCandidate.playlist_resource_id)
            .where(
                SubjectPlaylistCandidate.user_id == user.id,
                SubjectPlaylistCandidate.subject_id == subj.id,
                SubjectPlaylistCandidate.preferred_language == effective_lang,
                SubjectPlaylistCandidate.is_primary.is_(True),
            )
            .limit(1)
        ).first()
        primary_res = cand_row[1] if cand_row else None

        if latest_item is None:
            lp_status = "ready" if primary_res is not None else "not_generated"
        elif latest_item.status in {"queued", "running"}:
            lp_status = "in_progress"
            has_in_progress_gen = True
        elif latest_item.status == "completed":
            lp_status = "ready" if primary_res is not None else "partial"
            if lp_status == "ready":
                has_ready = True
            else:
                has_partial = True
        elif latest_item.status in {"partial", "quota_limited"}:
            lp_status = "partial"
            has_partial = True
        else:
            lp_status = "unavailable"
            has_failed = True

        saved_subjects.append(
            {
                "subject_id": subj.id,
                "syllabus_version_id": sem.syllabus_version_id,
                "syllabus_version_label": sv_obj.version_label if sv_obj else None,
                "code": subj.code,
                "title": subj.title,
                "preferred_language": effective_lang,
                "learning_path_status": lp_status,
                "primary_playlist_title": primary_res.title if primary_res else None,
                "primary_playlist_url": primary_res.url if primary_res else None,
                "total_topics": len(t_ids),
                "completed_topics": completed_cnt,
                "in_progress_topics": in_prog_cnt,
                "needs_revision_topics": needs_rev_cnt,
                "pending_topics": pending_cnt,
                "completion_percent": comp_pct,
                "last_studied_at": last_studied,
                "resume_url": f"/learning-paths/subjects/{subj.id}?lang={effective_lang}",
            }
        )

    # Determine honest setup_state from actual records
    upload_count = int(
        db.execute(
            select(func.count(SyllabusUpload.id)).where(SyllabusUpload.user_id == user.id)
        ).scalar_one()
    )
    if not saved_syllabi and upload_count == 0:
        setup_state = "no_syllabus_uploaded"
    elif not saved_subjects:
        setup_state = "syllabus_uploaded_no_selection"
    elif has_in_progress_gen:
        setup_state = "resource_generation_in_progress"
    elif has_ready and not has_partial and not has_failed:
        setup_state = "learning_path_ready"
    elif has_partial or (has_ready and (has_partial or has_failed)):
        setup_state = "learning_path_partial"
    elif has_failed and not has_ready:
        setup_state = "learning_path_unavailable"
    else:
        setup_state = "subjects_selected_no_resources"

    return saved_syllabi, saved_subjects, setup_state


def get_student_dashboard(db: Session, *, user: User) -> dict[str, Any]:
    ctx = _build_academic_context(db, user)
    saved_syllabi, saved_subjects, setup_state = build_saved_subjects_summary(db, user=user)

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

    # Study plans & task metrics (plus upcoming & overdue snapshots)
    today = date.today()
    week_ahead = today + timedelta(days=7)
    upcoming_tasks: list[dict[str, Any]] = []
    overdue_tasks: list[dict[str, Any]] = []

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
        task_rows = db.execute(
            select(StudyPlanTask, Topic.title, Subject.code)
            .join(Topic, Topic.id == StudyPlanTask.topic_id)
            .join(Unit, Unit.id == Topic.unit_id)
            .join(Subject, Subject.id == Unit.subject_id)
            .where(StudyPlanTask.study_plan_id == pl.id)
            .order_by(StudyPlanTask.scheduled_date.asc(), StudyPlanTask.display_order.asc())
        ).all()
        t_total = len(task_rows)
        t_done = sum(1 for tk, _, _ in task_rows if tk.is_completed)
        t_overdue = 0
        for tk, t_title, s_code in task_rows:
            if not tk.is_completed and pl.status == "active":
                is_ov = tk.scheduled_date < today
                if is_ov:
                    t_overdue += 1
                    overdue_tasks.append(
                        {
                            "id": tk.id,
                            "study_plan_id": pl.id,
                            "plan_title": pl.title,
                            "topic_id": tk.topic_id,
                            "topic_title": t_title,
                            "subject_code": s_code,
                            "task_type": tk.task_type,
                            "task_status": tk.task_status,
                            "scheduled_date": tk.scheduled_date,
                            "estimated_minutes": tk.estimated_minutes,
                            "is_overdue": True,
                        }
                    )
                elif tk.scheduled_date <= week_ahead:
                    upcoming_tasks.append(
                        {
                            "id": tk.id,
                            "study_plan_id": pl.id,
                            "plan_title": pl.title,
                            "topic_id": tk.topic_id,
                            "topic_title": t_title,
                            "subject_code": s_code,
                            "task_type": tk.task_type,
                            "task_status": tk.task_status,
                            "scheduled_date": tk.scheduled_date,
                            "estimated_minutes": tk.estimated_minutes,
                            "is_overdue": False,
                        }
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
                    "overdue_tasks": t_overdue,
                    "completion_percent": round((t_done / t_total) * 100, 1)
                    if t_total > 0
                    else 0.0,
                    "origin": origin,
                }
            )
    upcoming_tasks.sort(key=lambda t: t["scheduled_date"])
    overdue_tasks.sort(key=lambda t: t["scheduled_date"])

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
                "link": None,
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
                "link": f"/learning-paths/subjects/{sc.subject_id}",
            }
        )

    activities.sort(key=lambda a: a["timestamp"], reverse=True)

    notices: list[str] = []
    if (not ctx.get("has_profile") or not ctx.get("syllabus_version_id")) and not saved_subjects:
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

    summary_total_topics = len(topics)
    summary_prog = dict(total_prog)
    if not subjects and saved_subjects:
        # Aggregate progress from saved selected subjects when no university profile is set.
        summary_total_topics = sum(int(s["total_topics"]) for s in saved_subjects)
        summary_prog = {
            "not_started": sum(int(s["pending_topics"]) for s in saved_subjects),
            "in_progress": sum(int(s["in_progress_topics"]) for s in saved_subjects),
            "completed": sum(int(s["completed_topics"]) for s in saved_subjects),
            "needs_revision": sum(int(s.get("needs_revision_topics", 0)) for s in saved_subjects),
        }

    studied_candidates = [s for s in saved_subjects if s.get("last_studied_at") is not None]
    last_studied_subject = (
        max(studied_candidates, key=lambda s: s["last_studied_at"]) if studied_candidates else None
    )
    latest_run = db.execute(
        select(ResourceGenerationRun)
        .where(ResourceGenerationRun.user_id == user.id)
        .order_by(desc(ResourceGenerationRun.updated_at))
        .limit(1)
    ).scalar_one_or_none()
    last_accessed_lp = (
        {
            "run_id": str(latest_run.id),
            "status": latest_run.status,
            "preferred_language": latest_run.preferred_language,
            "url": f"/learning-paths/{latest_run.id}",
            "updated_at": latest_run.updated_at.isoformat(),
        }
        if latest_run is not None
        else None
    )

    return {
        "user_name": user.full_name,
        "user_role": user.role,
        "setup_state": setup_state,
        "academic_context": ctx,
        "saved_syllabi": saved_syllabi,
        "saved_subjects": saved_subjects,
        "last_studied_subject": last_studied_subject,
        "last_accessed_learning_path": last_accessed_lp,
        "upcoming_tasks": upcoming_tasks[:10],
        "overdue_tasks": overdue_tasks[:10],
        "enrolled_subjects": subject_summaries,
        "total_topics": summary_total_topics,
        "student_progress_counts": summary_prog,
        "ai_coverage_counts": total_ai,
        "human_verification_counts": total_hum,
        "active_plans": active_plans_out,
        "study_stats": {
            "total_study_plans": len(plans),
            "active_study_plans": sum(1 for p in plans if p.status == "active"),
            "total_tasks": total_tasks_all,
            "completed_tasks": completed_tasks_all,
            "overdue_tasks": len(overdue_tasks),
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
    if sv.visibility != "public_official" and user.role != "admin" and sv.owner_user_id != user.id:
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
