"""User profile, academic profile, privacy data export, and account deletion services."""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.core.security import generate_opaque_token, hash_password, verify_password
from app.models.community import (
    ContributorSubmission,
    Notification,
    ResourceReport,
    ResourceReview,
)
from app.models.planner import (
    Bookmark,
    SavedPlaylistComparison,
    StudyPlan,
    StudyPlanTask,
    UserProgress,
)
from app.models.user import (
    EmailVerificationToken,
    PasswordResetToken,
    User,
    UserAcademicProfile,
    UserSession,
)
from app.services.integrity import validate_user_academic_profile_chain


def get_academic_profile(db: Session, user_id: uuid.UUID) -> UserAcademicProfile | None:
    return db.execute(
        select(UserAcademicProfile).where(UserAcademicProfile.user_id == user_id)
    ).scalar_one_or_none()


def update_user_profile(
    db: Session,
    *,
    user: User,
    full_name: str | None,
    preferred_language: str | None,
    avatar_url: str | None,
    avatar_provided: bool,
) -> User:
    if full_name is not None:
        user.full_name = full_name
    if preferred_language is not None:
        user.preferred_language = preferred_language
    if avatar_provided:
        user.avatar_url = avatar_url
    db.commit()
    db.refresh(user)
    return user


def upsert_academic_profile(
    db: Session,
    *,
    user: User,
    university_id: uuid.UUID | None,
    programme_id: uuid.UUID | None,
    department_id: uuid.UUID | None,
    academic_regulation_id: uuid.UUID | None,
    syllabus_version_id: uuid.UUID | None,
    current_semester_id: uuid.UUID | None,
    custom_university_name: str | None,
) -> UserAcademicProfile:
    validate_user_academic_profile_chain(
        db,
        university_id=university_id,
        programme_id=programme_id,
        department_id=department_id,
        academic_regulation_id=academic_regulation_id,
        syllabus_version_id=syllabus_version_id,
        current_semester_id=current_semester_id,
    )
    profile = get_academic_profile(db, user.id)
    if profile is None:
        profile = UserAcademicProfile(user_id=user.id)
        db.add(profile)
    profile.university_id = university_id
    profile.programme_id = programme_id
    profile.department_id = department_id
    profile.academic_regulation_id = academic_regulation_id
    profile.syllabus_version_id = syllabus_version_id
    profile.current_semester_id = current_semester_id
    profile.custom_university_name = custom_university_name
    db.commit()
    db.refresh(profile)
    return profile


def _row_to_dict(row: Any, fields: tuple[str, ...]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for field in fields:
        value = getattr(row, field)
        if isinstance(value, (uuid.UUID, datetime)):
            out[field] = str(value) if isinstance(value, uuid.UUID) else value.isoformat()
        elif isinstance(value, list):
            out[field] = [str(item) if isinstance(item, uuid.UUID) else item for item in value]
        else:
            out[field] = value
    return out


def export_user_data(db: Session, *, user: User) -> dict[str, Any]:
    """Export all user-owned data cleanly without ever including password hashes or secrets."""
    acad = get_academic_profile(db, user.id)
    progress = db.execute(select(UserProgress).where(UserProgress.user_id == user.id)).scalars()
    plans = list(db.execute(select(StudyPlan).where(StudyPlan.user_id == user.id)).scalars())
    plan_ids = [p.id for p in plans]
    tasks_by_plan: dict[uuid.UUID, list[dict[str, Any]]] = {pid: [] for pid in plan_ids}
    if plan_ids:
        tasks = db.execute(
            select(StudyPlanTask).where(StudyPlanTask.study_plan_id.in_(plan_ids))
        ).scalars()
        for t in tasks:
            tasks_by_plan[t.study_plan_id].append(
                {
                    "id": str(t.id),
                    "topic_id": str(t.topic_id),
                    "task_type": t.task_type,
                    "scheduled_date": t.scheduled_date.isoformat(),
                    "week_number": t.week_number,
                    "estimated_minutes": t.estimated_minutes,
                    "is_completed": t.is_completed,
                    "notes": t.notes,
                }
            )

    bookmarks = db.execute(select(Bookmark).where(Bookmark.user_id == user.id)).scalars()
    comparisons = db.execute(
        select(SavedPlaylistComparison).where(SavedPlaylistComparison.user_id == user.id)
    ).scalars()
    reviews = db.execute(select(ResourceReview).where(ResourceReview.user_id == user.id)).scalars()
    reports = db.execute(
        select(ResourceReport).where(ResourceReport.reporter_user_id == user.id)
    ).scalars()
    submissions = db.execute(
        select(ContributorSubmission).where(ContributorSubmission.submitted_by == user.id)
    ).scalars()
    notifications = db.execute(
        select(Notification).where(Notification.user_id == user.id)
    ).scalars()

    return {
        "exported_at": datetime.now(UTC),
        "profile": _row_to_dict(
            user,
            (
                "id",
                "email",
                "full_name",
                "role",
                "preferred_language",
                "is_email_verified",
                "avatar_url",
                "created_at",
                "last_login_at",
            ),
        ),
        "academic_profile": (
            _row_to_dict(
                acad,
                (
                    "university_id",
                    "programme_id",
                    "department_id",
                    "academic_regulation_id",
                    "syllabus_version_id",
                    "current_semester_id",
                    "custom_university_name",
                ),
            )
            if acad is not None
            else None
        ),
        "progress": [
            _row_to_dict(
                p,
                ("id", "topic_id", "subtopic_id", "status", "completion_percent", "personal_notes"),
            )
            for p in progress
        ],
        "study_plans": [
            {
                "id": str(p.id),
                "title": p.title,
                "daily_study_hours": float(p.daily_study_hours),
                "start_date": p.start_date.isoformat(),
                "target_completion_date": p.target_completion_date.isoformat(),
                "preferred_language": p.preferred_language,
                "status": p.status,
                "tasks": tasks_by_plan[p.id],
            }
            for p in plans
        ],
        "bookmarks": [
            _row_to_dict(b, ("id", "resource_id", "topic_id", "note", "created_at"))
            for b in bookmarks
        ],
        "saved_playlist_comparisons": [
            _row_to_dict(c, ("id", "subject_id", "name", "playlist_resource_ids", "notes"))
            for c in comparisons
        ],
        "reviews": [
            _row_to_dict(r, ("id", "resource_id", "rating", "review_text", "created_at"))
            for r in reviews
        ],
        "reports": [
            _row_to_dict(r, ("id", "resource_id", "report_type", "description", "status"))
            for r in reports
        ],
        "submissions": [
            _row_to_dict(s, ("id", "submission_type", "status", "payload_json", "created_at"))
            for s in submissions
        ],
        "notifications": [
            _row_to_dict(n, ("id", "type", "title", "message", "is_read", "created_at"))
            for n in notifications
        ],
    }


def delete_user_account(db: Session, *, user: User, password: str) -> None:
    """Anonymize PII and deactivate account while preserving historical academic/audit data."""
    if not verify_password(password, user.password_hash):
        raise AppError(
            code="INVALID_PASSWORD",
            message="Password confirmation failed. Account was not deleted.",
            status_code=400,
        )

    now = datetime.now(UTC)
    user.email = f"deleted-{user.id}@deleted.invalid"
    user.full_name = "Deleted User"
    user.avatar_url = None
    user.is_active = False
    user.is_email_verified = False
    user.password_hash = hash_password(generate_opaque_token(48))
    user.failed_login_attempts = 0
    user.locked_until = None

    db.execute(delete(UserAcademicProfile).where(UserAcademicProfile.user_id == user.id))
    db.execute(delete(PasswordResetToken).where(PasswordResetToken.user_id == user.id))
    db.execute(delete(EmailVerificationToken).where(EmailVerificationToken.user_id == user.id))
    db.execute(
        update(UserSession)
        .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    db.commit()
