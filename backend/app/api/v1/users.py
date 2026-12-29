"""User profile, academic profile, data export, and account deletion endpoints."""

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from app.core.security import clear_auth_cookies
from app.database import get_db
from app.dependencies import get_current_user, verify_origin_allowed
from app.models.user import User
from app.schemas.auth import MessageResponse
from app.schemas.user import (
    AcademicProfileOut,
    AcademicProfileUpdateRequest,
    AccountDeleteRequest,
    UserExportOut,
    UserMeOut,
    UserUpdateRequest,
)
from app.services import user_service

router = APIRouter(prefix="/users", tags=["users"])


def _serialize_me(db: Session, user: User) -> UserMeOut:
    acad = user_service.get_academic_profile(db, user.id)
    return UserMeOut(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,  # type: ignore[arg-type]
        preferred_language=user.preferred_language,  # type: ignore[arg-type]
        is_active=user.is_active,
        is_email_verified=user.is_email_verified,
        avatar_url=user.avatar_url,
        last_login_at=user.last_login_at,
        created_at=user.created_at,
        academic_profile=AcademicProfileOut.model_validate(acad) if acad is not None else None,
    )


@router.get("/me", response_model=UserMeOut)
def get_me(
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> UserMeOut:
    return _serialize_me(db, user)


@router.patch("/me", response_model=UserMeOut)
def update_me(
    payload: UserUpdateRequest,
    request: Request,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> UserMeOut:
    verify_origin_allowed(request)
    updated = user_service.update_user_profile(
        db,
        user=user,
        full_name=payload.full_name,
        preferred_language=payload.preferred_language,
        avatar_url=payload.avatar_url,
        avatar_provided="avatar_url" in payload.model_fields_set,
    )
    return _serialize_me(db, updated)


@router.put("/me/academic-profile", response_model=AcademicProfileOut)
def update_academic_profile(
    payload: AcademicProfileUpdateRequest,
    request: Request,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> AcademicProfileOut:
    verify_origin_allowed(request)
    acad = user_service.upsert_academic_profile(
        db,
        user=user,
        university_id=payload.university_id,
        programme_id=payload.programme_id,
        department_id=payload.department_id,
        academic_regulation_id=payload.academic_regulation_id,
        syllabus_version_id=payload.syllabus_version_id,
        current_semester_id=payload.current_semester_id,
        custom_university_name=payload.custom_university_name,
    )
    return AcademicProfileOut.model_validate(acad)


@router.get("/me/export", response_model=UserExportOut)
def export_my_data(
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> UserExportOut:
    data = user_service.export_user_data(db, user=user)
    return UserExportOut(**data)


@router.delete("/me", response_model=MessageResponse)
def delete_my_account(
    payload: AccountDeleteRequest,
    request: Request,
    response: Response,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> MessageResponse:
    verify_origin_allowed(request)
    user_service.delete_user_account(db, user=user, password=payload.password)
    clear_auth_cookies(response)
    return MessageResponse(message="Account deactivated and personal information anonymized.")
