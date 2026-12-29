"""Learning resource discovery, topic ranking, and bookmark endpoints (/api/v1)."""

import uuid

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import (
    check_auth_rate_limit,
    get_current_user,
    get_optional_current_user,
    verify_origin_allowed,
)
from app.models.user import User
from app.schemas.academic import PaginatedResponse
from app.schemas.resource import (
    BookmarkCreateRequest,
    BookmarkOut,
    DiscoverResourcesRequest,
    DiscoverResourcesResponse,
    ResourceDetailOut,
    ResourceOut,
)
from app.services import resource_service
from app.services.ai import resource_discovery_service

router = APIRouter(tags=["resources"])


@router.get("/resources", response_model=PaginatedResponse[ResourceOut])
def list_resources(
    q: str | None = Query(default=None, max_length=160),
    topic_id: uuid.UUID | None = None,
    subject_id: uuid.UUID | None = None,
    language: str | None = None,
    resource_type: str | None = None,
    difficulty_level: str | None = None,
    cost_type: str | None = None,
    min_duration: int | None = Query(default=None, ge=0),
    max_duration: int | None = Query(default=None, ge=0),
    verification_status: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),  # noqa: B008
) -> PaginatedResponse[ResourceOut]:
    items, total = resource_service.list_resources(
        db,
        q=q,
        topic_id=topic_id,
        subject_id=subject_id,
        language=language,
        resource_type=resource_type,
        difficulty_level=difficulty_level,
        cost_type=cost_type,
        min_duration=min_duration,
        max_duration=max_duration,
        verification_status=verification_status,
        page=page,
        page_size=page_size,
    )
    return PaginatedResponse(
        items=[ResourceOut.model_validate(i) for i in items],
        total=total,
        page=page,
        page_size=page_size,
        has_next=(page * page_size) < total,
    )


@router.get("/resources/{resource_id}", response_model=ResourceDetailOut)
def get_resource(
    resource_id: uuid.UUID,
    user: User | None = Depends(get_optional_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> ResourceDetailOut:
    detail = resource_service.get_resource_detail(db, resource_id=resource_id, user=user)
    return ResourceDetailOut(**detail)


@router.post("/resources/discover", response_model=DiscoverResourcesResponse)
def discover(
    payload: DiscoverResourcesRequest,
    request: Request,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> DiscoverResourcesResponse:
    check_auth_rate_limit(request, bucket="resource_discover")
    verify_origin_allowed(request)
    result = resource_discovery_service.discover_resources(
        db,
        user=user,
        query=payload.query,
        topic_id=payload.topic_id,
        subject_id=payload.subject_id,
        language=payload.language,
        include_playlists=payload.include_playlists,
        max_results=payload.max_results,
    )
    return DiscoverResourcesResponse(
        discovered_count=result["discovered_count"],
        linked_count=result["linked_count"],
        official_search_links=result["official_search_links"],
        resources=[ResourceOut.model_validate(r) for r in result["resources"]],
        notices=result["notices"],
    )


@router.get("/topics/{topic_id}/resources", response_model=list[ResourceOut])
def get_topic_resources(
    topic_id: uuid.UUID,
    db: Session = Depends(get_db),  # noqa: B008
) -> list[ResourceOut]:
    rows = resource_service.list_topic_resources(db, topic_id=topic_id)
    return [ResourceOut.model_validate(r) for r in rows]


@router.get("/bookmarks", response_model=list[BookmarkOut])
def list_user_bookmarks(
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> list[BookmarkOut]:
    rows = resource_service.list_bookmarks(db, user=user)
    return [BookmarkOut(**r) for r in rows]


@router.post("/bookmarks", response_model=BookmarkOut, status_code=201)
def add_bookmark(
    payload: BookmarkCreateRequest,
    request: Request,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> BookmarkOut:
    verify_origin_allowed(request)
    row = resource_service.create_bookmark(
        db,
        user=user,
        resource_id=payload.resource_id,
        topic_id=payload.topic_id,
        note=payload.note,
    )
    return BookmarkOut(**row)


@router.delete("/bookmarks/{bookmark_id}", status_code=204)
def remove_bookmark(
    bookmark_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> None:
    verify_origin_allowed(request)
    resource_service.delete_bookmark(db, user=user, bookmark_id=bookmark_id)
