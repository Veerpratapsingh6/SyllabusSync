"""Standard Book Finder service: syllabus-first textbooks + legal availability links."""

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.core.url_validator import canonicalize_url
from app.integrations import google_books_client, open_library_client
from app.models.academic import Subject, SyllabusTextbook, Topic, Unit
from app.models.resource import Resource, ResourceTopic
from app.models.user import User


def search_legal_books(
    db: Session, *, query: str, max_results: int = 10
) -> tuple[list[dict[str, Any]], list[str]]:
    """Query Google Books first, falling back gracefully to Open Library (zero piracy links)."""
    notices: list[str] = []
    results: list[dict[str, Any]] = []

    try:
        results = google_books_client.search_books(db, query=query, max_results=max_results)
    except AppError as exc:
        notices.append(exc.message)

    if not results:
        try:
            ol_results = open_library_client.search_books(db, query=query, max_results=max_results)
            results.extend(ol_results)
        except AppError as exc:
            notices.append(exc.message)

    return results, notices


def _upsert_book_resource(
    db: Session, *, item: dict[str, Any], created_by: uuid.UUID | None
) -> Resource:
    canon = canonicalize_url(item["url"])
    ext_provider = item["external_provider"]
    ext_id = item.get("external_id")

    existing = db.execute(
        select(Resource).where(
            (Resource.canonical_url == canon)
            | (
                (Resource.external_provider == ext_provider)
                & (Resource.external_id == ext_id)
                & (Resource.external_id.is_not(None))
            )
        )
    ).scalars().first()
    if existing is not None:
        return existing

    row = Resource(
        resource_type="textbook",
        title=item["title"][:360],
        description=item.get("description"),
        author_or_instructor=(item.get("author_or_instructor") or "")[:240] or None,
        url=item["url"],
        canonical_url=canon,
        external_provider=ext_provider,
        external_id=ext_id,
        language=item.get("language", "en"),
        difficulty_level="unspecified",
        cost_type=item.get("cost_type", "library_only"),
        publication_year=item.get("publication_year"),
        publisher=item.get("publisher"),
        edition=item.get("edition"),  # Never fabricated
        isbn_10=item.get("isbn_10"),
        isbn_13=item.get("isbn_13"),
        legal_link_type=item.get("legal_link_type", "unverified"),
        thumbnail_url=item.get("thumbnail_url"),
        metadata_json={
            "preview_url": item.get("preview_url"),
            "info_url": item.get("info_url"),
            "is_chapter_mapping_verified": False,
        },
        metadata_source=item["metadata_source"],
        verification_status="unverified",
        created_by=created_by,
    )
    db.add(row)
    db.flush()
    return row


def get_subject_books(db: Session, *, subject_id: uuid.UUID) -> dict[str, Any]:
    subject = db.get(Subject, subject_id)
    if subject is None:
        raise AppError(code="NOT_FOUND", message="Subject not found.", status_code=404)

    textbooks = list(
        db.execute(
            select(SyllabusTextbook).where(SyllabusTextbook.subject_id == subject.id)
        )
        .scalars()
        .all()
    )
    tb_out: list[dict[str, Any]] = []
    linked_ids: set[uuid.UUID] = set()
    for tb in textbooks:
        linked = db.get(Resource, tb.resource_id) if tb.resource_id else None
        if linked is not None:
            linked_ids.add(linked.id)
        tb_out.append(
            {
                "id": tb.id,
                "raw_citation_text": tb.raw_citation_text,
                "extracted_title": tb.extracted_title,
                "extracted_author": tb.extracted_author,
                "extracted_publisher": tb.extracted_publisher,
                "extracted_edition": tb.extracted_edition,
                "book_role": tb.book_role,
                "relevant_chapters_text": tb.relevant_chapters_text,
                "is_chapter_mapping_verified": tb.is_chapter_mapping_verified,
                "extraction_confidence": tb.extraction_confidence,
                "source_page_number": tb.source_page_number,
                "linked_resource": linked,
            }
        )

    sub_topic_ids = (
        select(Topic.id)
        .join(Unit, Unit.id == Topic.unit_id)
        .where(Unit.subject_id == subject.id)
    )
    supp_books = list(
        db.execute(
            select(Resource)
            .join(ResourceTopic, ResourceTopic.resource_id == Resource.id)
            .where(
                ResourceTopic.topic_id.in_(sub_topic_ids),
                Resource.resource_type.in_(("textbook", "book_chapter")),
                Resource.is_active.is_(True),
            )
            .distinct()
        )
        .scalars()
        .all()
    )
    supp_filtered = [b for b in supp_books if b.id not in linked_ids]

    return {
        "subject_id": subject.id,
        "subject_code": subject.code,
        "subject_title": subject.title,
        "syllabus_textbooks": tb_out,
        "supplementary_books": supp_filtered,
    }


def enrich_book_resource(db: Session, *, resource_id: uuid.UUID, actor: User) -> Resource:
    res = db.get(Resource, resource_id)
    if res is None or res.resource_type not in {"textbook", "book_chapter"}:
        raise AppError(code="NOT_FOUND", message="Book resource not found.", status_code=404)

    query = (
        res.isbn_13
        or res.isbn_10
        or " ".join(filter(None, [res.title, res.author_or_instructor]))
    )
    items, _notices = search_legal_books(db, query=query, max_results=3)
    if not items:
        return res

    best = items[0]
    res.publisher = res.publisher or best.get("publisher")
    res.publication_year = res.publication_year or best.get("publication_year")
    res.isbn_10 = res.isbn_10 or best.get("isbn_10")
    res.isbn_13 = res.isbn_13 or best.get("isbn_13")
    res.thumbnail_url = res.thumbnail_url or best.get("thumbnail_url")
    res.description = res.description or best.get("description")
    res.metadata_json = {
        **(res.metadata_json or {}),
        "enriched_by": str(actor.id),
        "preview_url": best.get("preview_url"),
        "info_url": best.get("info_url"),
    }
    db.commit()
    db.refresh(res)
    return res
