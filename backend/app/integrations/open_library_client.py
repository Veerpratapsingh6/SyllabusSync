"""Official Open Library REST API client (keyless, polite User-Agent, cached)."""

import logging
import threading
import time
from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.exceptions import AppError
from app.services import quota_service

logger = logging.getLogger(__name__)
_OL_SEARCH_URL = "https://openlibrary.org/search.json"
_MIN_INTERVAL_SECONDS = 0.4  # ~2.5 req/s polite rate limit with identified User-Agent
_rate_lock = threading.Lock()
_last_call_ts = 0.0


def _polite_throttle() -> None:
    global _last_call_ts
    with _rate_lock:
        elapsed = time.monotonic() - _last_call_ts
        if elapsed < _MIN_INTERVAL_SECONDS:
            time.sleep(_MIN_INTERVAL_SECONDS - elapsed)
        _last_call_ts = time.monotonic()


def search_books(db: Session, *, query: str, max_results: int = 10) -> list[dict[str, Any]]:
    """Search Open Library bibliographic API with local caching and rate throttling."""
    params = {"q": query.strip(), "limit": max(1, min(20, max_results))}
    cache_key = quota_service.build_cache_key("open_library", params)
    cached = quota_service.get_cached_response(db, cache_key)
    if isinstance(cached, list):
        return cached

    settings = get_settings()
    _polite_throttle()
    try:
        resp = httpx.get(
            _OL_SEARCH_URL,
            params=params,
            headers={"User-Agent": settings.open_library_user_agent},
            timeout=12.0,
        )
        resp.raise_for_status()
        payload = resp.json()
    except httpx.HTTPError as exc:
        logger.warning("Open Library API request failed", extra={"extra_data": {"err": str(exc)}})
        raise AppError(
            code="OPEN_LIBRARY_ERROR",
            message="Open Library API request failed.",
            status_code=502,
        ) from exc

    normalized: list[dict[str, Any]] = []
    for doc in payload.get("docs", []):
        work_key = doc.get("key")
        if not work_key:
            continue
        isbns = doc.get("isbn") or []
        isbn_10 = next((i for i in isbns if len(i) == 10), None)
        isbn_13 = next((i for i in isbns if len(i) == 13), None)
        pub_year = doc.get("first_publish_year")
        if not isinstance(pub_year, int) or not (1800 <= pub_year <= 2100):
            pub_year = None
        cover_id = doc.get("cover_i")
        publishers = doc.get("publisher") or []
        langs = doc.get("language") or []
        lang_code = "hi" if "hin" in langs else "en"
        normalized.append(
            {
                "external_provider": "open_library",
                "external_id": work_key,
                "title": doc.get("title") or "Untitled Book",
                "author_or_instructor": ", ".join((doc.get("author_name") or [])[:4]) or None,
                "publisher": publishers[0] if publishers else None,
                "publication_year": pub_year,
                "description": None,
                "isbn_10": isbn_10,
                "isbn_13": isbn_13,
                "url": f"https://openlibrary.org{work_key}",
                "preview_url": None,
                "info_url": f"https://openlibrary.org{work_key}",
                "thumbnail_url": (
                    f"https://covers.openlibrary.org/b/id/{cover_id}-M.jpg" if cover_id else None
                ),
                "language": lang_code,
                "cost_type": "library_only",
                "legal_link_type": "library_catalog",
                "edition": None,
                "is_chapter_mapping_verified": False,
                "metadata_source": "open_library_api",
            }
        )

    quota_service.set_cached_response(
        db, cache_key=cache_key, provider="open_library", response_data=normalized, ttl_hours=336
    )
    return normalized
