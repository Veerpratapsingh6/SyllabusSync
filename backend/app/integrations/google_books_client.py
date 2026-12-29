"""Official Google Books API client with caching, quota ledger, and legal-link discipline."""

import logging
from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.exceptions import AppError
from app.services import quota_service

logger = logging.getLogger(__name__)
_GBOOKS_BASE = "https://www.googleapis.com/books/v1/volumes"
_DAILY_LIMIT = 1000


def _map_cost_and_link_type(
    sale_info: dict[str, Any], access_info: dict[str, Any]
) -> tuple[str, str]:
    saleability = (sale_info.get("saleability") or "").upper()
    viewability = (access_info.get("viewability") or "").upper()
    if saleability == "FREE":
        return "free", "official_free"
    if viewability in {"PARTIAL", "ALL_PAGES"}:
        return "preview_only", "google_preview"
    if saleability == "FOR_SALE":
        return "paid", "publisher_purchase"
    return "paid", "unverified"


def search_books(db: Session, *, query: str, max_results: int = 10) -> list[dict[str, Any]]:
    """Search Google Books API (free-app compliant, attribution link preserved)."""
    params: dict[str, Any] = {
        "q": query.strip(),
        "maxResults": max(1, min(20, max_results)),
        "printType": "books",
    }
    cache_key = quota_service.build_cache_key("google_books", params)
    cached = quota_service.get_cached_response(db, cache_key)
    if isinstance(cached, list):
        return cached

    settings = get_settings()
    if not settings.google_books_api_key:
        raise AppError(
            code="GOOGLE_BOOKS_NOT_CONFIGURED",
            message="GOOGLE_BOOKS_API_KEY is not configured; falling back to Open Library.",
            status_code=503,
        )

    quota_service.consume_quota(
        db, provider="google_books", units=1, hard_limit=_DAILY_LIMIT
    )
    try:
        resp = httpx.get(
            _GBOOKS_BASE,
            params={**params, "key": settings.google_books_api_key},
            timeout=12.0,
        )
        resp.raise_for_status()
        payload = resp.json()
    except httpx.HTTPError as exc:
        status_code = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None
        logger.warning(
            "Google Books API request failed",
            extra={
                "extra_data": {
                    "error_type": type(exc).__name__,
                    "status_code": status_code,
                }
            },
        )
        raise AppError(
            code="GOOGLE_BOOKS_ERROR",
            message="Google Books API request failed.",
            status_code=502,
        ) from exc

    normalized: list[dict[str, Any]] = []
    for item in payload.get("items", []):
        info = item.get("volumeInfo") or {}
        sale_info = item.get("saleInfo") or {}
        access_info = item.get("accessInfo") or {}
        identifiers = {
            ident.get("type"): ident.get("identifier")
            for ident in info.get("industryIdentifiers", [])
        }
        pub_date = str(info.get("publishedDate") or "")
        pub_year = int(pub_date[:4]) if len(pub_date) >= 4 and pub_date[:4].isdigit() else None
        if pub_year is not None and not (1800 <= pub_year <= 2100):
            pub_year = None
        url = info.get("previewLink") or info.get("infoLink")
        if not url:
            continue
        cost_type, legal_link_type = _map_cost_and_link_type(sale_info, access_info)
        normalized.append(
            {
                "external_provider": "google_books",
                "external_id": item.get("id"),
                "title": info.get("title") or "Untitled Book",
                "author_or_instructor": ", ".join(info.get("authors") or []) or None,
                "publisher": info.get("publisher"),
                "publication_year": pub_year,
                "description": info.get("description"),
                "isbn_10": identifiers.get("ISBN_10"),
                "isbn_13": identifiers.get("ISBN_13"),
                "url": url,
                "preview_url": info.get("previewLink"),
                "info_url": info.get("infoLink"),
                "thumbnail_url": (info.get("imageLinks") or {}).get("thumbnail"),
                "language": "hi" if info.get("language") == "hi" else "en",
                "cost_type": cost_type,
                "legal_link_type": legal_link_type,
                "edition": None,  # Google Books rarely exposes verified edition strings
                "is_chapter_mapping_verified": False,
                "metadata_source": "google_books_api",
            }
        )

    quota_service.set_cached_response(
        db, cache_key=cache_key, provider="google_books", response_data=normalized, ttl_hours=168
    )
    return normalized
