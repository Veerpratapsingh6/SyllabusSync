"""Resource catalog querying, topic ranking, and user-owned bookmark CRUD."""

import uuid
from typing import Any

from sqlalchemy import case, desc, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.models.academic import Subject, Topic, Unit
from app.models.planner import Bookmark
from app.models.resource import Resource, ResourceTopic
from app.models.user import User


def list_resources(
    db: Session,
    *,
    q: str | None = None,
    topic_id: uuid.UUID | None = None,
    subject_id: uuid.UUID | None = None,
    language: str | None = None,
    resource_type: str | None = None,
    difficulty_level: str | None = None,
    cost_type: str | None = None,
    min_duration: int | None = None,
    max_duration: int | None = None,
    verification_status: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[Resource], int]:
    stmt = select(Resource).where(Resource.is_active.is_(True))

    if topic_id is not None:
        matched_ids = select(ResourceTopic.resource_id).where(
            ResourceTopic.topic_id == topic_id
        )
        stmt = stmt.where(Resource.id.in_(matched_ids))
    elif subject_id is not None:
        sub_topic_ids = (
            select(Topic.id)
            .join(Unit, Unit.id == Topic.unit_id)
            .where(Unit.subject_id == subject_id)
        )
        matched_ids = select(ResourceTopic.resource_id).where(
            ResourceTopic.topic_id.in_(sub_topic_ids)
        )
        stmt = stmt.where(Resource.id.in_(matched_ids))

    if q and q.strip():
        query_str = q.strip()
        pattern = f"%{query_str}%"
        fts_match = text(
            "to_tsvector('simple', resources.title || ' ' || COALESCE(resources.description, '')) "
            "@@ plainto_tsquery('simple', :fts_q)"
        ).bindparams(fts_q=query_str)
        stmt = stmt.where(
            fts_match
            | Resource.title.ilike(pattern)
            | Resource.author_or_instructor.ilike(pattern)
        )

    if language:
        stmt = stmt.where(Resource.language == language)
    if resource_type:
        stmt = stmt.where(Resource.resource_type == resource_type)
    if difficulty_level:
        stmt = stmt.where(Resource.difficulty_level == difficulty_level)
    if cost_type:
        stmt = stmt.where(Resource.cost_type == cost_type)
    if min_duration is not None:
        stmt = stmt.where(Resource.duration_seconds >= min_duration)
    if max_duration is not None:
        stmt = stmt.where(Resource.duration_seconds <= max_duration)
    if verification_status:
        stmt = stmt.where(Resource.verification_status == verification_status)

    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()

    # Prioritize verified status and syllabus relevance over popularity
    ver_rank = case(
        (Resource.verification_status == "verified", 0),
        (Resource.verification_status == "community_pending", 1),
        (Resource.verification_status == "unverified", 2),
        else_=3,
    )
    items = (
        db.execute(
            stmt.order_by(ver_rank.asc(), desc(Resource.created_at))
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .scalars()
        .all()
    )
    return list(items), int(total)


def get_resource_detail(
    db: Session, *, resource_id: uuid.UUID, user: User | None
) -> dict[str, Any]:
    res = db.get(Resource, resource_id)
    if res is None or not res.is_active:
        raise AppError(code="NOT_FOUND", message="Resource not found.", status_code=404)

    mappings = db.execute(
        select(ResourceTopic, Topic.title)
        .join(Topic, Topic.id == ResourceTopic.topic_id)
        .where(ResourceTopic.resource_id == res.id)
        .order_by(desc(ResourceTopic.relevance_score))
    ).all()

    is_bookmarked = False
    if user is not None:
        bm = db.execute(
            select(Bookmark.id).where(
                Bookmark.user_id == user.id,
                Bookmark.resource_id == res.id,
            )
        ).first()
        is_bookmarked = bm is not None

    return {
        **{
            col: getattr(res, col)
            for col in (
                "id",
                "resource_type",
                "title",
                "description",
                "author_or_instructor",
                "url",
                "canonical_url",
                "external_provider",
                "external_id",
                "language",
                "difficulty_level",
                "cost_type",
                "duration_seconds",
                "publication_year",
                "publisher",
                "edition",
                "isbn_10",
                "isbn_13",
                "legal_link_type",
                "thumbnail_url",
                "metadata_json",
                "metadata_source",
                "verification_status",
                "is_active",
                "created_at",
                "updated_at",
            )
        },
        "topics": [
            {
                "id": rt.id,
                "topic_id": rt.topic_id,
                "topic_title": topic_title,
                "relevance_score": rt.relevance_score,
                "mapping_origin": rt.mapping_origin,
                "human_verification_status": rt.human_verification_status,
            }
            for rt, topic_title in mappings
        ],
        "is_bookmarked": is_bookmarked,
    }


def list_topic_resources(db: Session, *, topic_id: uuid.UUID) -> list[Resource]:
    topic = db.get(Topic, topic_id)
    if topic is None:
        raise AppError(code="NOT_FOUND", message="Topic not found.", status_code=404)

    ver_rank = case(
        (ResourceTopic.human_verification_status == "verified", 0),
        (Resource.verification_status == "verified", 1),
        else_=2,
    )
    return list(
        db.execute(
            select(Resource)
            .join(ResourceTopic, ResourceTopic.resource_id == Resource.id)
            .where(ResourceTopic.topic_id == topic_id, Resource.is_active.is_(True))
            .order_by(ver_rank.asc(), desc(ResourceTopic.relevance_score))
        )
        .scalars()
        .all()
    )


def list_bookmarks(db: Session, *, user: User) -> list[dict[str, Any]]:
    rows = db.execute(
        select(Bookmark, Resource)
        .join(Resource, Resource.id == Bookmark.resource_id)
        .where(Bookmark.user_id == user.id)
        .order_by(desc(Bookmark.created_at))
    ).all()
    return [
        {
            "id": bm.id,
            "user_id": bm.user_id,
            "resource_id": bm.resource_id,
            "topic_id": bm.topic_id,
            "note": bm.note,
            "created_at": bm.created_at,
            "resource": res,
        }
        for bm, res in rows
    ]


def create_bookmark(
    db: Session,
    *,
    user: User,
    resource_id: uuid.UUID,
    topic_id: uuid.UUID | None,
    note: str | None,
) -> dict[str, Any]:
    res = db.get(Resource, resource_id)
    if res is None or not res.is_active:
        raise AppError(code="NOT_FOUND", message="Resource not found.", status_code=404)
    if topic_id is not None and db.get(Topic, topic_id) is None:
        raise AppError(code="NOT_FOUND", message="Topic not found.", status_code=404)

    bm = Bookmark(user_id=user.id, resource_id=resource_id, topic_id=topic_id, note=note)
    db.add(bm)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(
            code="BOOKMARK_EXISTS",
            message="This resource is already bookmarked.",
            status_code=409,
        ) from exc
    db.refresh(bm)
    return {
        "id": bm.id,
        "user_id": bm.user_id,
        "resource_id": bm.resource_id,
        "topic_id": bm.topic_id,
        "note": bm.note,
        "created_at": bm.created_at,
        "resource": res,
    }


def delete_bookmark(db: Session, *, user: User, bookmark_id: uuid.UUID) -> None:
    bm = db.get(Bookmark, bookmark_id)
    if bm is None:
        raise AppError(code="NOT_FOUND", message="Bookmark not found.", status_code=404)
    if user.role != "admin" and bm.user_id != user.id:
        raise AppError(code="NOT_FOUND", message="Bookmark not found.", status_code=404)
    db.delete(bm)
    db.commit()


def ensure_subject_exists(db: Session, subject_id: uuid.UUID) -> Subject:
    subj = db.get(Subject, subject_id)
    if subj is None:
        raise AppError(code="NOT_FOUND", message="Subject not found.", status_code=404)
    return subj
