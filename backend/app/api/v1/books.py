"""Standard Book Finder API endpoints for subject books, search, and enrichment."""

import uuid

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import (
    check_auth_rate_limit,
    get_current_user,
    get_optional_current_user,
    require_roles,
    verify_origin_allowed,
)
from app.models.user import User
from app.schemas.resource import BookSearchItemOut, ResourceOut, SubjectBooksResponse
from app.services.ai import book_recommendation_service

router = APIRouter(tags=["books"])


@router.get("/subjects/{subject_id}/books", response_model=SubjectBooksResponse)
def get_subject_books(
    subject_id: uuid.UUID,
    user: User | None = Depends(get_optional_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> SubjectBooksResponse:
    data = book_recommendation_service.get_subject_books(db, subject_id=subject_id, user=user)
    return SubjectBooksResponse(**data)


@router.post("/subjects/{subject_id}/books/refresh", response_model=SubjectBooksResponse)
def refresh_subject_books(
    subject_id: uuid.UUID,
    request: Request,
    max_results: int = Query(default=6, ge=1, le=12),
    actor: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> SubjectBooksResponse:
    """Explicitly discover & persist syllabus-aware legal books (cached, quota-safe)."""
    check_auth_rate_limit(request, bucket="books_refresh")
    verify_origin_allowed(request)
    data = book_recommendation_service.discover_and_save_subject_books(
        db, subject_id=subject_id, user=actor, max_results=max_results
    )
    return SubjectBooksResponse(**data)


@router.get("/books/search")
def search_books(
    q: str = Query(min_length=2, max_length=200),
    max_results: int = Query(default=10, ge=1, le=20),
    _user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> dict[str, object]:
    items, notices = book_recommendation_service.search_legal_books(
        db, query=q, max_results=max_results
    )
    return {
        "items": [BookSearchItemOut(**i).model_dump(mode="json") for i in items],
        "notices": notices,
    }


@router.post("/books/{resource_id}/enrich", response_model=ResourceOut)
def enrich_book(
    resource_id: uuid.UUID,
    request: Request,
    actor: User = Depends(require_roles("contributor", "admin")),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> ResourceOut:
    verify_origin_allowed(request)
    row = book_recommendation_service.enrich_book_resource(db, resource_id=resource_id, actor=actor)
    return ResourceOut.model_validate(row)
