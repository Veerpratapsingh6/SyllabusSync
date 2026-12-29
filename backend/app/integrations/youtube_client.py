"""Official YouTube Data API v3 client with strict quota buckets, caching, and retries.

Important policy compliance:
- Tracks `youtube_search` (separate default 100 calls/day bucket) independently from
  `youtube_general` (10,000 units/day pool).
- Reads `contentDetails.caption` boolean cheaply via `videos.list` (1 unit per 50 videos)
  instead of wasting 50-unit `captions.list` calls blindly.
- Never attempts to download third-party captions (`captions.download` requires OAuth edit
  rights on owned/managed videos only) and never scrapes YouTube.
"""

import logging
import random
import re
import time
from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.exceptions import AppError
from app.services import quota_service

logger = logging.getLogger(__name__)

_YT_API_BASE = "https://www.googleapis.com/youtube/v3"
_ISO_DUR_RE = re.compile(r"^P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$")


def parse_iso8601_duration(raw: str | None) -> int | None:
    if not raw:
        return None
    match = _ISO_DUR_RE.match(raw.strip())
    if not match:
        return None
    days = int(match.group(1) or 0)
    hours = int(match.group(2) or 0)
    minutes = int(match.group(3) or 0)
    seconds = int(match.group(4) or 0)
    return days * 86400 + hours * 3600 + minutes * 60 + seconds


def _request_youtube(
    db: Session,
    *,
    endpoint: str,
    params: dict[str, Any],
    quota_bucket: str,
    quota_cost: int,
    hard_limit: int,
    cache_ttl_hours: int = 168,
) -> dict[str, Any]:
    cache_key = quota_service.build_cache_key("youtube", {"endpoint": endpoint, "params": params})
    cached = quota_service.get_cached_response(db, cache_key)
    if isinstance(cached, dict):
        return cached

    settings = get_settings()
    if not settings.youtube_api_key:
        raise AppError(
            code="YOUTUBE_NOT_CONFIGURED",
            message=(
                "YOUTUBE_API_KEY is not configured. Add it to backend/.env for live YouTube "
                "discovery (internal catalog and NPTEL imports continue to work)."
            ),
            status_code=503,
        )

    quota_service.consume_quota(db, provider=quota_bucket, units=quota_cost, hard_limit=hard_limit)

    request_params = {**params, "key": settings.youtube_api_key}
    last_exc: Exception | None = None
    for attempt in range(3):
        try:
            response = httpx.get(f"{_YT_API_BASE}/{endpoint}", params=request_params, timeout=15.0)
            if response.status_code in {429, 500, 502, 503, 504} and attempt < 2:
                time.sleep((1.5**attempt) + random.uniform(0.1, 0.4))  # noqa: S311
                continue
            response.raise_for_status()
            data = response.json()
            quota_service.set_cached_response(
                db,
                cache_key=cache_key,
                provider="youtube",
                response_data=data,
                ttl_hours=cache_ttl_hours,
            )
            return data
        except httpx.HTTPError as exc:
            last_exc = exc
            if attempt < 2:
                time.sleep((1.5**attempt) + random.uniform(0.1, 0.4))  # noqa: S311
                continue

    logger.error("YouTube API call failed", extra={"extra_data": {"endpoint": endpoint}})
    raise AppError(
        code="YOUTUBE_API_ERROR",
        message="YouTube Data API request failed. Please try again later.",
        status_code=502,
    ) from last_exc


def search_resources(
    db: Session,
    *,
    query: str,
    resource_kind: str = "video",  # "video" or "playlist"
    language: str = "en",
    max_results: int = 10,
) -> list[dict[str, Any]]:
    """Search YouTube consuming 1 call from the isolated `youtube_search` daily bucket."""
    settings = get_settings()
    safe_max = max(1, min(50, max_results))
    params: dict[str, Any] = {
        "part": "snippet",
        "q": query.strip(),
        "type": "playlist" if resource_kind == "playlist" else "video",
        "maxResults": safe_max,
        "safeSearch": "strict",
    }
    if language in {"en", "hi"}:
        params["relevanceLanguage"] = language

    data = _request_youtube(
        db,
        endpoint="search",
        params=params,
        quota_bucket="youtube_search",
        quota_cost=1,
        hard_limit=settings.youtube_search_daily_limit,
        cache_ttl_hours=168,  # 7 days
    )
    return list(data.get("items", []))


def fetch_videos_metadata(db: Session, *, video_ids: list[str]) -> list[dict[str, Any]]:
    """Fetch snippet + contentDetails (duration + caption presence boolean) in batches of 50."""
    settings = get_settings()
    unique_ids = list(dict.fromkeys(vid for vid in video_ids if vid))
    results: list[dict[str, Any]] = []
    for i in range(0, len(unique_ids), 50):
        batch = unique_ids[i : i + 50]
        data = _request_youtube(
            db,
            endpoint="videos",
            params={"part": "snippet,contentDetails", "id": ",".join(batch)},
            quota_bucket="youtube_general",
            quota_cost=1,
            hard_limit=settings.youtube_general_daily_limit,
            cache_ttl_hours=72,
        )
        results.extend(data.get("items", []))
    return results


def fetch_playlist_details(db: Session, *, playlist_id: str) -> dict[str, Any] | None:
    settings = get_settings()
    data = _request_youtube(
        db,
        endpoint="playlists",
        params={"part": "snippet,contentDetails", "id": playlist_id},
        quota_bucket="youtube_general",
        quota_cost=1,
        hard_limit=settings.youtube_general_daily_limit,
        cache_ttl_hours=72,
    )
    items = data.get("items", [])
    return items[0] if items else None


def fetch_playlist_items(
    db: Session, *, playlist_id: str, max_pages: int = 3
) -> list[dict[str, Any]]:
    """Fetch playlist items (1 unit/page, up to 50 items/page)."""
    settings = get_settings()
    collected: list[dict[str, Any]] = []
    page_token: str | None = None
    for _ in range(max_pages):
        params: dict[str, Any] = {
            "part": "snippet,contentDetails",
            "playlistId": playlist_id,
            "maxResults": 50,
        }
        if page_token:
            params["pageToken"] = page_token
        data = _request_youtube(
            db,
            endpoint="playlistItems",
            params=params,
            quota_bucket="youtube_general",
            quota_cost=1,
            hard_limit=settings.youtube_general_daily_limit,
            cache_ttl_hours=72,
        )
        collected.extend(data.get("items", []))
        page_token = data.get("nextPageToken")
        if not page_token:
            break
    return collected
