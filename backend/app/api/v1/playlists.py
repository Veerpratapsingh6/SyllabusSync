"""Playlist sync, comparison, combine engine, saved comparisons, and resource evaluation API."""

import uuid

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.database import get_db
from app.dependencies import (
    check_auth_rate_limit,
    get_current_user,
    get_optional_current_user,
    require_roles,
    verify_origin_allowed,
)
from app.models.user import User
from app.schemas.academic import PaginatedResponse
from app.schemas.playlist import (
    PlaylistAddVideoRequest,
    PlaylistComparisonRequest,
    PlaylistComparisonResponse,
    PlaylistDetailOut,
    PlaylistSummaryOut,
    PlaylistSyncRequest,
    ResourceEvaluationOut,
    SavedComparisonCreateRequest,
    SavedComparisonOut,
)
from app.schemas.syllabus import BackgroundJobOut
from app.services import job_queue_service, playlist_comparison_service, playlist_service

router = APIRouter(tags=["playlists"])


@router.get("/playlists", response_model=PaginatedResponse[PlaylistSummaryOut])
def list_playlists(
    q: str | None = Query(default=None, max_length=160),
    language: str | None = None,
    cost_type: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),  # noqa: B008
) -> PaginatedResponse[PlaylistSummaryOut]:
    items, total = playlist_service.list_playlists(
        db, q=q, language=language, cost_type=cost_type, page=page, page_size=page_size
    )
    return PaginatedResponse(
        items=[PlaylistSummaryOut(**i) for i in items],
        total=total,
        page=page,
        page_size=page_size,
        has_next=(page * page_size) < total,
    )


@router.get("/playlists/{playlist_resource_id}", response_model=PlaylistDetailOut)
def get_playlist(
    playlist_resource_id: uuid.UUID,
    db: Session = Depends(get_db),  # noqa: B008
) -> PlaylistDetailOut:
    data = playlist_service.get_playlist_detail(db, playlist_resource_id=playlist_resource_id)
    return PlaylistDetailOut(**data)


@router.post("/playlists/sync")
def sync_playlist(
    payload: PlaylistSyncRequest,
    request: Request,
    actor: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> dict[str, object]:
    check_auth_rate_limit(request, bucket="playlist_sync")
    verify_origin_allowed(request)
    if not payload.playlist_resource_id and not payload.playlist_url:
        raise AppError(
            code="PLAYLIST_REQUIRED",
            message="Provide playlist_resource_id or playlist_url.",
            status_code=400,
        )

    if payload.async_job:
        dedup_val = (
            str(payload.playlist_resource_id)
            if payload.playlist_resource_id
            else payload.playlist_url
        )
        job, _created = job_queue_service.enqueue_job(
            db,
            job_type="sync_playlist",
            payload={
                "playlist_resource_id": str(payload.playlist_resource_id)
                if payload.playlist_resource_id
                else None,
                "playlist_url": payload.playlist_url,
                "max_pages": payload.max_pages,
                "actor_id": str(actor.id),
            },
            requested_by_user_id=actor.id,
            dedup_key="playlist_url" if payload.playlist_url else "playlist_resource_id",
            dedup_value=dedup_val,
        )
        db.commit()
        db.refresh(job)
        return {"queued": True, "job": BackgroundJobOut.model_validate(job).model_dump(mode="json")}

    detail = playlist_service.sync_playlist_from_youtube(
        db,
        actor=actor,
        playlist_resource_id=payload.playlist_resource_id,
        playlist_url=payload.playlist_url,
        max_pages=payload.max_pages,
    )
    return {"queued": False, "playlist": PlaylistDetailOut(**detail).model_dump(mode="json")}


@router.post("/playlists/{playlist_resource_id}/videos", response_model=PlaylistDetailOut)
def attach_playlist_video(
    playlist_resource_id: uuid.UUID,
    payload: PlaylistAddVideoRequest,
    request: Request,
    _actor: User = Depends(require_roles("contributor", "admin")),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> PlaylistDetailOut:
    verify_origin_allowed(request)
    data = playlist_service.add_video_to_playlist(
        db,
        playlist_resource_id=playlist_resource_id,
        video_resource_id=payload.video_resource_id,
        position=payload.position,
    )
    return PlaylistDetailOut(**data)


@router.post("/playlists/compare", response_model=PlaylistComparisonResponse)
def compare_playlists(
    payload: PlaylistComparisonRequest,
    request: Request,
    user: User | None = Depends(get_optional_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> PlaylistComparisonResponse:
    verify_origin_allowed(request)
    data = playlist_comparison_service.compare_playlists(
        db,
        subject_id=payload.subject_id,
        playlist_resource_ids=payload.playlist_resource_ids,
        user=user,
        preferred_language=payload.preferred_language,
        language_filter=payload.language_filter,
        cost_filter=payload.cost_filter,
    )
    return PlaylistComparisonResponse(**data)


@router.get("/comparisons", response_model=list[SavedComparisonOut])
def list_saved_comparisons(
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> list[SavedComparisonOut]:
    rows = playlist_comparison_service.list_saved_comparisons(db, user=user)
    return [SavedComparisonOut.model_validate(r) for r in rows]


@router.post("/comparisons", response_model=SavedComparisonOut, status_code=201)
def create_saved_comparison(
    payload: SavedComparisonCreateRequest,
    request: Request,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> SavedComparisonOut:
    verify_origin_allowed(request)
    row = playlist_comparison_service.create_saved_comparison(
        db,
        user=user,
        subject_id=payload.subject_id,
        name=payload.name,
        playlist_resource_ids=payload.playlist_resource_ids,
        notes=payload.notes,
    )
    return SavedComparisonOut.model_validate(row)


@router.delete("/comparisons/{comparison_id}", status_code=204)
def delete_saved_comparison(
    comparison_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> None:
    verify_origin_allowed(request)
    playlist_comparison_service.delete_saved_comparison(db, user=user, comparison_id=comparison_id)


@router.get("/resources/{resource_id}/evaluation", response_model=ResourceEvaluationOut)
def get_resource_evaluation(
    resource_id: uuid.UUID,
    db: Session = Depends(get_db),  # noqa: B008
) -> ResourceEvaluationOut:
    data = playlist_comparison_service.evaluate_resource(db, resource_id=resource_id)
    return ResourceEvaluationOut(**data)
