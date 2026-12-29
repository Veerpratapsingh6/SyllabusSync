"""Multi-university academic hierarchy and admin core services (zero hardcoding)."""

import re
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.models.academic import (
    AcademicRegulation,
    Department,
    Programme,
    Semester,
    Subject,
    Subtopic,
    SyllabusTextbook,
    SyllabusVersion,
    Topic,
    Unit,
    University,
)
from app.models.admin import AdminActivityLog
from app.models.community import ContributorSubmission, ResourceReport
from app.models.coverage import CoverageEvidence
from app.models.planner import UserProgress
from app.models.resource import Resource
from app.models.user import User
from app.services.audit_log_service import record_admin_action
from app.services.integrity import validate_academic_regulation_hierarchy


def _canonicalize_title(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip().lower())


def _snapshot(obj: Any, fields: tuple[str, ...]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for field in fields:
        val = getattr(obj, field, None)
        if isinstance(val, (uuid.UUID, datetime)):
            out[field] = str(val) if isinstance(val, uuid.UUID) else val.isoformat()
        elif hasattr(val, "__str__") and val is not None and not isinstance(
            val, (str, int, float, bool, list, dict)
        ):
            out[field] = str(val)
        else:
            out[field] = val
    return out


def _get_or_404(db: Session, model: type[Any], obj_id: uuid.UUID, label: str) -> Any:
    row = db.get(model, obj_id)
    if row is None:
        raise AppError(code="NOT_FOUND", message=f"{label} not found.", status_code=404)
    return row


def _commit_or_conflict(db: Session, conflict_msg: str) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(code="CONFLICT", message=conflict_msg, status_code=409) from exc
    except DBAPIError as exc:
        db.rollback()
        orig_msg = str(exc.orig) if exc.orig else "Database integrity violation."
        raise AppError(code="INTEGRITY_VIOLATION", message=orig_msg, status_code=400) from exc


def _can_view_syllabus_version(sv: SyllabusVersion, user: User | None) -> bool:
    if user is not None and user.role == "admin":
        return True
    if (
        sv.visibility == "public_official"
        and sv.approval_status == "approved"
        and not sv.is_archived
    ):
        return True
    return user is not None and sv.owner_user_id == user.id


def _assert_can_view_syllabus_version(sv: SyllabusVersion, user: User | None) -> None:
    if not _can_view_syllabus_version(sv, user):
        raise AppError(
            code="NOT_FOUND",
            message="Syllabus version not found.",
            status_code=404,
        )


# ---------- Public / Student Reads ----------
def list_universities(
    db: Session,
    *,
    q: str | None = None,
    country: str | None = None,
    state: str | None = None,
    include_archived: bool = False,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[University], int]:
    stmt = select(University)
    if not include_archived:
        stmt = stmt.where(University.is_archived.is_(False))
    if q:
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                University.name.ilike(pattern),
                University.short_name.ilike(pattern),
                University.city.ilike(pattern),
            )
        )
    if country:
        stmt = stmt.where(func.lower(University.country) == country.strip().lower())
    if state:
        stmt = stmt.where(func.lower(University.state) == state.strip().lower())

    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    items = (
        db.execute(
            stmt.order_by(University.name.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .scalars()
        .all()
    )
    return list(items), int(total)


def list_programmes(
    db: Session, *, university_id: uuid.UUID | None = None, include_archived: bool = False
) -> list[Programme]:
    stmt = select(Programme)
    if university_id is not None:
        stmt = stmt.where(Programme.university_id == university_id)
    if not include_archived:
        stmt = stmt.where(Programme.is_archived.is_(False))
    return list(db.execute(stmt.order_by(Programme.name.asc())).scalars().all())


def list_departments(
    db: Session,
    *,
    university_id: uuid.UUID | None = None,
    programme_id: uuid.UUID | None = None,
    include_shared: bool = True,
    include_archived: bool = False,
) -> list[Department]:
    stmt = select(Department)
    if university_id is not None:
        stmt = stmt.where(Department.university_id == university_id)
    if programme_id is not None:
        if include_shared:
            stmt = stmt.where(
                or_(Department.programme_id == programme_id, Department.programme_id.is_(None))
            )
        else:
            stmt = stmt.where(Department.programme_id == programme_id)
    if not include_archived:
        stmt = stmt.where(Department.is_archived.is_(False))
    return list(db.execute(stmt.order_by(Department.name.asc())).scalars().all())


def list_academic_regulations(
    db: Session,
    *,
    university_id: uuid.UUID | None = None,
    programme_id: uuid.UUID | None = None,
    department_id: uuid.UUID | None = None,
    include_archived: bool = False,
) -> list[AcademicRegulation]:
    stmt = select(AcademicRegulation)
    if university_id is not None:
        stmt = stmt.where(AcademicRegulation.university_id == university_id)
    if programme_id is not None:
        stmt = stmt.where(AcademicRegulation.programme_id == programme_id)
    if department_id is not None:
        stmt = stmt.where(
            or_(
                AcademicRegulation.department_id == department_id,
                AcademicRegulation.department_id.is_(None),
            )
        )
    if not include_archived:
        stmt = stmt.where(AcademicRegulation.is_archived.is_(False))
    return list(
        db.execute(
            stmt.order_by(
                AcademicRegulation.effective_from_year.desc(), AcademicRegulation.name.asc()
            )
        )
        .scalars()
        .all()
    )


def list_syllabus_versions(
    db: Session,
    *,
    user: User | None,
    academic_regulation_id: uuid.UUID | None = None,
    include_archived: bool = False,
) -> list[SyllabusVersion]:
    is_admin = user is not None and user.role == "admin"
    stmt = select(SyllabusVersion)
    if academic_regulation_id is not None:
        stmt = stmt.where(SyllabusVersion.academic_regulation_id == academic_regulation_id)
    if not (is_admin and include_archived):
        stmt = stmt.where(SyllabusVersion.is_archived.is_(False))

    if not is_admin:
        public_filter = (SyllabusVersion.visibility == "public_official") & (
            SyllabusVersion.approval_status == "approved"
        )
        if user is not None:
            stmt = stmt.where(or_(public_filter, SyllabusVersion.owner_user_id == user.id))
        else:
            stmt = stmt.where(public_filter)

    return list(
        db.execute(
            stmt.order_by(
                SyllabusVersion.effective_year.desc().nullslast(),
                SyllabusVersion.created_at.desc(),
            )
        )
        .scalars()
        .all()
    )


def get_syllabus_version_tree(
    db: Session, *, version_id: uuid.UUID, user: User | None, include_archived: bool = False
) -> dict[str, Any]:
    sv = _get_or_404(db, SyllabusVersion, version_id, "Syllabus version")
    _assert_can_view_syllabus_version(sv, user)
    is_admin = user is not None and user.role == "admin"
    show_arch = is_admin and include_archived

    sem_stmt = select(Semester).where(Semester.syllabus_version_id == sv.id)
    if not show_arch:
        sem_stmt = sem_stmt.where(Semester.is_archived.is_(False))
    semesters = list(
        db.execute(sem_stmt.order_by(Semester.display_order, Semester.semester_number))
        .scalars()
        .all()
    )

    sem_list: list[dict[str, Any]] = []
    for sem in semesters:
        subj_stmt = select(Subject).where(Subject.semester_id == sem.id)
        if not show_arch:
            subj_stmt = subj_stmt.where(Subject.is_archived.is_(False))
        subjects = list(db.execute(subj_stmt.order_by(Subject.code.asc())).scalars().all())
        sem_list.append(
            {
                "id": sem.id,
                "semester_number": sem.semester_number,
                "label": sem.label,
                "display_order": sem.display_order,
                "is_archived": sem.is_archived,
                "subjects": [
                    {
                        "id": s.id,
                        "code": s.code,
                        "title": s.title,
                        "credits": float(s.credits),
                        "subject_type": s.subject_type,
                        "is_archived": s.is_archived,
                    }
                    for s in subjects
                ],
            }
        )

    return {
        "id": sv.id,
        "academic_regulation_id": sv.academic_regulation_id,
        "owner_user_id": sv.owner_user_id,
        "visibility": sv.visibility,
        "version_label": sv.version_label,
        "effective_year": sv.effective_year,
        "previous_version_id": sv.previous_version_id,
        "source_upload_id": sv.source_upload_id,
        "approval_status": sv.approval_status,
        "approved_by": sv.approved_by,
        "approved_at": sv.approved_at,
        "is_archived": sv.is_archived,
        "created_at": sv.created_at,
        "updated_at": sv.updated_at,
        "semesters": sem_list,
    }


def list_semesters(
    db: Session, *, version_id: uuid.UUID, user: User | None, include_archived: bool = False
) -> list[Semester]:
    sv = _get_or_404(db, SyllabusVersion, version_id, "Syllabus version")
    _assert_can_view_syllabus_version(sv, user)
    stmt = select(Semester).where(Semester.syllabus_version_id == sv.id)
    if not (user and user.role == "admin" and include_archived):
        stmt = stmt.where(Semester.is_archived.is_(False))
    return list(
        db.execute(stmt.order_by(Semester.display_order, Semester.semester_number)).scalars().all()
    )


def list_subjects(
    db: Session, *, semester_id: uuid.UUID, user: User | None, include_archived: bool = False
) -> list[Subject]:
    sem = _get_or_404(db, Semester, semester_id, "Semester")
    sv = _get_or_404(db, SyllabusVersion, sem.syllabus_version_id, "Syllabus version")
    _assert_can_view_syllabus_version(sv, user)
    stmt = select(Subject).where(Subject.semester_id == sem.id)
    if not (user and user.role == "admin" and include_archived):
        stmt = stmt.where(Subject.is_archived.is_(False))
    return list(db.execute(stmt.order_by(Subject.code.asc())).scalars().all())


def get_subject_detail(
    db: Session, *, subject_id: uuid.UUID, user: User | None
) -> dict[str, Any]:
    subject = _get_or_404(db, Subject, subject_id, "Subject")
    sem = _get_or_404(db, Semester, subject.semester_id, "Semester")
    sv = _get_or_404(db, SyllabusVersion, sem.syllabus_version_id, "Syllabus version")
    _assert_can_view_syllabus_version(sv, user)

    univ_name = None
    prog_name = None
    if sv.academic_regulation_id is not None:
        reg = db.get(AcademicRegulation, sv.academic_regulation_id)
        if reg is not None:
            univ = db.get(University, reg.university_id)
            prog = db.get(Programme, reg.programme_id)
            univ_name = univ.name if univ else None
            prog_name = prog.name if prog else None

    units = list(
        db.execute(
            select(Unit)
            .where(Unit.subject_id == subject.id, Unit.is_archived.is_(False))
            .order_by(Unit.display_order, Unit.unit_number)
        )
        .scalars()
        .all()
    )
    unit_payload: list[dict[str, Any]] = []
    for u in units:
        topics = list(
            db.execute(
                select(Topic)
                .where(Topic.unit_id == u.id, Topic.is_archived.is_(False))
                .order_by(Topic.display_order, Topic.title)
            )
            .scalars()
            .all()
        )
        topic_payload: list[dict[str, Any]] = []
        for t in topics:
            subtopics = list(
                db.execute(
                    select(Subtopic)
                    .where(Subtopic.topic_id == t.id, Subtopic.is_archived.is_(False))
                    .order_by(Subtopic.display_order, Subtopic.title)
                )
                .scalars()
                .all()
            )
            topic_payload.append(
                {
                    "id": t.id,
                    "unit_id": t.unit_id,
                    "title": t.title,
                    "canonical_title": t.canonical_title,
                    "description": t.description,
                    "difficulty_level": t.difficulty_level,
                    "estimated_minutes": t.estimated_minutes,
                    "display_order": t.display_order,
                    "keywords_json": t.keywords_json,
                    "is_verified_structure": t.is_verified_structure,
                    "is_archived": t.is_archived,
                    "subtopics": subtopics,
                }
            )
        unit_payload.append(
            {
                "id": u.id,
                "subject_id": u.subject_id,
                "unit_number": u.unit_number,
                "title": u.title,
                "summary": u.summary,
                "recommended_hours": u.recommended_hours,
                "display_order": u.display_order,
                "is_archived": u.is_archived,
                "topics": topic_payload,
            }
        )

    textbooks = list(
        db.execute(
            select(SyllabusTextbook).where(SyllabusTextbook.subject_id == subject.id)
        )
        .scalars()
        .all()
    )

    return {
        "id": subject.id,
        "semester_id": subject.semester_id,
        "code": subject.code,
        "title": subject.title,
        "credits": subject.credits,
        "subject_type": subject.subject_type,
        "description": subject.description,
        "official_outcomes_json": subject.official_outcomes_json,
        "is_archived": subject.is_archived,
        "semester_label": sem.label,
        "syllabus_version_id": sv.id,
        "syllabus_version_label": sv.version_label,
        "university_name": univ_name,
        "programme_name": prog_name,
        "units": unit_payload,
        "textbooks": textbooks,
    }


def get_unit_detail(db: Session, *, unit_id: uuid.UUID, user: User | None) -> dict[str, Any]:
    unit = _get_or_404(db, Unit, unit_id, "Unit")
    subject = _get_or_404(db, Subject, unit.subject_id, "Subject")
    sem = _get_or_404(db, Semester, subject.semester_id, "Semester")
    sv = _get_or_404(db, SyllabusVersion, sem.syllabus_version_id, "Syllabus version")
    _assert_can_view_syllabus_version(sv, user)

    topics = list(
        db.execute(
            select(Topic)
            .where(Topic.unit_id == unit.id, Topic.is_archived.is_(False))
            .order_by(Topic.display_order, Topic.title)
        )
        .scalars()
        .all()
    )
    topic_payload = []
    for t in topics:
        subtopics = list(
            db.execute(
                select(Subtopic)
                .where(Subtopic.topic_id == t.id, Subtopic.is_archived.is_(False))
                .order_by(Subtopic.display_order, Subtopic.title)
            )
            .scalars()
            .all()
        )
        topic_payload.append(
            {
                "id": t.id,
                "unit_id": t.unit_id,
                "title": t.title,
                "canonical_title": t.canonical_title,
                "description": t.description,
                "difficulty_level": t.difficulty_level,
                "estimated_minutes": t.estimated_minutes,
                "display_order": t.display_order,
                "keywords_json": t.keywords_json,
                "is_verified_structure": t.is_verified_structure,
                "is_archived": t.is_archived,
                "subtopics": subtopics,
            }
        )
    return {
        "id": unit.id,
        "subject_id": unit.subject_id,
        "unit_number": unit.unit_number,
        "title": unit.title,
        "summary": unit.summary,
        "recommended_hours": unit.recommended_hours,
        "display_order": unit.display_order,
        "is_archived": unit.is_archived,
        "topics": topic_payload,
    }


def get_topic_detail(db: Session, *, topic_id: uuid.UUID, user: User | None) -> dict[str, Any]:
    topic = _get_or_404(db, Topic, topic_id, "Topic")
    unit = _get_or_404(db, Unit, topic.unit_id, "Unit")
    subject = _get_or_404(db, Subject, unit.subject_id, "Subject")
    sem = _get_or_404(db, Semester, subject.semester_id, "Semester")
    sv = _get_or_404(db, SyllabusVersion, sem.syllabus_version_id, "Syllabus version")
    _assert_can_view_syllabus_version(sv, user)

    subtopics = list(
        db.execute(
            select(Subtopic)
            .where(Subtopic.topic_id == topic.id, Subtopic.is_archived.is_(False))
            .order_by(Subtopic.display_order, Subtopic.title)
        )
        .scalars()
        .all()
    )

    student_progress = None
    if user is not None:
        prog = db.execute(
            select(UserProgress).where(
                UserProgress.user_id == user.id,
                UserProgress.topic_id == topic.id,
                UserProgress.subtopic_id.is_(None),
            )
        ).scalar_one_or_none()
        if prog is not None:
            student_progress = {
                "status": prog.status,
                "completion_percent": prog.completion_percent,
                "confidence_self_rating": prog.confidence_self_rating,
            }

    cov_rows = db.execute(
        select(CoverageEvidence.ai_coverage_status, func.count())
        .where(
            CoverageEvidence.topic_id == topic.id,
            CoverageEvidence.is_current.is_(True),
        )
        .group_by(CoverageEvidence.ai_coverage_status)
    ).all()
    coverage_summary = {
        "fully_covered": 0,
        "partially_covered": 0,
        "missing": 0,
        "unknown_not_verified": 0,
    }
    for status_key, count_val in cov_rows:
        coverage_summary[status_key] = int(count_val)

    return {
        "id": topic.id,
        "unit_id": topic.unit_id,
        "title": topic.title,
        "canonical_title": topic.canonical_title,
        "description": topic.description,
        "difficulty_level": topic.difficulty_level,
        "estimated_minutes": topic.estimated_minutes,
        "display_order": topic.display_order,
        "keywords_json": topic.keywords_json,
        "is_verified_structure": topic.is_verified_structure,
        "is_archived": topic.is_archived,
        "subtopics": subtopics,
        "unit_number": unit.unit_number,
        "unit_title": unit.title,
        "subject_id": subject.id,
        "subject_code": subject.code,
        "subject_title": subject.title,
        "syllabus_version_id": sv.id,
        "student_progress": student_progress,
        "coverage_summary": coverage_summary,
    }


# ---------- Admin Stats & Logs ----------
def get_admin_stats(db: Session) -> dict[str, int]:
    return {
        "universities": int(
            db.execute(
                select(func.count(University.id)).where(University.is_archived.is_(False))
            ).scalar_one()
        ),
        "programmes": int(
            db.execute(
                select(func.count(Programme.id)).where(Programme.is_archived.is_(False))
            ).scalar_one()
        ),
        "departments": int(
            db.execute(
                select(func.count(Department.id)).where(Department.is_archived.is_(False))
            ).scalar_one()
        ),
        "academic_regulations": int(
            db.execute(
                select(func.count(AcademicRegulation.id)).where(
                    AcademicRegulation.is_archived.is_(False)
                )
            ).scalar_one()
        ),
        "syllabus_versions": int(
            db.execute(
                select(func.count(SyllabusVersion.id)).where(SyllabusVersion.is_archived.is_(False))
            ).scalar_one()
        ),
        "pending_syllabus_approvals": int(
            db.execute(
                select(func.count(SyllabusVersion.id)).where(
                    SyllabusVersion.approval_status == "pending_review",
                    SyllabusVersion.is_archived.is_(False),
                )
            ).scalar_one()
        ),
        "subjects": int(
            db.execute(
                select(func.count(Subject.id)).where(Subject.is_archived.is_(False))
            ).scalar_one()
        ),
        "topics": int(
            db.execute(
                select(func.count(Topic.id)).where(Topic.is_archived.is_(False))
            ).scalar_one()
        ),
        "users": int(db.execute(select(func.count(User.id))).scalar_one()),
        "resources": int(db.execute(select(func.count(Resource.id))).scalar_one()),
        "open_reports": int(
            db.execute(
                select(func.count(ResourceReport.id)).where(ResourceReport.status == "open")
            ).scalar_one()
        ),
        "pending_submissions": int(
            db.execute(
                select(func.count(ContributorSubmission.id)).where(
                    ContributorSubmission.status == "pending"
                )
            ).scalar_one()
        ),
    }


def list_admin_activity_logs(
    db: Session, *, page: int = 1, page_size: int = 25
) -> tuple[list[AdminActivityLog], int]:
    total = db.execute(select(func.count(AdminActivityLog.id))).scalar_one()
    items = (
        db.execute(
            select(AdminActivityLog)
            .order_by(AdminActivityLog.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .scalars()
        .all()
    )
    return list(items), int(total)


# ---------- Admin Mutations w/ Soft-Archive & Audit Trail ----------
def admin_create_university(
    db: Session, *, actor: User, data: dict[str, Any], ip: str | None, ua: str | None
) -> University:
    row = University(**data, created_by=actor.id)
    db.add(row)
    db.flush()
    record_admin_action(
        db,
        actor=actor,
        action="university.create",
        entity_type="university",
        entity_id=row.id,
        after_snapshot=_snapshot(row, ("name", "slug", "country", "is_verified")),
        ip_address=ip,
        user_agent=ua,
    )
    _commit_or_conflict(db, "A university with this slug already exists.")
    db.refresh(row)
    return row


def admin_update_university(
    db: Session,
    *,
    actor: User,
    univ_id: uuid.UUID,
    data: dict[str, Any],
    ip: str | None,
    ua: str | None,
) -> University:
    row = _get_or_404(db, University, univ_id, "University")
    fields = ("name", "short_name", "country", "state", "city", "official_website", "is_verified")
    before = _snapshot(row, fields)
    for k, v in data.items():
        setattr(row, k, v)
    record_admin_action(
        db,
        actor=actor,
        action="university.update",
        entity_type="university",
        entity_id=row.id,
        before_snapshot=before,
        after_snapshot=_snapshot(row, fields),
        ip_address=ip,
        user_agent=ua,
    )
    _commit_or_conflict(db, "Could not update university due to a conflict.")
    db.refresh(row)
    return row


def _toggle_archive(
    db: Session,
    *,
    actor: User,
    model: type[Any],
    entity_type: str,
    entity_id: uuid.UUID,
    archive: bool,
    ip: str | None,
    ua: str | None,
) -> Any:
    row = _get_or_404(db, model, entity_id, entity_type.replace("_", " ").title())
    before = {"is_archived": row.is_archived}
    row.is_archived = archive
    row.archived_at = datetime.now(UTC) if archive else None
    record_admin_action(
        db,
        actor=actor,
        action=f"{entity_type}.{'archive' if archive else 'restore'}",
        entity_type=entity_type,
        entity_id=row.id,
        before_snapshot=before,
        after_snapshot={"is_archived": row.is_archived},
        ip_address=ip,
        user_agent=ua,
    )
    db.commit()
    db.refresh(row)
    return row


def admin_archive_entity(
    db: Session,
    *,
    actor: User,
    model: type[Any],
    entity_type: str,
    entity_id: uuid.UUID,
    ip: str | None,
    ua: str | None,
    archive: bool = True,
) -> Any:
    return _toggle_archive(
        db,
        actor=actor,
        model=model,
        entity_type=entity_type,
        entity_id=entity_id,
        archive=archive,
        ip=ip,
        ua=ua,
    )


def admin_create_programme(
    db: Session, *, actor: User, data: dict[str, Any], ip: str | None, ua: str | None
) -> Programme:
    _get_or_404(db, University, data["university_id"], "University")
    row = Programme(**data)
    db.add(row)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(
            code="CONFLICT",
            message="Programme code already exists for this university.",
            status_code=409,
        ) from exc
    record_admin_action(
        db,
        actor=actor,
        action="programme.create",
        entity_type="programme",
        entity_id=row.id,
        after_snapshot=_snapshot(row, ("university_id", "name", "code", "degree_level")),
        ip_address=ip,
        user_agent=ua,
    )
    db.commit()
    db.refresh(row)
    return row


def admin_update_programme(
    db: Session,
    *,
    actor: User,
    programme_id: uuid.UUID,
    data: dict[str, Any],
    ip: str | None,
    ua: str | None,
) -> Programme:
    row = _get_or_404(db, Programme, programme_id, "Programme")
    fields = ("name", "code", "degree_level", "duration_years")
    before = _snapshot(row, fields)
    for k, v in data.items():
        setattr(row, k, v)
    record_admin_action(
        db,
        actor=actor,
        action="programme.update",
        entity_type="programme",
        entity_id=row.id,
        before_snapshot=before,
        after_snapshot=_snapshot(row, fields),
        ip_address=ip,
        user_agent=ua,
    )
    _commit_or_conflict(db, "Programme code already exists for this university.")
    db.refresh(row)
    return row


def admin_create_department(
    db: Session, *, actor: User, data: dict[str, Any], ip: str | None, ua: str | None
) -> Department:
    _get_or_404(db, University, data["university_id"], "University")
    if data.get("programme_id") is not None:
        prog = _get_or_404(db, Programme, data["programme_id"], "Programme")
        if prog.university_id != data["university_id"]:
            raise AppError(
                code="HIERARCHY_PROGRAMME_MISMATCH",
                message="Programme does not belong to the specified university.",
                status_code=400,
            )
    row = Department(**data)
    db.add(row)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(
            code="CONFLICT",
            message="Department code already exists for this university/programme scope.",
            status_code=409,
        ) from exc
    record_admin_action(
        db,
        actor=actor,
        action="department.create",
        entity_type="department",
        entity_id=row.id,
        after_snapshot=_snapshot(row, ("university_id", "programme_id", "name", "code")),
        ip_address=ip,
        user_agent=ua,
    )
    db.commit()
    db.refresh(row)
    return row


def admin_update_department(
    db: Session,
    *,
    actor: User,
    department_id: uuid.UUID,
    data: dict[str, Any],
    ip: str | None,
    ua: str | None,
) -> Department:
    row = _get_or_404(db, Department, department_id, "Department")
    if "programme_id" in data and data["programme_id"] is not None:
        prog = _get_or_404(db, Programme, data["programme_id"], "Programme")
        if prog.university_id != row.university_id:
            raise AppError(
                code="HIERARCHY_PROGRAMME_MISMATCH",
                message="Programme does not belong to this department's university.",
                status_code=400,
            )
    fields = ("programme_id", "name", "code")
    before = _snapshot(row, fields)
    for k, v in data.items():
        setattr(row, k, v)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(
            code="CONFLICT",
            message=(
                "Cannot update department (code conflict or referenced by academic regulations)."
            ),
            status_code=409,
        ) from exc
    except DBAPIError as exc:
        db.rollback()
        raise AppError(
            code="INTEGRITY_VIOLATION",
            message="Department reassignment violated database integrity rules.",
            status_code=400,
        ) from exc
    record_admin_action(
        db,
        actor=actor,
        action="department.update",
        entity_type="department",
        entity_id=row.id,
        before_snapshot=before,
        after_snapshot=_snapshot(row, fields),
        ip_address=ip,
        user_agent=ua,
    )
    db.commit()
    db.refresh(row)
    return row


def admin_create_regulation(
    db: Session, *, actor: User, data: dict[str, Any], ip: str | None, ua: str | None
) -> AcademicRegulation:
    validate_academic_regulation_hierarchy(
        db,
        university_id=data["university_id"],
        programme_id=data["programme_id"],
        department_id=data.get("department_id"),
    )
    row = AcademicRegulation(**data)
    db.add(row)
    db.flush()
    record_admin_action(
        db,
        actor=actor,
        action="academic_regulation.create",
        entity_type="academic_regulation",
        entity_id=row.id,
        after_snapshot=_snapshot(
            row,
            ("university_id", "programme_id", "department_id", "name", "effective_from_year"),
        ),
        ip_address=ip,
        user_agent=ua,
    )
    _commit_or_conflict(db, "Could not create academic regulation due to a constraint violation.")
    db.refresh(row)
    return row


def admin_update_regulation(
    db: Session,
    *,
    actor: User,
    regulation_id: uuid.UUID,
    data: dict[str, Any],
    ip: str | None,
    ua: str | None,
) -> AcademicRegulation:
    row = _get_or_404(db, AcademicRegulation, regulation_id, "Academic regulation")
    new_dept_id = data.get("department_id", row.department_id)
    validate_academic_regulation_hierarchy(
        db,
        university_id=row.university_id,
        programme_id=row.programme_id,
        department_id=new_dept_id,
    )
    fields = ("department_id", "name", "effective_from_year", "effective_to_year")
    before = _snapshot(row, fields)
    for k, v in data.items():
        setattr(row, k, v)
    record_admin_action(
        db,
        actor=actor,
        action="academic_regulation.update",
        entity_type="academic_regulation",
        entity_id=row.id,
        before_snapshot=before,
        after_snapshot=_snapshot(row, fields),
        ip_address=ip,
        user_agent=ua,
    )
    _commit_or_conflict(db, "Invalid academic regulation update.")
    db.refresh(row)
    return row


def admin_create_syllabus_version(
    db: Session, *, actor: User, data: dict[str, Any], ip: str | None, ua: str | None
) -> SyllabusVersion:
    if data["visibility"] == "public_official" and data.get("academic_regulation_id") is None:
        raise AppError(
            code="REGULATION_REQUIRED",
            message="Public official syllabus versions require an academic_regulation_id.",
            status_code=400,
        )
    if data.get("academic_regulation_id") is not None:
        _get_or_404(db, AcademicRegulation, data["academic_regulation_id"], "Academic regulation")

    row = SyllabusVersion(
        academic_regulation_id=data.get("academic_regulation_id"),
        owner_user_id=actor.id,
        visibility=data["visibility"],
        version_label=data["version_label"],
        effective_year=data.get("effective_year"),
        approval_status="draft",
    )
    db.add(row)
    db.flush()
    record_admin_action(
        db,
        actor=actor,
        action="syllabus_version.create",
        entity_type="syllabus_version",
        entity_id=row.id,
        after_snapshot=_snapshot(
            row, ("academic_regulation_id", "visibility", "version_label", "approval_status")
        ),
        ip_address=ip,
        user_agent=ua,
    )
    db.commit()
    db.refresh(row)
    return row


def admin_approve_syllabus_version(
    db: Session,
    *,
    actor: User,
    version_id: uuid.UUID,
    supersede_previous: bool,
    ip: str | None,
    ua: str | None,
) -> SyllabusVersion:
    sv = _get_or_404(db, SyllabusVersion, version_id, "Syllabus version")
    if sv.visibility == "public_official" and sv.academic_regulation_id is None:
        raise AppError(
            code="REGULATION_REQUIRED",
            message="Cannot approve a public official version without an academic regulation.",
            status_code=400,
        )
    before = _snapshot(sv, ("approval_status", "approved_by", "approved_at"))
    sv.approval_status = "approved"
    sv.approved_by = actor.id
    sv.approved_at = datetime.now(UTC)
    if supersede_previous and sv.previous_version_id is not None:
        prev = db.get(SyllabusVersion, sv.previous_version_id)
        if prev is not None and prev.approval_status == "approved":
            prev.approval_status = "superseded"
    record_admin_action(
        db,
        actor=actor,
        action="syllabus_version.approve",
        entity_type="syllabus_version",
        entity_id=sv.id,
        before_snapshot=before,
        after_snapshot=_snapshot(sv, ("approval_status", "approved_by", "approved_at")),
        ip_address=ip,
        user_agent=ua,
    )
    db.commit()
    db.refresh(sv)
    return sv


def admin_reject_syllabus_version(
    db: Session, *, actor: User, version_id: uuid.UUID, ip: str | None, ua: str | None
) -> SyllabusVersion:
    sv = _get_or_404(db, SyllabusVersion, version_id, "Syllabus version")
    before = _snapshot(sv, ("approval_status",))
    sv.approval_status = "rejected"
    record_admin_action(
        db,
        actor=actor,
        action="syllabus_version.reject",
        entity_type="syllabus_version",
        entity_id=sv.id,
        before_snapshot=before,
        after_snapshot=_snapshot(sv, ("approval_status",)),
        ip_address=ip,
        user_agent=ua,
    )
    db.commit()
    db.refresh(sv)
    return sv


def admin_clone_syllabus_revision(
    db: Session,
    *,
    actor: User,
    source_version_id: uuid.UUID,
    version_label: str,
    effective_year: int | None,
    clone_structure: bool,
    ip: str | None,
    ua: str | None,
) -> SyllabusVersion:
    """Create a new version pointing previous_version_id to source; never mutates history."""
    src = _get_or_404(db, SyllabusVersion, source_version_id, "Syllabus version")
    new_sv = SyllabusVersion(
        academic_regulation_id=src.academic_regulation_id,
        owner_user_id=actor.id,
        visibility=src.visibility,
        version_label=version_label,
        effective_year=effective_year or src.effective_year,
        previous_version_id=src.id,
        approval_status="draft",
    )
    db.add(new_sv)
    db.flush()

    if clone_structure:
        sems = (
            db.execute(
                select(Semester).where(
                    Semester.syllabus_version_id == src.id, Semester.is_archived.is_(False)
                )
            )
            .scalars()
            .all()
        )
        for sem in sems:
            new_sem = Semester(
                syllabus_version_id=new_sv.id,
                semester_number=sem.semester_number,
                label=sem.label,
                display_order=sem.display_order,
            )
            db.add(new_sem)
            db.flush()

            subjects = (
                db.execute(
                    select(Subject).where(
                        Subject.semester_id == sem.id, Subject.is_archived.is_(False)
                    )
                )
                .scalars()
                .all()
            )
            for subj in subjects:
                new_subj = Subject(
                    semester_id=new_sem.id,
                    code=subj.code,
                    title=subj.title,
                    credits=subj.credits,
                    subject_type=subj.subject_type,
                    description=subj.description,
                    official_outcomes_json=subj.official_outcomes_json,
                )
                db.add(new_subj)
                db.flush()

                units = (
                    db.execute(
                        select(Unit).where(Unit.subject_id == subj.id, Unit.is_archived.is_(False))
                    )
                    .scalars()
                    .all()
                )
                for unit in units:
                    new_unit = Unit(
                        subject_id=new_subj.id,
                        unit_number=unit.unit_number,
                        title=unit.title,
                        summary=unit.summary,
                        recommended_hours=unit.recommended_hours,
                        display_order=unit.display_order,
                    )
                    db.add(new_unit)
                    db.flush()

                    topics = (
                        db.execute(
                            select(Topic).where(
                                Topic.unit_id == unit.id, Topic.is_archived.is_(False)
                            )
                        )
                        .scalars()
                        .all()
                    )
                    for topic in topics:
                        new_topic = Topic(
                            unit_id=new_unit.id,
                            title=topic.title,
                            canonical_title=topic.canonical_title,
                            description=topic.description,
                            difficulty_level=topic.difficulty_level,
                            estimated_minutes=topic.estimated_minutes,
                            display_order=topic.display_order,
                            keywords_json=topic.keywords_json,
                            is_verified_structure=topic.is_verified_structure,
                        )
                        db.add(new_topic)
                        db.flush()

                        subtopics = (
                            db.execute(
                                select(Subtopic).where(
                                    Subtopic.topic_id == topic.id,
                                    Subtopic.is_archived.is_(False),
                                )
                            )
                            .scalars()
                            .all()
                        )
                        for st in subtopics:
                            db.add(
                                Subtopic(
                                    topic_id=new_topic.id,
                                    title=st.title,
                                    canonical_title=st.canonical_title,
                                    description=st.description,
                                    display_order=st.display_order,
                                )
                            )

    record_admin_action(
        db,
        actor=actor,
        action="syllabus_version.new_revision",
        entity_type="syllabus_version",
        entity_id=new_sv.id,
        after_snapshot={
            "previous_version_id": str(src.id),
            "version_label": new_sv.version_label,
            "clone_structure": clone_structure,
        },
        ip_address=ip,
        user_agent=ua,
    )
    db.commit()
    db.refresh(new_sv)
    return new_sv


def admin_create_semester(
    db: Session, *, actor: User, data: dict[str, Any], ip: str | None, ua: str | None
) -> Semester:
    _get_or_404(db, SyllabusVersion, data["syllabus_version_id"], "Syllabus version")
    row = Semester(**data)
    db.add(row)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(
            code="CONFLICT",
            message="Semester number already exists in this syllabus version.",
            status_code=409,
        ) from exc
    record_admin_action(
        db,
        actor=actor,
        action="semester.create",
        entity_type="semester",
        entity_id=row.id,
        after_snapshot=_snapshot(row, ("syllabus_version_id", "semester_number", "label")),
        ip_address=ip,
        user_agent=ua,
    )
    db.commit()
    db.refresh(row)
    return row


def admin_create_subject(
    db: Session, *, actor: User, data: dict[str, Any], ip: str | None, ua: str | None
) -> Subject:
    _get_or_404(db, Semester, data["semester_id"], "Semester")
    row = Subject(**data)
    db.add(row)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(
            code="CONFLICT",
            message="Subject code already exists in this semester.",
            status_code=409,
        ) from exc
    record_admin_action(
        db,
        actor=actor,
        action="subject.create",
        entity_type="subject",
        entity_id=row.id,
        after_snapshot=_snapshot(row, ("semester_id", "code", "title", "credits")),
        ip_address=ip,
        user_agent=ua,
    )
    db.commit()
    db.refresh(row)
    return row


def admin_create_unit(
    db: Session, *, actor: User, data: dict[str, Any], ip: str | None, ua: str | None
) -> Unit:
    _get_or_404(db, Subject, data["subject_id"], "Subject")
    row = Unit(**data)
    db.add(row)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(
            code="CONFLICT",
            message="Unit number already exists in this subject.",
            status_code=409,
        ) from exc
    record_admin_action(
        db,
        actor=actor,
        action="unit.create",
        entity_type="unit",
        entity_id=row.id,
        after_snapshot=_snapshot(row, ("subject_id", "unit_number", "title")),
        ip_address=ip,
        user_agent=ua,
    )
    db.commit()
    db.refresh(row)
    return row


def admin_create_topic(
    db: Session, *, actor: User, data: dict[str, Any], ip: str | None, ua: str | None
) -> Topic:
    _get_or_404(db, Unit, data["unit_id"], "Unit")
    row = Topic(**data, canonical_title=_canonicalize_title(data["title"]))
    db.add(row)
    db.flush()
    record_admin_action(
        db,
        actor=actor,
        action="topic.create",
        entity_type="topic",
        entity_id=row.id,
        after_snapshot=_snapshot(row, ("unit_id", "title", "difficulty_level")),
        ip_address=ip,
        user_agent=ua,
    )
    db.commit()
    db.refresh(row)
    return row


def admin_create_subtopic(
    db: Session, *, actor: User, data: dict[str, Any], ip: str | None, ua: str | None
) -> Subtopic:
    _get_or_404(db, Topic, data["topic_id"], "Topic")
    row = Subtopic(**data, canonical_title=_canonicalize_title(data["title"]))
    db.add(row)
    db.flush()
    record_admin_action(
        db,
        actor=actor,
        action="subtopic.create",
        entity_type="subtopic",
        entity_id=row.id,
        after_snapshot=_snapshot(row, ("topic_id", "title")),
        ip_address=ip,
        user_agent=ua,
    )
    db.commit()
    db.refresh(row)
    return row


def admin_update_simple(
    db: Session,
    *,
    actor: User,
    model: type[Any],
    entity_type: str,
    entity_id: uuid.UUID,
    data: dict[str, Any],
    ip: str | None,
    ua: str | None,
) -> Any:
    row = _get_or_404(db, model, entity_id, entity_type.replace("_", " ").title())
    before = _snapshot(row, tuple(data.keys()))
    for k, v in data.items():
        setattr(row, k, v)
    if entity_type in {"topic", "subtopic"} and "title" in data:
        row.canonical_title = _canonicalize_title(data["title"])
    record_admin_action(
        db,
        actor=actor,
        action=f"{entity_type}.update",
        entity_type=entity_type,
        entity_id=row.id,
        before_snapshot=before,
        after_snapshot=_snapshot(row, tuple(data.keys())),
        ip_address=ip,
        user_agent=ua,
    )
    _commit_or_conflict(db, f"Could not update {entity_type} due to a conflict.")
    db.refresh(row)
    return row
