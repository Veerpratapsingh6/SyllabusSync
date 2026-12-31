"""Automated multi-subject learning path & resource discovery endpoints (/api/v1/learning-paths)."""

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import check_auth_rate_limit, get_current_user, verify_origin_allowed
from app.models.user import User
from app.schemas.learning_path import (
    GenerateLearningPathsRequest,
    GenerationRunOut,
    SelectPrimaryPlaylistRequest,
    SubjectLearningPathOut,
)
from app.schemas.planner import SavedSubjectLearningPathSummaryOut
from app.services import dashboard_service, learning_path_service

router = APIRouter(prefix="/learning-paths", tags=["learning-paths"])


@router.post("/generate", response_model=GenerationRunOut, status_code=202)
def generate_learning_paths(
    payload: GenerateLearningPathsRequest,
    request: Request,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> GenerationRunOut:
    check_auth_rate_limit(request, bucket="learning_path_generate")
    verify_origin_allowed(request)
    data = learning_path_service.start_generation_run(
        db,
        user=user,
        syllabus_version_id=payload.syllabus_version_id,
        subject_ids=payload.subject_ids,
        preferred_language=payload.preferred_language,
    )
    return GenerationRunOut(**data)


@router.get("/runs", response_model=list[GenerationRunOut])
def list_runs(
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> list[GenerationRunOut]:
    rows = learning_path_service.list_user_generation_runs(db, user=user)
    return [GenerationRunOut(**r) for r in rows]


@router.get("/runs/{run_id}", response_model=GenerationRunOut)
def get_run(
    run_id: uuid.UUID,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> GenerationRunOut:
    data = learning_path_service.serialize_generation_run(db, user=user, run_id=run_id)
    return GenerationRunOut(**data)


@router.post("/runs/{run_id}/subjects/{subject_id}/retry", response_model=GenerationRunOut)
def retry_subject(
    run_id: uuid.UUID,
    subject_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> GenerationRunOut:
    check_auth_rate_limit(request, bucket="learning_path_generate")
    verify_origin_allowed(request)
    data = learning_path_service.retry_subject_item(
        db, user=user, run_id=run_id, subject_id=subject_id
    )
    return GenerationRunOut(**data)


@router.get("/subjects", response_model=list[SavedSubjectLearningPathSummaryOut])
def list_saved_subjects(
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> list[SavedSubjectLearningPathSummaryOut]:
    """Read-only list of saved subjects & existing learning paths (zero quota consumed)."""
    _syllabi, saved_subjects, _state = dashboard_service.build_saved_subjects_summary(db, user=user)
    return [SavedSubjectLearningPathSummaryOut(**s) for s in saved_subjects]


@router.get("/subjects/{subject_id}", response_model=SubjectLearningPathOut)
def get_subject_learning_path(
    subject_id: uuid.UUID,
    preferred_language: Literal["en", "hi", "both"] | None = Query(default=None),
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> SubjectLearningPathOut:
    data = learning_path_service.get_subject_learning_path(
        db,
        user=user,
        subject_id=subject_id,
        preferred_language=preferred_language,
    )
    return SubjectLearningPathOut(**data)


@router.post("/subjects/{subject_id}/primary-playlist", response_model=SubjectLearningPathOut)
def select_subject_primary_playlist(
    subject_id: uuid.UUID,
    payload: SelectPrimaryPlaylistRequest,
    request: Request,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> SubjectLearningPathOut:
    """Explicitly promote a candidate playlist to primary (requires confirmed=true)."""
    check_auth_rate_limit(request, bucket="primary_playlist_select")
    verify_origin_allowed(request)
    data = learning_path_service.select_primary_playlist(
        db,
        user=user,
        subject_id=subject_id,
        playlist_resource_id=payload.playlist_resource_id,
        preferred_language=payload.preferred_language,
        confirmed=payload.confirmed,
    )
    return SubjectLearningPathOut(**data)
