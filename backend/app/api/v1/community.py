"""Community reviews, reports, contributor submissions, and notification API (/api/v1)."""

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
from app.schemas.community import (
    NotificationListOut,
    NotificationOut,
    ReportCreateRequest,
    ReportOut,
    ResourceReviewsSummaryOut,
    ReviewCreateRequest,
    ReviewOut,
    ReviewUpdateRequest,
    SubmissionCreateRequest,
    SubmissionOut,
    SubmissionReviewRequest,
    SubmissionUpdateRequest,
)
from app.services import community_service, notification_service

router = APIRouter(tags=["community"])


# ---------- Reviews & Ratings ----------
@router.get("/resources/{resource_id}/reviews", response_model=ResourceReviewsSummaryOut)
def list_reviews(
    resource_id: uuid.UUID,
    viewer: User | None = Depends(get_optional_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> ResourceReviewsSummaryOut:
    data = community_service.list_resource_reviews(db, resource_id=resource_id, viewer=viewer)
    return ResourceReviewsSummaryOut(**data)


@router.post("/resources/{resource_id}/reviews", response_model=ReviewOut, status_code=201)
def create_review(
    resource_id: uuid.UUID,
    payload: ReviewCreateRequest,
    request: Request,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> ReviewOut:
    check_auth_rate_limit(request, bucket="review_create")
    verify_origin_allowed(request)
    data = community_service.create_review(
        db,
        user=user,
        resource_id=resource_id,
        rating=payload.rating,
        review_text=payload.review_text,
        language_accuracy_rating=payload.language_accuracy_rating,
        syllabus_relevance_rating=payload.syllabus_relevance_rating,
        topic_id=payload.topic_id,
    )
    return ReviewOut(**data)


@router.patch("/reviews/{review_id}", response_model=ReviewOut)
def update_review(
    review_id: uuid.UUID,
    payload: ReviewUpdateRequest,
    request: Request,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> ReviewOut:
    verify_origin_allowed(request)
    data = community_service.update_review(
        db, user=user, review_id=review_id, updates=payload.model_dump(exclude_unset=True)
    )
    return ReviewOut(**data)


@router.delete("/reviews/{review_id}", status_code=204)
def delete_review(
    review_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> None:
    verify_origin_allowed(request)
    community_service.delete_review(db, user=user, review_id=review_id)


# ---------- Resource Reports ----------
@router.post("/resources/{resource_id}/reports", response_model=ReportOut, status_code=201)
def create_report(
    resource_id: uuid.UUID,
    payload: ReportCreateRequest,
    request: Request,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> ReportOut:
    check_auth_rate_limit(request, bucket="report_create")
    verify_origin_allowed(request)
    data = community_service.create_report(
        db,
        user=user,
        resource_id=resource_id,
        report_type=payload.report_type,
        description=payload.description,
        evidence_url=payload.evidence_url,
    )
    return ReportOut(**data)


# ---------- Contributor Submissions ----------
@router.get("/submissions/me", response_model=list[SubmissionOut])
def list_my_submissions(
    status: str | None = None,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> list[SubmissionOut]:
    rows = community_service.list_my_submissions(db, actor=user, status=status)
    return [SubmissionOut(**r) for r in rows]


@router.get("/submissions/queue", response_model=list[SubmissionOut])
def list_peer_review_queue(
    status: str = Query(default="pending"),
    _actor: User = Depends(require_roles("contributor", "admin")),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> list[SubmissionOut]:
    rows, _total = community_service.list_all_submissions(db, status=status, page=1, page_size=50)
    return [SubmissionOut(**r) for r in rows]


@router.post("/submissions", response_model=SubmissionOut, status_code=201)
def create_submission(
    payload: SubmissionCreateRequest,
    request: Request,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> SubmissionOut:
    check_auth_rate_limit(request, bucket="submission_create")
    verify_origin_allowed(request)
    data = community_service.create_submission(
        db,
        actor=user,
        submission_type=payload.submission_type,
        target_resource_id=payload.target_resource_id,
        target_topic_id=payload.target_topic_id,
        payload_json=payload.payload_json,
    )
    return SubmissionOut(**data)


@router.patch("/submissions/{submission_id}", response_model=SubmissionOut)
def update_my_submission(
    submission_id: uuid.UUID,
    payload: SubmissionUpdateRequest,
    request: Request,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> SubmissionOut:
    verify_origin_allowed(request)
    data = community_service.update_my_submission(
        db, actor=user, submission_id=submission_id, payload_json=payload.payload_json
    )
    return SubmissionOut(**data)


@router.post("/submissions/{submission_id}/review", response_model=SubmissionOut)
def review_submission(
    submission_id: uuid.UUID,
    payload: SubmissionReviewRequest,
    request: Request,
    reviewer: User = Depends(require_roles("contributor", "admin")),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> SubmissionOut:
    verify_origin_allowed(request)
    ip = request.client.host if request.client else None
    ua = request.headers.get("user-agent")
    data = community_service.review_submission(
        db,
        reviewer=reviewer,
        submission_id=submission_id,
        status=payload.status,
        review_note=payload.review_note,
        ip_address=ip,
        user_agent=ua,
    )
    return SubmissionOut(**data)


# ---------- Notifications (strict owner-only) ----------
@router.get("/notifications", response_model=NotificationListOut)
def list_notifications(
    unread_only: bool = False,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> NotificationListOut:
    items, total, unread = notification_service.list_notifications(
        db, user=user, unread_only=unread_only, page=page, page_size=page_size
    )
    return NotificationListOut(
        items=[NotificationOut.model_validate(i) for i in items],
        total=total,
        unread_count=unread,
        page=page,
        page_size=page_size,
        has_next=(page * page_size) < total,
    )


@router.patch("/notifications/{notification_id}/read", response_model=NotificationOut)
def mark_notification_read(
    notification_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> NotificationOut:
    verify_origin_allowed(request)
    row = notification_service.mark_read(db, user=user, notification_id=notification_id)
    return NotificationOut.model_validate(row)


@router.post("/notifications/read-all")
def mark_all_notifications_read(
    request: Request,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> dict[str, int]:
    verify_origin_allowed(request)
    count = notification_service.mark_all_read(db, user=user)
    return {"marked_read": count}
