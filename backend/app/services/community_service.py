"""Community reviews, resource reports, contributor submissions, and moderation service.

Security & governance invariants:
- Sanitizes all user-generated text (strips HTML tags & control characters).
- Validates URLs via `url_validator` (blocks SSRF/private IPs and piracy domains).
- Prevents duplicate reviews per (resource, user) and duplicate open reports.
- Prevents self-approval/self-review of contributor submissions (even by admins!).
- Records append-only `admin_activity_logs` on sensitive admin moderation/role actions.
- Creates DB-backed notifications inside the same transaction.
"""

import re
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import desc, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.core.url_validator import canonicalize_url, validate_safe_external_url
from app.models.academic import Topic
from app.models.community import ContributorSubmission, ResourceReport, ResourceReview
from app.models.resource import Resource, ResourceTopic
from app.models.user import User
from app.services import audit_log_service, notification_service

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_CTRL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")

_ALLOWED_RES_TYPES = {
    "youtube_video",
    "youtube_playlist",
    "nptel_course",
    "swayam_course",
    "textbook",
    "book_chapter",
    "notes",
    "documentation",
    "practice",
}
_ALLOWED_PROVIDERS = {
    "youtube",
    "nptel",
    "swayam",
    "google_books",
    "open_library",
    "publisher",
    "official_docs",
    "other",
}
_ALLOWED_LANGS = {"en", "hi", "hinglish", "other"}
_ALLOWED_COST_TYPES = {"free", "paid", "freemium", "preview_only", "library_only"}

_REPORT_TRANSITIONS: dict[str, set[str]] = {
    "open": {"in_review", "resolved", "dismissed"},
    "in_review": {"open", "resolved", "dismissed"},
    "resolved": set(),
    "dismissed": set(),
}

_SUBMISSION_TRANSITIONS: dict[str, set[str]] = {
    "pending": {"under_review", "needs_changes", "approved", "rejected"},
    "under_review": {"needs_changes", "approved", "rejected"},
    "needs_changes": {"under_review", "approved", "rejected"},
    "approved": set(),
    "rejected": set(),
}


def _sanitize_text(raw: str | None) -> str | None:
    if raw is None:
        return None
    cleaned = _HTML_TAG_RE.sub("", raw)
    cleaned = _CTRL_CHARS_RE.sub("", cleaned).strip()
    return cleaned or None


def _serialize_review(
    row: ResourceReview, *, res_title: str | None = None, user_name: str | None = None
) -> dict[str, Any]:
    return {
        "id": row.id,
        "resource_id": row.resource_id,
        "resource_title": res_title,
        "user_id": row.user_id,
        "reviewer_name": user_name,
        "topic_id": row.topic_id,
        "rating": row.rating,
        "review_text": row.review_text,
        "language_accuracy_rating": row.language_accuracy_rating,
        "syllabus_relevance_rating": row.syllabus_relevance_rating,
        "moderation_status": row.moderation_status,
        "helpful_count": row.helpful_count,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def _serialize_report(
    row: ResourceReport, *, res_title: str | None = None, reporter_name: str | None = None
) -> dict[str, Any]:
    return {
        "id": row.id,
        "resource_id": row.resource_id,
        "resource_title": res_title,
        "reporter_user_id": row.reporter_user_id,
        "reporter_name": reporter_name,
        "report_type": row.report_type,
        "description": row.description,
        "evidence_url": row.evidence_url,
        "status": row.status,
        "resolved_by": row.resolved_by,
        "resolution_note": row.resolution_note,
        "resolved_at": row.resolved_at,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def _serialize_submission(
    row: ContributorSubmission, *, submitter_name: str | None = None
) -> dict[str, Any]:
    return {
        "id": row.id,
        "submitted_by": row.submitted_by,
        "submitter_name": submitter_name,
        "submission_type": row.submission_type,
        "target_resource_id": row.target_resource_id,
        "target_topic_id": row.target_topic_id,
        "payload_json": row.payload_json,
        "status": row.status,
        "reviewer_id": row.reviewer_id,
        "review_note": row.review_note,
        "reviewed_at": row.reviewed_at,
        "duplicate_of_submission_id": row.duplicate_of_submission_id,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


# ---------- Student Resource Reviews ----------
def list_resource_reviews(
    db: Session, *, resource_id: uuid.UUID, viewer: User | None = None
) -> dict[str, Any]:
    res = db.execute(
        select(Resource).where(Resource.id == resource_id).with_for_update()
    ).scalar_one_or_none()
    if res is None or not res.is_active:
        raise AppError(code="NOT_FOUND", message="Resource not found.", status_code=404)

    stmt = (
        select(ResourceReview, User.full_name)
        .join(User, User.id == ResourceReview.user_id)
        .where(ResourceReview.resource_id == resource_id)
    )
    if viewer is None or viewer.role != "admin":
        if viewer is not None:
            stmt = stmt.where(
                (ResourceReview.moderation_status == "published")
                | (
                    (ResourceReview.user_id == viewer.id)
                    & (ResourceReview.moderation_status != "removed")
                )
            )
        else:
            stmt = stmt.where(ResourceReview.moderation_status == "published")

    rows = db.execute(stmt.order_by(desc(ResourceReview.created_at))).all()

    # Aggregates computed strictly over published reviews only
    pub_ratings = list(
        db.execute(
            select(ResourceReview.rating).where(
                ResourceReview.resource_id == resource_id,
                ResourceReview.moderation_status == "published",
            )
        )
        .scalars()
        .all()
    )
    dist = {"1": 0, "2": 0, "3": 0, "4": 0, "5": 0}
    for rt in pub_ratings:
        dist[str(rt)] = dist.get(str(rt), 0) + 1
    avg = round(sum(pub_ratings) / len(pub_ratings), 2) if pub_ratings else None

    return {
        "resource_id": resource_id,
        "average_rating": avg,
        "review_count": len(pub_ratings),
        "rating_distribution": dist,
        "items": [
            _serialize_review(rv, res_title=res.title, user_name=uname) for rv, uname in rows
        ],
    }


def create_review(
    db: Session,
    *,
    user: User,
    resource_id: uuid.UUID,
    rating: int,
    review_text: str | None = None,
    language_accuracy_rating: int | None = None,
    syllabus_relevance_rating: int | None = None,
    topic_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    res = db.execute(
        select(Resource).where(Resource.id == resource_id).with_for_update()
    ).scalar_one_or_none()
    if res is None or not res.is_active:
        raise AppError(code="NOT_FOUND", message="Resource not found.", status_code=404)
    if topic_id is not None and db.get(Topic, topic_id) is None:
        raise AppError(code="NOT_FOUND", message="Topic not found.", status_code=404)

    row = ResourceReview(
        resource_id=resource_id,
        user_id=user.id,
        topic_id=topic_id,
        rating=rating,
        review_text=_sanitize_text(review_text),
        language_accuracy_rating=language_accuracy_rating,
        syllabus_relevance_rating=syllabus_relevance_rating,
        moderation_status="published",
    )
    db.add(row)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(
            code="REVIEW_ALREADY_EXISTS",
            message="You have already reviewed this resource. Edit your existing review instead.",
            status_code=409,
        ) from exc
    db.refresh(row)
    return _serialize_review(row, res_title=res.title, user_name=user.full_name)


def update_review(
    db: Session, *, user: User, review_id: uuid.UUID, updates: dict[str, Any]
) -> dict[str, Any]:
    row = db.get(ResourceReview, review_id)
    if row is None or row.moderation_status == "removed":
        raise AppError(code="NOT_FOUND", message="Review not found.", status_code=404)
    if row.user_id != user.id:
        raise AppError(code="NOT_FOUND", message="Review not found.", status_code=404)
    for field in ("rating", "language_accuracy_rating", "syllabus_relevance_rating"):
        if field in updates and updates[field] is not None:
            setattr(row, field, updates[field])
    if "review_text" in updates:
        row.review_text = _sanitize_text(updates["review_text"])
    db.commit()
    db.refresh(row)
    res = db.get(Resource, row.resource_id)
    return _serialize_review(row, res_title=res.title if res else None, user_name=user.full_name)


def delete_review(db: Session, *, user: User, review_id: uuid.UUID) -> None:
    row = db.get(ResourceReview, review_id)
    if row is None:
        raise AppError(code="NOT_FOUND", message="Review not found.", status_code=404)
    if user.role != "admin" and row.user_id != user.id:
        raise AppError(code="NOT_FOUND", message="Review not found.", status_code=404)
    db.delete(row)
    db.commit()


def admin_list_reviews(
    db: Session,
    *,
    moderation_status: str | None = None,
    q: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[dict[str, Any]], int]:
    stmt = (
        select(ResourceReview, Resource.title, User.full_name)
        .join(Resource, Resource.id == ResourceReview.resource_id)
        .join(User, User.id == ResourceReview.user_id)
    )
    if moderation_status:
        stmt = stmt.where(ResourceReview.moderation_status == moderation_status)
    if q and q.strip():
        pat = f"%{q.strip()}%"
        stmt = stmt.where(
            Resource.title.ilike(pat)
            | ResourceReview.review_text.ilike(pat)
            | User.full_name.ilike(pat)
        )
    total = int(db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    rows = db.execute(
        stmt.order_by(desc(ResourceReview.created_at))
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return [
        _serialize_review(rv, res_title=r_title, user_name=u_name)
        for rv, r_title, u_name in rows
    ], total


def admin_moderate_review(
    db: Session,
    *,
    admin: User,
    review_id: uuid.UUID,
    moderation_status: str,
    note: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    row = db.get(ResourceReview, review_id)
    if row is None:
        raise AppError(code="NOT_FOUND", message="Review not found.", status_code=404)
    if row.moderation_status == "removed" and moderation_status != "removed":
        raise AppError(
            code="INVALID_STATE_TRANSITION",
            message="Removed reviews cannot be restored or transitioned.",
            status_code=409,
        )
    before = {"moderation_status": row.moderation_status}
    status_changed = row.moderation_status != moderation_status
    row.moderation_status = moderation_status
    audit_log_service.record_admin_action(
        db,
        actor=admin,
        action="review.moderate",
        entity_type="resource_review",
        entity_id=row.id,
        before_snapshot=before,
        after_snapshot={"moderation_status": moderation_status, "note": _sanitize_text(note)},
        ip_address=ip_address,
        user_agent=user_agent,
    )
    if status_changed and moderation_status in {"hidden", "removed", "flagged"}:
        notification_service.create_notification(
            db,
            user_id=row.user_id,
            notif_type="review_moderated",
            title=f"Your review status changed to {moderation_status}",
            message=_sanitize_text(note)
            or f"A moderator updated your review status to '{moderation_status}'.",
            link_path="/notifications",
        )
    db.commit()
    db.refresh(row)
    res = db.get(Resource, row.resource_id)
    author = db.get(User, row.user_id)
    return _serialize_review(
        row,
        res_title=res.title if res else None,
        user_name=author.full_name if author else None,
    )


# ---------- Resource Reports ----------
def create_report(
    db: Session,
    *,
    user: User,
    resource_id: uuid.UUID,
    report_type: str,
    description: str,
    evidence_url: str | None = None,
) -> dict[str, Any]:
    res = db.execute(
        select(Resource).where(Resource.id == resource_id).with_for_update()
    ).scalar_one_or_none()
    if res is None or not res.is_active:
        raise AppError(code="NOT_FOUND", message="Resource not found.", status_code=404)

    clean_desc = _sanitize_text(description)
    if not clean_desc or len(clean_desc) < 10:
        raise AppError(
            code="INVALID_DESCRIPTION",
            message="Please provide at least 10 characters describing the issue.",
            status_code=400,
        )
    safe_ev_url = (
        validate_safe_external_url(evidence_url) if evidence_url and evidence_url.strip() else None
    )

    dup = db.execute(
        select(ResourceReport.id).where(
            ResourceReport.resource_id == resource_id,
            ResourceReport.reporter_user_id == user.id,
            ResourceReport.report_type == report_type,
            ResourceReport.status.in_(("open", "in_review")),
        )
    ).first()
    if dup is not None:
        raise AppError(
            code="REPORT_ALREADY_OPEN",
            message="You already have an open report of this type for this resource.",
            status_code=409,
        )

    row = ResourceReport(
        resource_id=resource_id,
        reporter_user_id=user.id,
        report_type=report_type,
        description=clean_desc,
        evidence_url=safe_ev_url,
        status="open",
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _serialize_report(row, res_title=res.title, reporter_name=user.full_name)


def admin_list_reports(
    db: Session,
    *,
    status: str | None = None,
    report_type: str | None = None,
    q: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[dict[str, Any]], int]:
    stmt = (
        select(ResourceReport, Resource.title, User.full_name)
        .join(Resource, Resource.id == ResourceReport.resource_id)
        .outerjoin(User, User.id == ResourceReport.reporter_user_id)
    )
    if status:
        stmt = stmt.where(ResourceReport.status == status)
    if report_type:
        stmt = stmt.where(ResourceReport.report_type == report_type)
    if q and q.strip():
        pat = f"%{q.strip()}%"
        stmt = stmt.where(Resource.title.ilike(pat) | ResourceReport.description.ilike(pat))
    total = int(db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    rows = db.execute(
        stmt.order_by(desc(ResourceReport.created_at))
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return [
        _serialize_report(rp, res_title=r_title, reporter_name=u_name)
        for rp, r_title, u_name in rows
    ], total


def admin_resolve_report(
    db: Session,
    *,
    admin: User,
    report_id: uuid.UUID,
    status: str,
    resolution_note: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    row = db.get(ResourceReport, report_id)
    if row is None:
        raise AppError(code="NOT_FOUND", message="Report not found.", status_code=404)

    status_changed = row.status != status
    if status_changed and status not in _REPORT_TRANSITIONS.get(row.status, set()):
        raise AppError(
            code="INVALID_STATE_TRANSITION",
            message=f"Cannot transition report from '{row.status}' to '{status}'.",
            status_code=409,
        )

    before = {"status": row.status}
    row.status = status
    row.resolution_note = _sanitize_text(resolution_note)
    if status in {"resolved", "dismissed"}:
        row.resolved_by = admin.id
        row.resolved_at = datetime.now(UTC)

    audit_log_service.record_admin_action(
        db,
        actor=admin,
        action="report.resolve",
        entity_type="resource_report",
        entity_id=row.id,
        before_snapshot=before,
        after_snapshot={"status": status, "resolution_note": row.resolution_note},
        ip_address=ip_address,
        user_agent=user_agent,
    )
    if status_changed and row.reporter_user_id is not None:
        notification_service.create_notification(
            db,
            user_id=row.reporter_user_id,
            notif_type="report_updated",
            title=f"Resource report {status}",
            message=row.resolution_note
            or f"Your {row.report_type.replace('_', ' ')} report is now '{status}'.",
            link_path="/notifications",
        )
    db.commit()
    db.refresh(row)
    res = db.get(Resource, row.resource_id)
    rep = db.get(User, row.reporter_user_id) if row.reporter_user_id else None
    return _serialize_report(
        row,
        res_title=res.title if res else None,
        reporter_name=rep.full_name if rep else None,
    )


# ---------- Contributor Submissions ----------
def _validate_submission_payload(submission_type: str, payload: dict[str, Any]) -> dict[str, Any]:
    cleaned = dict(payload)
    if "title" in cleaned and isinstance(cleaned["title"], str):
        cleaned["title"] = _sanitize_text(cleaned["title"]) or ""
    if "description" in cleaned and isinstance(cleaned["description"], str):
        cleaned["description"] = _sanitize_text(cleaned["description"])
    if "url" in cleaned and cleaned["url"]:
        safe = validate_safe_external_url(str(cleaned["url"]))
        cleaned["url"] = safe
        cleaned["canonical_url"] = canonicalize_url(safe)
    if submission_type in {"new_resource", "missing_topic_resource"} and (
        not cleaned.get("title") or not cleaned.get("url")
    ):
        raise AppError(
            code="INVALID_SUBMISSION_PAYLOAD",
            message="Submissions of this type require both 'title' and a valid 'url'.",
            status_code=400,
        )
    return cleaned


def create_submission(
    db: Session,
    *,
    actor: User,
    submission_type: str,
    target_resource_id: uuid.UUID | None,
    target_topic_id: uuid.UUID | None,
    payload_json: dict[str, Any],
) -> dict[str, Any]:
    if target_resource_id is not None and db.get(Resource, target_resource_id) is None:
        raise AppError(code="NOT_FOUND", message="Target resource not found.", status_code=404)
    if target_topic_id is not None and db.get(Topic, target_topic_id) is None:
        raise AppError(code="NOT_FOUND", message="Target topic not found.", status_code=404)

    cleaned = _validate_submission_payload(submission_type, payload_json)

    # Check duplicate pending submission by canonical URL
    dup_id: uuid.UUID | None = None
    canon = cleaned.get("canonical_url")
    if canon:
        dup_sub = db.execute(
            select(ContributorSubmission.id).where(
                ContributorSubmission.status.in_(("pending", "under_review")),
                ContributorSubmission.payload_json["canonical_url"].astext == canon,
            )
        ).scalars().first()
        if dup_sub is not None:
            dup_id = dup_sub

    row = ContributorSubmission(
        submitted_by=actor.id,
        submission_type=submission_type,
        target_resource_id=target_resource_id,
        target_topic_id=target_topic_id,
        payload_json=cleaned,
        status="pending",
        duplicate_of_submission_id=dup_id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _serialize_submission(row, submitter_name=actor.full_name)


def list_my_submissions(
    db: Session, *, actor: User, status: str | None = None
) -> list[dict[str, Any]]:
    stmt = select(ContributorSubmission).where(ContributorSubmission.submitted_by == actor.id)
    if status:
        stmt = stmt.where(ContributorSubmission.status == status)
    rows = list(db.execute(stmt.order_by(desc(ContributorSubmission.created_at))).scalars().all())
    return [_serialize_submission(r, submitter_name=actor.full_name) for r in rows]


def update_my_submission(
    db: Session, *, actor: User, submission_id: uuid.UUID, payload_json: dict[str, Any]
) -> dict[str, Any]:
    row = db.get(ContributorSubmission, submission_id)
    if row is None or row.submitted_by != actor.id:
        raise AppError(code="NOT_FOUND", message="Submission not found.", status_code=404)
    if row.status not in {"pending", "needs_changes"}:
        raise AppError(
            code="SUBMISSION_LOCKED",
            message="Only pending or needs_changes submissions can be edited.",
            status_code=409,
        )
    row.payload_json = _validate_submission_payload(row.submission_type, payload_json)
    row.status = "pending"
    db.commit()
    db.refresh(row)
    return _serialize_submission(row, submitter_name=actor.full_name)


def list_all_submissions(
    db: Session,
    *,
    status: str | None = None,
    submission_type: str | None = None,
    q: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[dict[str, Any]], int]:
    stmt = select(ContributorSubmission, User.full_name).outerjoin(
        User, User.id == ContributorSubmission.submitted_by
    )
    if status:
        stmt = stmt.where(ContributorSubmission.status == status)
    if submission_type:
        stmt = stmt.where(ContributorSubmission.submission_type == submission_type)
    if q and q.strip():
        pat = f"%{q.strip()}%"
        stmt = stmt.where(
            ContributorSubmission.payload_json["title"].astext.ilike(pat)
            | User.full_name.ilike(pat)
        )
    total = int(db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    rows = db.execute(
        stmt.order_by(desc(ContributorSubmission.created_at))
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return [_serialize_submission(s, submitter_name=uname) for s, uname in rows], total


def review_submission(
    db: Session,
    *,
    reviewer: User,
    submission_id: uuid.UUID,
    status: str,
    review_note: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    row = db.get(ContributorSubmission, submission_id)
    if row is None:
        raise AppError(code="NOT_FOUND", message="Submission not found.", status_code=404)

    # STRICT SELF-APPROVAL / SELF-REVIEW PREVENTION
    if row.submitted_by is not None and row.submitted_by == reviewer.id:
        raise AppError(
            code="SELF_REVIEW_FORBIDDEN",
            message=(
                "Contributors and administrators cannot approve or review their own submissions."
            ),
            status_code=403,
        )

    # STRICT FINAL APPROVAL AUTHORITY: only admins may approve/reject & publish verified resources
    if status in {"approved", "rejected"} and reviewer.role != "admin":
        raise AppError(
            code="ADMIN_APPROVAL_REQUIRED",
            message=(
                "Only administrators can approve or reject submissions and publish "
                "verified resources. Contributors may mark items 'under_review' or "
                "'needs_changes'."
            ),
            status_code=403,
        )

    status_changed = row.status != status
    if status_changed and status not in _SUBMISSION_TRANSITIONS.get(row.status, set()):
        raise AppError(
            code="INVALID_STATE_TRANSITION",
            message=f"Cannot transition submission from '{row.status}' to '{status}'.",
            status_code=409,
        )

    before = {"status": row.status}
    row.status = status
    row.reviewer_id = reviewer.id
    row.review_note = _sanitize_text(review_note)
    row.reviewed_at = datetime.now(UTC)

    created_resource_id: uuid.UUID | None = None
    if status == "approved" and row.submission_type in {"new_resource", "missing_topic_resource"}:
        p = row.payload_json or {}
        raw_url = p.get("url")
        title = p.get("title")
        if raw_url and title:
            canon = canonicalize_url(str(raw_url))
            existing = db.execute(
                select(Resource).where(Resource.canonical_url == canon)
            ).scalar_one_or_none()
            if existing is None:
                res_type = p.get("resource_type")
                ext_prov = p.get("external_provider")
                lang = p.get("language")
                cost = p.get("cost_type")
                existing = Resource(
                    resource_type=res_type if res_type in _ALLOWED_RES_TYPES else "notes",
                    title=str(title)[:360],
                    description=_sanitize_text(p.get("description")),
                    author_or_instructor=_sanitize_text(p.get("author_or_instructor")),
                    url=str(raw_url),
                    canonical_url=canon,
                    external_provider=ext_prov if ext_prov in _ALLOWED_PROVIDERS else "other",
                    language=lang if lang in _ALLOWED_LANGS else "en",
                    cost_type=cost if cost in _ALLOWED_COST_TYPES else "free",
                    legal_link_type="official_free" if cost == "free" else "unverified",
                    metadata_source="contributor_submission",
                    verification_status="verified",
                    verified_by=reviewer.id,
                    verified_at=datetime.now(UTC),
                    created_by=row.submitted_by,
                )
                db.add(existing)
                db.flush()
            created_resource_id = existing.id
            row.target_resource_id = existing.id
            if row.target_topic_id is not None:
                rt_exists = db.execute(
                    select(ResourceTopic.id).where(
                        ResourceTopic.resource_id == existing.id,
                        ResourceTopic.topic_id == row.target_topic_id,
                        ResourceTopic.subtopic_id.is_(None),
                    )
                ).first()
                if rt_exists is None:
                    db.add(
                        ResourceTopic(
                            resource_id=existing.id,
                            topic_id=row.target_topic_id,
                            relevance_score=Decimal("0.850"),
                            mapping_origin="contributor",
                            human_verification_status="verified",
                            verified_by=reviewer.id,
                            verified_at=datetime.now(UTC),
                        )
                    )
                    db.flush()

    if reviewer.role == "admin":
        audit_log_service.record_admin_action(
            db,
            actor=reviewer,
            action=f"submission.{status}",
            entity_type="contributor_submission",
            entity_id=row.id,
            before_snapshot=before,
            after_snapshot={
                "status": status,
                "review_note": row.review_note,
                "created_resource_id": str(created_resource_id) if created_resource_id else None,
            },
            ip_address=ip_address,
            user_agent=user_agent,
        )

    if status_changed:
        notification_service.create_notification(
            db,
            user_id=row.submitted_by,
            notif_type="submission_reviewed",
            title=f"Submission {status.replace('_', ' ')}",
            message=row.review_note
            or f"Your {row.submission_type.replace('_', ' ')} submission is now '{status}'.",
            link_path="/contribute",
        )
    db.commit()
    db.refresh(row)
    submitter = db.get(User, row.submitted_by) if row.submitted_by else None
    return _serialize_submission(row, submitter_name=submitter.full_name if submitter else None)
