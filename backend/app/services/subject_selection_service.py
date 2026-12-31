"""User-scoped multi-subject selection service using Phase A's user_selected_subjects table."""

import uuid
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.models.academic import Semester, Subject, SyllabusVersion, Topic, Unit
from app.models.learning_path import UserSelectedSubject
from app.models.user import User
from app.services.academic_service import _assert_can_view_syllabus_version


def _get_accessible_syllabus_version(
    db: Session, *, version_id: uuid.UUID, user: User
) -> SyllabusVersion:
    sv = db.get(SyllabusVersion, version_id)
    if sv is None:
        raise AppError(code="NOT_FOUND", message="Syllabus version not found.", status_code=404)
    _assert_can_view_syllabus_version(sv, user)
    return sv


def get_selected_subjects(
    db: Session, *, user: User, version_id: uuid.UUID
) -> dict[str, Any]:
    """Return this user's selected subjects for a syllabus version (IDOR-safe)."""
    sv = _get_accessible_syllabus_version(db, version_id=version_id, user=user)

    total_available = db.execute(
        select(func.count(Subject.id))
        .join(Semester, Semester.id == Subject.semester_id)
        .where(
            Semester.syllabus_version_id == sv.id,
            Semester.is_archived.is_(False),
            Subject.is_archived.is_(False),
        )
    ).scalar_one()

    rows = db.execute(
        select(UserSelectedSubject, Subject, Semester)
        .join(Subject, Subject.id == UserSelectedSubject.subject_id)
        .join(Semester, Semester.id == Subject.semester_id)
        .where(
            UserSelectedSubject.user_id == user.id,
            UserSelectedSubject.syllabus_version_id == sv.id,
            Semester.syllabus_version_id == sv.id,
            Semester.is_archived.is_(False),
            Subject.is_archived.is_(False),
        )
        .order_by(UserSelectedSubject.priority_order.asc(), Subject.code.asc())
    ).all()

    subject_ids = [subj.id for _, subj, _ in rows]
    unit_counts: dict[uuid.UUID, int] = {}
    topic_counts: dict[uuid.UUID, int] = {}

    if subject_ids:
        for sid, cnt in db.execute(
            select(Unit.subject_id, func.count(Unit.id))
            .where(Unit.subject_id.in_(subject_ids), Unit.is_archived.is_(False))
            .group_by(Unit.subject_id)
        ).all():
            unit_counts[sid] = int(cnt)

        for sid, cnt in db.execute(
            select(Unit.subject_id, func.count(Topic.id))
            .join(Topic, Topic.unit_id == Unit.id)
            .where(
                Unit.subject_id.in_(subject_ids),
                Unit.is_archived.is_(False),
                Topic.is_archived.is_(False),
            )
            .group_by(Unit.subject_id)
        ).all():
            topic_counts[sid] = int(cnt)

    items = [
        {
            "subject_id": subj.id,
            "semester_id": sem.id,
            "semester_number": sem.semester_number,
            "semester_label": sem.label,
            "code": subj.code,
            "title": subj.title,
            "credits": float(subj.credits),
            "subject_type": subj.subject_type,
            "priority_order": sel.priority_order,
            "unit_count": unit_counts.get(subj.id, 0),
            "topic_count": topic_counts.get(subj.id, 0),
        }
        for sel, subj, sem in rows
    ]

    return {
        "syllabus_version_id": sv.id,
        "preferred_language": user.preferred_language,
        "total_available_subjects": int(total_available),
        "selected_count": len(items),
        "selected_subject_ids": [item["subject_id"] for item in items],
        "selected_subjects": items,
    }


def replace_selected_subjects(
    db: Session,
    *,
    user: User,
    version_id: uuid.UUID,
    subject_ids: list[uuid.UUID],
    preferred_language: str | None = None,
) -> dict[str, Any]:
    """Transactionally replace this user's active subject selection for a syllabus version.

    Unselected subjects remain intact in the `subjects` table so they can be activated later.
    """
    sv = _get_accessible_syllabus_version(db, version_id=version_id, user=user)

    # Deduplicate while preserving client ordering for priority_order
    deduped_ids: list[uuid.UUID] = []
    seen: set[uuid.UUID] = set()
    for sid in subject_ids:
        if sid not in seen:
            seen.add(sid)
            deduped_ids.append(sid)

    if deduped_ids:
        valid_ids = {
            r[0]
            for r in db.execute(
                select(Subject.id)
                .join(Semester, Semester.id == Subject.semester_id)
                .where(
                    Semester.syllabus_version_id == sv.id,
                    Semester.is_archived.is_(False),
                    Subject.is_archived.is_(False),
                    Subject.id.in_(deduped_ids),
                )
            ).all()
        }
        invalid_ids = [str(sid) for sid in deduped_ids if sid not in valid_ids]
        if invalid_ids:
            raise AppError(
                code="INVALID_SUBJECT_SELECTION",
                message=(
                    "One or more selected subjects do not belong to this syllabus version "
                    "or are archived."
                ),
                status_code=400,
                details={"invalid_subject_ids": invalid_ids},
            )

    db.execute(
        delete(UserSelectedSubject).where(
            UserSelectedSubject.user_id == user.id,
            UserSelectedSubject.syllabus_version_id == sv.id,
        )
    )
    db.flush()

    for idx, sid in enumerate(deduped_ids):
        db.add(
            UserSelectedSubject(
                user_id=user.id,
                syllabus_version_id=sv.id,
                subject_id=sid,
                priority_order=idx,
            )
        )

    if preferred_language is not None:
        user.preferred_language = preferred_language

    db.commit()
    db.refresh(user)
    return get_selected_subjects(db, user=user, version_id=sv.id)
