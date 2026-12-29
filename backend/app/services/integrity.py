"""Transactional database integrity validators backing Phase 1+ domain services."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.models.academic import (
    AcademicRegulation,
    Department,
    Programme,
    Semester,
    Subtopic,
    SyllabusVersion,
)
from app.models.coverage import CoverageEvidence


def validate_academic_regulation_hierarchy(
    db: Session,
    *,
    university_id: uuid.UUID,
    programme_id: uuid.UUID,
    department_id: uuid.UUID | None,
) -> None:
    """Validate programme and optional department belong to the same university/programme."""
    programme = db.execute(
        select(Programme).where(Programme.id == programme_id)
    ).scalar_one_or_none()
    if programme is None or programme.university_id != university_id:
        raise AppError(
            code="HIERARCHY_PROGRAMME_MISMATCH",
            message="Programme does not belong to the specified university.",
            status_code=400,
        )

    if department_id is not None:
        department = db.execute(
            select(Department).where(Department.id == department_id)
        ).scalar_one_or_none()
        if department is None or department.university_id != university_id:
            raise AppError(
                code="HIERARCHY_DEPARTMENT_UNIVERSITY_MISMATCH",
                message="Department does not belong to the specified university.",
                status_code=400,
            )
        if department.programme_id is not None and department.programme_id != programme_id:
            raise AppError(
                code="HIERARCHY_DEPARTMENT_PROGRAMME_MISMATCH",
                message="Department is scoped to a different programme.",
                status_code=400,
            )


def validate_user_academic_profile_chain(
    db: Session,
    *,
    university_id: uuid.UUID | None,
    programme_id: uuid.UUID | None,
    department_id: uuid.UUID | None,
    academic_regulation_id: uuid.UUID | None,
    syllabus_version_id: uuid.UUID | None,
    current_semester_id: uuid.UUID | None,
) -> None:
    """Validate the full optional selection chain stays internally consistent."""
    if programme_id is not None:
        if university_id is None:
            raise AppError(
                code="HIERARCHY_MISSING_UNIVERSITY",
                message="university_id is required when programme_id is selected.",
                status_code=400,
            )
        programme = db.execute(
            select(Programme).where(Programme.id == programme_id)
        ).scalar_one_or_none()
        if programme is None or programme.university_id != university_id:
            raise AppError(
                code="HIERARCHY_PROGRAMME_MISMATCH",
                message="Programme does not belong to the specified university.",
                status_code=400,
            )
    if department_id is not None:
        if university_id is None:
            raise AppError(
                code="HIERARCHY_MISSING_UNIVERSITY",
                message="university_id is required when department_id is selected.",
                status_code=400,
            )
        department = db.execute(
            select(Department).where(Department.id == department_id)
        ).scalar_one_or_none()
        if department is None or department.university_id != university_id:
            raise AppError(
                code="HIERARCHY_DEPARTMENT_UNIVERSITY_MISMATCH",
                message="Department does not belong to the specified university.",
                status_code=400,
            )
        if (
            programme_id is not None
            and department.programme_id is not None
            and department.programme_id != programme_id
        ):
            raise AppError(
                code="HIERARCHY_DEPARTMENT_PROGRAMME_MISMATCH",
                message="Department is scoped to a different programme.",
                status_code=400,
            )
    if academic_regulation_id is not None:
        if university_id is None or programme_id is None:
            raise AppError(
                code="HIERARCHY_MISSING_PARENT",
                message="university_id and programme_id are required with academic_regulation_id.",
                status_code=400,
            )
        reg = db.execute(
            select(AcademicRegulation).where(AcademicRegulation.id == academic_regulation_id)
        ).scalar_one_or_none()
        if (
            reg is None
            or reg.university_id != university_id
            or reg.programme_id != programme_id
            or (
                department_id is not None
                and reg.department_id is not None
                and reg.department_id != department_id
            )
        ):
            raise AppError(
                code="HIERARCHY_REGULATION_MISMATCH",
                message="Academic regulation does not match the selected university/programme.",
                status_code=400,
            )
    if syllabus_version_id is not None and academic_regulation_id is not None:
        sv = db.execute(
            select(SyllabusVersion).where(SyllabusVersion.id == syllabus_version_id)
        ).scalar_one_or_none()
        if sv is None or sv.academic_regulation_id != academic_regulation_id:
            raise AppError(
                code="HIERARCHY_SYLLABUS_VERSION_MISMATCH",
                message="Syllabus version does not belong to the selected academic regulation.",
                status_code=400,
            )
    if current_semester_id is not None:
        if syllabus_version_id is None:
            raise AppError(
                code="HIERARCHY_MISSING_SYLLABUS_VERSION",
                message="syllabus_version_id is required when current_semester_id is selected.",
                status_code=400,
            )
        sem = db.execute(
            select(Semester).where(Semester.id == current_semester_id)
        ).scalar_one_or_none()
        if sem is None or sem.syllabus_version_id != syllabus_version_id:
            raise AppError(
                code="HIERARCHY_SEMESTER_MISMATCH",
                message="Semester does not belong to the selected syllabus version.",
                status_code=400,
            )


def validate_topic_subtopic_pair(
    db: Session,
    *,
    topic_id: uuid.UUID,
    subtopic_id: uuid.UUID | None,
) -> None:
    """Confirm subtopic belongs to topic before inserting/updating child rows."""
    if subtopic_id is None:
        return
    subtopic = db.execute(select(Subtopic).where(Subtopic.id == subtopic_id)).scalar_one_or_none()
    if subtopic is None or subtopic.topic_id != topic_id:
        raise AppError(
            code="HIERARCHY_SUBTOPIC_MISMATCH",
            message="Subtopic does not belong to the specified parent topic.",
            status_code=400,
        )


def apply_human_verification(
    evidence: CoverageEvidence,
    *,
    reviewer_id: uuid.UUID,
    human_status: str,
    corrected_status: str | None = None,
    note: str | None = None,
) -> CoverageEvidence:
    """Update human verification plane without modifying immutable AI columns."""
    if human_status not in {"confirmed", "corrected", "disputed"}:
        raise AppError(
            code="INVALID_VERIFICATION_STATUS",
            message="human_status must be confirmed, corrected, or disputed.",
            status_code=400,
        )
    if human_status == "corrected":
        if not corrected_status:
            raise AppError(
                code="MISSING_CORRECTED_STATUS",
                message="human_corrected_status is required when status is 'corrected'.",
                status_code=400,
            )
        if corrected_status == evidence.ai_coverage_status:
            raise AppError(
                code="NOOP_CORRECTION",
                message="Corrected status matches AI status; use 'confirmed' instead.",
                status_code=400,
            )
    elif corrected_status is not None:
        raise AppError(
            code="UNEXPECTED_CORRECTED_STATUS",
            message="human_corrected_status is only allowed when status is 'corrected'.",
            status_code=400,
        )
    if human_status == "disputed" and (note is None or not note.strip()):
        raise AppError(
            code="DISPUTE_NOTE_REQUIRED",
            message="A non-empty note is required when marking evidence as disputed.",
            status_code=400,
        )

    evidence.human_verification_status = human_status
    evidence.human_corrected_status = corrected_status
    evidence.human_verified_by = reviewer_id
    evidence.human_verified_at = datetime.now(UTC)
    evidence.human_correction_note = note
    evidence.pending_human_recheck = False
    return evidence
