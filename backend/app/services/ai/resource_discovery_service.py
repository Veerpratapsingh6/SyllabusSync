"""Modular resource discovery service: DB-first, quota-aware YouTube API, NPTEL links."""

import re
import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.core.url_validator import canonicalize_url
from app.integrations import nptel_swayam_catalog, youtube_client
from app.models.academic import Subject, Topic
from app.models.resource import Playlist, Resource, ResourceTopic
from app.models.user import User

_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")


def _detect_res_language(title: str, description: str | None, requested: str) -> str:
    combined = f"{title} {description or ''}"
    if _DEVANAGARI_RE.search(combined):
        return "hi"
    if "hindi" in combined.lower() or "हिन्दी" in combined or "hinglish" in combined.lower():
        return "hinglish" if "hinglish" in combined.lower() else "hi"
    return "hi" if requested == "hi" else "en"


def _compute_lexical_relevance(query: str, title: str, description: str | None) -> Decimal:
    """Deterministic keyword-overlap score (never view count alone!)."""
    q_tokens = {w for w in re.findall(r"[\w\u0900-\u097F]+", query.lower()) if len(w) > 1}
    if not q_tokens:
        return Decimal("0.500")
    t_tokens = set(re.findall(r"[\w\u0900-\u097F]+", title.lower()))
    d_tokens = set(re.findall(r"[\w\u0900-\u097F]+", (description or "").lower()))
    title_hits = len(q_tokens & t_tokens)
    desc_hits = len(q_tokens & d_tokens)
    raw = min(1.0, (0.7 * (title_hits / len(q_tokens))) + (0.3 * (desc_hits / len(q_tokens))))
    return Decimal(f"{raw:.3f}")


def _upsert_youtube_video(
    db: Session,
    *,
    video_item: dict[str, Any],
    fallback_lang: str,
    created_by: uuid.UUID | None,
) -> Resource | None:
    vid = video_item.get("id")
    if isinstance(vid, dict):
        vid = vid.get("videoId")
    if not vid:
        return None

    snippet = video_item.get("snippet") or {}
    content_details = video_item.get("contentDetails") or {}
    title = snippet.get("title") or "Untitled Video"
    desc = snippet.get("description")
    url = f"https://www.youtube.com/watch?v={vid}"
    canon = canonicalize_url(url)
    duration = youtube_client.parse_iso8601_duration(content_details.get("duration"))
    has_caption_flag = content_details.get("caption")
    lang = _detect_res_language(title, desc, fallback_lang)

    existing = db.execute(
        select(Resource).where(
            (Resource.canonical_url == canon)
            | ((Resource.external_provider == "youtube") & (Resource.external_id == vid))
        )
    ).scalars().first()
    meta = {
        "channel_title": snippet.get("channelTitle"),
        "channel_id": snippet.get("channelId"),
        "published_at": snippet.get("publishedAt"),
        "has_caption_metadata": has_caption_flag,
    }
    thumb = (
        ((snippet.get("thumbnails") or {}).get("medium") or {}).get("url")
        or ((snippet.get("thumbnails") or {}).get("default") or {}).get("url")
    )

    if existing is not None:
        existing.title = title
        existing.description = desc
        existing.author_or_instructor = snippet.get("channelTitle")
        if duration is not None:
            existing.duration_seconds = duration
        existing.thumbnail_url = thumb or existing.thumbnail_url
        existing.metadata_json = {**(existing.metadata_json or {}), **meta}
        return existing

    row = Resource(
        resource_type="youtube_video",
        title=title[:360],
        description=desc,
        author_or_instructor=(snippet.get("channelTitle") or "")[:240] or None,
        url=url,
        canonical_url=canon,
        external_provider="youtube",
        external_id=vid,
        language=lang,
        difficulty_level="unspecified",
        cost_type="free",
        duration_seconds=duration,
        legal_link_type="official_free",
        thumbnail_url=thumb,
        metadata_json=meta,
        metadata_source="youtube_api",
        verification_status="unverified",
        created_by=created_by,
    )
    db.add(row)
    db.flush()
    return row


def _upsert_youtube_playlist(
    db: Session,
    *,
    search_item: dict[str, Any],
    fallback_lang: str,
    created_by: uuid.UUID | None,
) -> Resource | None:
    id_block = search_item.get("id") or {}
    plist_id = id_block.get("playlistId") if isinstance(id_block, dict) else id_block
    if not plist_id:
        return None
    snippet = search_item.get("snippet") or {}
    title = snippet.get("title") or "Untitled Playlist"
    desc = snippet.get("description")
    url = f"https://www.youtube.com/playlist?list={plist_id}"
    canon = canonicalize_url(url)
    lang = _detect_res_language(title, desc, fallback_lang)
    thumb = (
        ((snippet.get("thumbnails") or {}).get("medium") or {}).get("url")
        or ((snippet.get("thumbnails") or {}).get("default") or {}).get("url")
    )

    existing = db.execute(
        select(Resource).where(
            (Resource.canonical_url == canon)
            | ((Resource.external_provider == "youtube") & (Resource.external_id == plist_id))
        )
    ).scalars().first()
    if existing is not None:
        return existing

    res = Resource(
        resource_type="youtube_playlist",
        title=title[:360],
        description=desc,
        author_or_instructor=(snippet.get("channelTitle") or "")[:240] or None,
        url=url,
        canonical_url=canon,
        external_provider="youtube",
        external_id=plist_id,
        language=lang,
        difficulty_level="unspecified",
        cost_type="free",
        legal_link_type="official_free",
        thumbnail_url=thumb,
        metadata_json={
            "channel_title": snippet.get("channelTitle"),
            "channel_id": snippet.get("channelId"),
            "published_at": snippet.get("publishedAt"),
        },
        metadata_source="youtube_api",
        verification_status="unverified",
        created_by=created_by,
    )
    db.add(res)
    db.flush()
    db.add(
        Playlist(
            resource_id=res.id,
            channel_title=snippet.get("channelTitle"),
            channel_id=snippet.get("channelId"),
            sync_status="pending",
        )
    )
    db.flush()
    return res


def _link_resource_to_topic(
    db: Session, *, resource: Resource, topic_id: uuid.UUID, query_text: str
) -> bool:
    exists = db.execute(
        select(ResourceTopic.id).where(
            ResourceTopic.resource_id == resource.id,
            ResourceTopic.topic_id == topic_id,
            ResourceTopic.subtopic_id.is_(None),
        )
    ).first()
    if exists is not None:
        return False
    score = _compute_lexical_relevance(query_text, resource.title, resource.description)
    db.add(
        ResourceTopic(
            resource_id=resource.id,
            topic_id=topic_id,
            subtopic_id=None,
            relevance_score=score,
            mapping_origin="ai_discovery",
            human_verification_status="unverified",
        )
    )
    db.flush()
    return True


def discover_resources(
    db: Session,
    *,
    user: User,
    query: str | None,
    topic_id: uuid.UUID | None,
    subject_id: uuid.UUID | None,
    language: str,
    include_playlists: bool,
    max_results: int,
) -> dict[str, Any]:
    """Discover educational resources DB-first, then quota-tracked YouTube API v3."""
    search_terms: list[str] = []
    if query and query.strip():
        search_terms.append(query.strip())
    if topic_id is not None:
        topic = db.get(Topic, topic_id)
        if topic is None:
            raise AppError(code="NOT_FOUND", message="Topic not found.", status_code=404)
        if not search_terms:
            search_terms.append(topic.title)
    if subject_id is not None:
        subj = db.get(Subject, subject_id)
        if subj is None:
            raise AppError(code="NOT_FOUND", message="Subject not found.", status_code=404)
        if not search_terms:
            search_terms.append(subj.title)

    if not search_terms:
        raise AppError(
            code="QUERY_REQUIRED",
            message="Provide a search query, topic_id, or subject_id.",
            status_code=400,
        )

    effective_query = search_terms[0]
    official_links = nptel_swayam_catalog.build_official_search_links(effective_query)
    notices: list[str] = []
    discovered: list[Resource] = []
    linked_count = 0

    # Step 1: Check existing curated/verified internal DB resources first (zero quota cost)
    pattern = f"%{effective_query}%"
    existing_matches = (
        db.execute(
            select(Resource)
            .where(Resource.is_active.is_(True), Resource.title.ilike(pattern))
            .limit(max_results)
        )
        .scalars()
        .all()
    )
    discovered.extend(existing_matches)

    # Step 2: Query official YouTube Data API v3 (honoring quota buckets & cache)
    langs_to_search = ["en", "hi"] if language == "both" else [language]
    for lang_code in langs_to_search:
        yt_query = f"{effective_query} lecture" if lang_code == "en" else f"{effective_query} hindi"
        try:
            video_hits = youtube_client.search_resources(
                db,
                query=yt_query,
                resource_kind="video",
                language=lang_code,
                max_results=max_results,
            )
            video_ids = [
                (hit.get("id") or {}).get("videoId")
                for hit in video_hits
                if isinstance(hit.get("id"), dict) and (hit.get("id") or {}).get("videoId")
            ]
            if video_ids:
                details = youtube_client.fetch_videos_metadata(db, video_ids=video_ids)
                for item in details:
                    res_row = _upsert_youtube_video(
                        db, video_item=item, fallback_lang=lang_code, created_by=user.id
                    )
                    if res_row is not None and res_row.id not in {r.id for r in discovered}:
                        discovered.append(res_row)

            if include_playlists:
                plist_hits = youtube_client.search_resources(
                    db,
                    query=f"{effective_query} full playlist"
                    if lang_code == "en"
                    else f"{effective_query} playlist hindi",
                    resource_kind="playlist",
                    language=lang_code,
                    max_results=max(1, min(5, max_results)),
                )
                for p_hit in plist_hits:
                    p_row = _upsert_youtube_playlist(
                        db, search_item=p_hit, fallback_lang=lang_code, created_by=user.id
                    )
                    if p_row is not None and p_row.id not in {r.id for r in discovered}:
                        discovered.append(p_row)
        except AppError as exc:
            notices.append(exc.message)
            break

    if topic_id is not None:
        for res_row in discovered:
            if _link_resource_to_topic(
                db, resource=res_row, topic_id=topic_id, query_text=effective_query
            ):
                linked_count += 1

    db.commit()
    return {
        "discovered_count": len(discovered),
        "linked_count": linked_count,
        "official_search_links": official_links,
        "resources": discovered,
        "notices": notices,
    }
