"""Standard Book Finder service: syllabus-first textbooks + legal availability links.

Strict Phase F safeguards:
- Never fabricates titles, authors, ISBNs, editions, publication years, publishers, or links.
- Blocks unauthorized/pirated textbook download domains and non-HTTP(S) schemes.
- Deduplicates by ISBN-13, ISBN-10, and normalized (title, author), preferring richer metadata.
- Normal GET /subjects/{id}/books is strictly read-only (zero Google Books / Open Library calls).
- Explicit POST /subjects/{id}/books/refresh persists cached legal recommendations without
  claiming unverified chapter or topic coverage.
"""

import re
import uuid
from decimal import Decimal
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.core.url_validator import canonicalize_url
from app.integrations import google_books_client, open_library_client
from app.models.academic import Semester, Subject, SyllabusTextbook, SyllabusVersion, Topic, Unit
from app.models.resource import Resource, ResourceTopic
from app.models.user import User

_BLOCKED_BOOK_HOSTS = frozenset(
    {
        "libgen.is",
        "libgen.rs",
        "libgen.li",
        "z-lib.org",
        "zlibrary.to",
        "annas-archive.org",
        "pdfdrive.com",
        "sci-hub.se",
        "sci-hub.st",
        "1lib.sk",
    }
)


def _normalize_text_key(val: str | None) -> str:
    if not val:
        return ""
    return re.sub(r"[^a-z0-9]+", " ", val.lower()).strip()


def _clean_isbn(val: str | None) -> str | None:
    if not val:
        return None
    cleaned = re.sub(r"[^0-9Xx]", "", val).upper()
    return cleaned if len(cleaned) in {10, 13} else None


def is_safe_book_url(url: str | None) -> bool:
    """Allow only HTTP(S) URLs and exclude known unauthorized/piracy hosts."""
    if not url or not isinstance(url, str):
        return False
    try:
        parsed = urlsplit(url.strip())
    except ValueError:
        return False
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return False
    host = parsed.hostname.lower() if parsed.hostname else ""
    return not any(host == b or host.endswith(f".{b}") for b in _BLOCKED_BOOK_HOSTS)


def _compute_metadata_completeness(book: dict[str, Any]) -> str:
    """Classify metadata richness honestly without fabricating missing fields."""
    fields = [
        book.get("author_or_instructor"),
        book.get("publisher"),
        book.get("publication_year"),
        book.get("isbn_13") or book.get("isbn_10"),
        book.get("description"),
    ]
    present = sum(1 for f in fields if f is not None and str(f).strip())
    if present >= 4:
        return "complete"
    if present >= 2:
        return "partial"
    return "minimal"


def _richness_score(item: dict[str, Any]) -> int:
    score = 0
    if item.get("external_provider") == "google_books":
        score += 2
    for key in (
        "author_or_instructor",
        "publisher",
        "publication_year",
        "isbn_13",
        "isbn_10",
        "description",
        "preview_url",
        "thumbnail_url",
    ):
        if item.get(key):
            score += 1
    return score


def _deduplicate_books(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Deduplicate books by ISBN-13, ISBN-10, then normalized (title, author)."""
    by_key: dict[str, dict[str, Any]] = {}
    ordered_keys: list[str] = []

    for item in items:
        if not is_safe_book_url(item.get("url")):
            continue
        isbn13 = _clean_isbn(item.get("isbn_13"))
        isbn10 = _clean_isbn(item.get("isbn_10"))
        title_key = _normalize_text_key(item.get("title"))
        author_key = _normalize_text_key(item.get("author_or_instructor"))
        key = (
            f"i13:{isbn13}"
            if isbn13
            else (f"i10:{isbn10}" if isbn10 else f"ta:{title_key}|{author_key}")
        )
        # Also detect collision if an already-seen book matches ISBN-10 or title+author
        existing_key = None
        if key in by_key:
            existing_key = key
        else:
            for k, prev in by_key.items():
                if (isbn13 and _clean_isbn(prev.get("isbn_13")) == isbn13) or (
                    isbn10 and _clean_isbn(prev.get("isbn_10")) == isbn10
                ):
                    existing_key = k
                    break
                if (
                    title_key
                    and _normalize_text_key(prev.get("title")) == title_key
                    and author_key
                    and _normalize_text_key(prev.get("author_or_instructor")) == author_key
                ):
                    existing_key = k
                    break

        if existing_key is None:
            by_key[key] = dict(item)
            ordered_keys.append(key)
        else:
            prev = by_key[existing_key]
            winner, loser = (
                (dict(item), prev)
                if _richness_score(item) > _richness_score(prev)
                else (prev, item)
            )
            # Fill genuinely missing attributes from the duplicate record (never invent)
            for field in (
                "author_or_instructor",
                "publisher",
                "publication_year",
                "edition",
                "isbn_10",
                "isbn_13",
                "description",
                "preview_url",
                "info_url",
                "thumbnail_url",
            ):
                if not winner.get(field) and loser.get(field):
                    winner[field] = loser[field]
            by_key[existing_key] = winner

    return [by_key[k] for k in ordered_keys]


def _ensure_subject_accessible(db: Session, *, subject_id: uuid.UUID, user: User | None) -> Subject:
    subject = db.get(Subject, subject_id)
    if subject is None or subject.is_archived:
        raise AppError(code="NOT_FOUND", message="Subject not found.", status_code=404)
    sem = db.get(Semester, subject.semester_id)
    sv = db.get(SyllabusVersion, sem.syllabus_version_id) if sem is not None else None
    if sv is not None and sv.visibility != "public_official":
        if user is None:
            raise AppError(
                code="UNAUTHORIZED",
                message="Authentication required to view private syllabus books.",
                status_code=401,
            )
        if user.role != "admin" and sv.owner_user_id != user.id:
            raise AppError(
                code="FORBIDDEN",
                message="You do not have permission to access this subject's books.",
                status_code=403,
            )
    return subject


def search_legal_books(
    db: Session, *, query: str, max_results: int = 10
) -> tuple[list[dict[str, Any]], list[str]]:
    """Query Google Books first, falling back to Open Library, deduplicated & URL-validated."""
    notices: list[str] = []
    raw_results: list[dict[str, Any]] = []

    try:
        raw_results.extend(
            google_books_client.search_books(db, query=query, max_results=max_results)
        )
    except AppError as exc:
        notices.append(exc.message)

    if len(raw_results) < max_results:
        try:
            ol_results = open_library_client.search_books(db, query=query, max_results=max_results)
            raw_results.extend(ol_results)
        except AppError as exc:
            notices.append(exc.message)

    deduped = _deduplicate_books(raw_results)[:max_results]
    return deduped, notices


def _upsert_book_resource(
    db: Session, *, item: dict[str, Any], created_by: uuid.UUID | None
) -> Resource:
    canon = canonicalize_url(item["url"])
    ext_provider = item["external_provider"]
    ext_id = item.get("external_id")
    isbn13 = _clean_isbn(item.get("isbn_13"))
    isbn10 = _clean_isbn(item.get("isbn_10"))

    filters = [Resource.canonical_url == canon]
    if ext_id:
        filters.append(
            (Resource.external_provider == ext_provider) & (Resource.external_id == ext_id)
        )
    if isbn13:
        filters.append(Resource.isbn_13 == isbn13)
    if isbn10:
        filters.append(Resource.isbn_10 == isbn10)

    from sqlalchemy import or_

    existing = db.execute(select(Resource).where(or_(*filters))).scalars().first()
    if existing is not None:
        # Enrich only missing fields; preserve existing verified data
        existing.publisher = existing.publisher or item.get("publisher")
        existing.publication_year = existing.publication_year or item.get("publication_year")
        existing.isbn_10 = existing.isbn_10 or isbn10
        existing.isbn_13 = existing.isbn_13 or isbn13
        existing.description = existing.description or item.get("description")
        existing.thumbnail_url = existing.thumbnail_url or item.get("thumbnail_url")
        db.flush()
        return existing

    preview_url = item.get("preview_url") if is_safe_book_url(item.get("preview_url")) else None
    info_url = item.get("info_url") if is_safe_book_url(item.get("info_url")) else None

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
        isbn_10=isbn10,
        isbn_13=isbn13,
        legal_link_type=item.get("legal_link_type", "unverified"),
        thumbnail_url=item.get("thumbnail_url"),
        metadata_json={
            "preview_url": preview_url,
            "info_url": info_url,
            "is_chapter_mapping_verified": False,
        },
        metadata_source=item["metadata_source"],
        verification_status="unverified",
        created_by=created_by,
    )
    db.add(row)
    db.flush()
    return row


def _serialize_recommended_book(
    res: Resource, *, relevance_scope: str, relevance_note: str
) -> dict[str, Any]:
    meta = res.metadata_json or {}
    preview_url = meta.get("preview_url") if is_safe_book_url(meta.get("preview_url")) else None
    info_url = meta.get("info_url") if is_safe_book_url(meta.get("info_url")) else None
    d = {
        "resource_id": res.id,
        "external_provider": res.external_provider,
        "external_id": res.external_id,
        "title": res.title,
        "author_or_instructor": res.author_or_instructor,
        "publisher": res.publisher,
        "publication_year": res.publication_year,
        "edition": res.edition,
        "isbn_10": res.isbn_10,
        "isbn_13": res.isbn_13,
        "description": res.description,
        "url": res.url,
        "preview_url": preview_url,
        "info_url": info_url,
        "thumbnail_url": res.thumbnail_url,
        "language": res.language,
        "cost_type": res.cost_type,
        "legal_link_type": res.legal_link_type,
        "metadata_source": res.metadata_source,
        "relevance_scope": relevance_scope,
        "relevance_note": relevance_note,
        "is_chapter_mapping_verified": bool(meta.get("is_chapter_mapping_verified", False)),
    }
    d["metadata_completeness"] = _compute_metadata_completeness(d)
    return d


def get_subject_books(
    db: Session,
    *,
    subject_id: uuid.UUID,
    user: User | None = None,
    notices: list[str] | None = None,
) -> dict[str, Any]:
    """Read-only subject textbooks & saved recommendations (zero external API calls)."""
    subject = _ensure_subject_accessible(db, subject_id=subject_id, user=user)

    textbooks = list(
        db.execute(select(SyllabusTextbook).where(SyllabusTextbook.subject_id == subject.id))
        .scalars()
        .all()
    )
    tb_out: list[dict[str, Any]] = []
    linked_ids: set[uuid.UUID] = set()
    recommended_raw: list[dict[str, Any]] = []

    for tb in textbooks:
        linked = db.get(Resource, tb.resource_id) if tb.resource_id else None
        if linked is not None:
            linked_ids.add(linked.id)
            recommended_raw.append(
                _serialize_recommended_book(
                    linked,
                    relevance_scope="syllabus_prescribed",
                    relevance_note=f"Explicitly cited in syllabus ({tb.book_role}).",
                )
            )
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
        select(Topic.id).join(Unit, Unit.id == Topic.unit_id).where(Unit.subject_id == subject.id)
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
    for b in supp_filtered:
        recommended_raw.append(
            _serialize_recommended_book(
                b,
                relevance_scope="subject_relevant",
                relevance_note=(
                    f"Subject-relevant textbook discovered for {subject.title}. "
                    "Exact chapter/topic coverage is unverified."
                ),
            )
        )

    recommended_deduped = _deduplicate_books(recommended_raw)
    return {
        "subject_id": subject.id,
        "subject_code": subject.code,
        "subject_title": subject.title,
        "syllabus_textbooks": tb_out,
        "supplementary_books": supp_filtered,
        "recommended_books": recommended_deduped,
        "notices": list(notices or []),
    }


def discover_and_save_subject_books(
    db: Session,
    *,
    subject_id: uuid.UUID,
    user: User,
    max_results: int = 6,
) -> dict[str, Any]:
    """Explicitly discover & persist legal, ISBN-deduplicated books for a subject."""
    subject = _ensure_subject_accessible(db, subject_id=subject_id, user=user)
    first_topic = db.execute(
        select(Topic)
        .join(Unit, Unit.id == Topic.unit_id)
        .where(Unit.subject_id == subject.id)
        .order_by(Unit.unit_number.asc(), Topic.display_order.asc())
        .limit(1)
    ).scalar_one_or_none()
    if first_topic is None:
        return get_subject_books(
            db,
            subject_id=subject.id,
            user=user,
            notices=["No syllabus topics exist for this subject yet."],
        )

    query = f"{subject.title} textbook"
    items, notices = search_legal_books(db, query=query, max_results=max_results)
    if not items and notices:
        return get_subject_books(db, subject_id=subject.id, user=user, notices=notices)

    for item in items:
        res = _upsert_book_resource(db, item=item, created_by=user.id)
        existing_link = db.execute(
            select(ResourceTopic).where(
                ResourceTopic.resource_id == res.id,
                ResourceTopic.topic_id == first_topic.id,
                ResourceTopic.subtopic_id.is_(None),
            )
        ).scalar_one_or_none()
        if existing_link is None:
            db.add(
                ResourceTopic(
                    resource_id=res.id,
                    topic_id=first_topic.id,
                    relevance_score=Decimal("0.600"),
                    mapping_origin="ai_discovery",
                    human_verification_status="unverified",
                )
            )
    db.commit()
    return get_subject_books(db, subject_id=subject.id, user=user, notices=notices)


def enrich_book_resource(db: Session, *, resource_id: uuid.UUID, actor: User) -> Resource:
    res = db.get(Resource, resource_id)
    if res is None or res.resource_type not in {"textbook", "book_chapter"}:
        raise AppError(code="NOT_FOUND", message="Book resource not found.", status_code=404)

    query = (
        res.isbn_13 or res.isbn_10 or " ".join(filter(None, [res.title, res.author_or_instructor]))
    )
    items, _notices = search_legal_books(db, query=query, max_results=3)
    if not items:
        return res

    best = items[0]
    res.publisher = res.publisher or best.get("publisher")
    res.publication_year = res.publication_year or best.get("publication_year")
    res.isbn_10 = res.isbn_10 or _clean_isbn(best.get("isbn_10"))
    res.isbn_13 = res.isbn_13 or _clean_isbn(best.get("isbn_13"))
    res.thumbnail_url = res.thumbnail_url or best.get("thumbnail_url")
    res.description = res.description or best.get("description")
    res.metadata_json = {
        **(res.metadata_json or {}),
        "enriched_by": str(actor.id),
        "preview_url": best.get("preview_url")
        if is_safe_book_url(best.get("preview_url"))
        else None,
        "info_url": best.get("info_url") if is_safe_book_url(best.get("info_url")) else None,
    }
    db.commit()
    db.refresh(res)
    return res
