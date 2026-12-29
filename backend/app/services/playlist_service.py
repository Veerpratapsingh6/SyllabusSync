"""Playlist catalog, YouTube Data API v3 sync (quota-safe, zero scraping), and curation."""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.core.url_validator import canonicalize_url, extract_youtube_playlist_id
from app.integrations import youtube_client
from app.models.resource import Playlist, PlaylistVideo, Resource, ResourceTranscript
from app.models.user import User
from app.services import transcript_service
from app.services.ai.resource_discovery_service import _detect_res_language, _upsert_youtube_video


def _parse_caption_bool(metadata_json: dict[str, Any] | None) -> bool | None:
    if not metadata_json:
        return None
    val = metadata_json.get("has_caption_metadata")
    if isinstance(val, bool):
        return val
    if isinstance(val, str):
        if val.lower() == "true":
            return True
        if val.lower() == "false":
            return False
    return None


def _summarize_playlist(db: Session, playlist: Playlist, resource: Resource) -> dict[str, Any]:
    vid_ids = list(
        db.execute(
            select(PlaylistVideo.video_resource_id).where(PlaylistVideo.playlist_id == playlist.id)
        )
        .scalars()
        .all()
    )
    caption_ready = 0
    transcript_ready = 0
    if vid_ids:
        v_rows = list(
            db.execute(select(Resource).where(Resource.id.in_(vid_ids))).scalars().all()
        )
        for v in v_rows:
            if _parse_caption_bool(v.metadata_json) is True:
                caption_ready += 1
        tx_res_ids = set(
            db.execute(
                select(ResourceTranscript.resource_id).where(
                    ResourceTranscript.resource_id.in_(vid_ids),
                    ResourceTranscript.verification_status != "rejected",
                    ResourceTranscript.source_type.in_(
                        (
                            "creator_oauth_caption",
                            "open_licensed_transcript",
                            "contributor_submitted",
                            "user_provided",
                        )
                    ),
                )
            )
            .scalars()
            .all()
        )
        transcript_ready = len(tx_res_ids)

    return {
        "playlist_id": playlist.id,
        "resource_id": resource.id,
        "title": resource.title,
        "channel_title": playlist.channel_title or resource.author_or_instructor,
        "url": resource.url,
        "language": resource.language,
        "cost_type": resource.cost_type,
        "difficulty_level": resource.difficulty_level,
        "verification_status": resource.verification_status,
        "video_count": playlist.video_count,
        "total_duration_seconds": playlist.total_duration_seconds,
        "sync_status": playlist.sync_status,
        "last_synced_at": playlist.last_synced_at,
        "caption_ready_count": caption_ready,
        "transcript_ready_count": transcript_ready,
    }


def list_playlists(
    db: Session,
    *,
    q: str | None = None,
    language: str | None = None,
    cost_type: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[dict[str, Any]], int]:
    stmt = (
        select(Playlist, Resource)
        .join(Resource, Resource.id == Playlist.resource_id)
        .where(Resource.is_active.is_(True))
    )
    if q and q.strip():
        pat = f"%{q.strip()}%"
        stmt = stmt.where(Resource.title.ilike(pat) | Playlist.channel_title.ilike(pat))
    if language:
        stmt = stmt.where(Resource.language == language)
    if cost_type:
        stmt = stmt.where(Resource.cost_type == cost_type)

    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(
        stmt.order_by(desc(Playlist.updated_at))
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return [_summarize_playlist(db, pl, res) for pl, res in rows], int(total)


def get_playlist_detail(db: Session, *, playlist_resource_id: uuid.UUID) -> dict[str, Any]:
    res = db.get(Resource, playlist_resource_id)
    if res is None or not res.is_active or res.resource_type != "youtube_playlist":
        raise AppError(code="NOT_FOUND", message="Playlist not found.", status_code=404)
    playlist = db.execute(
        select(Playlist).where(Playlist.resource_id == res.id)
    ).scalar_one_or_none()
    if playlist is None:
        raise AppError(code="NOT_FOUND", message="Playlist metadata not found.", status_code=404)

    base = _summarize_playlist(db, playlist, res)
    pvs = db.execute(
        select(PlaylistVideo, Resource)
        .join(Resource, Resource.id == PlaylistVideo.video_resource_id)
        .where(PlaylistVideo.playlist_id == playlist.id)
        .order_by(PlaylistVideo.position.asc())
    ).all()

    videos_out: list[dict[str, Any]] = []
    for pv, vres in pvs:
        tx_count = db.execute(
            select(func.count())
            .select_from(ResourceTranscript)
            .where(
                ResourceTranscript.resource_id == vres.id,
                ResourceTranscript.verification_status != "rejected",
            )
        ).scalar_one()
        best_tx = transcript_service.get_best_transcript(db, resource_id=vres.id)
        meta_toc = (vres.metadata_json or {}).get("toc_text")
        tier = transcript_service.resolve_evidence_tier(
            best_tx, has_official_toc=bool(isinstance(meta_toc, str) and meta_toc.strip())
        )
        videos_out.append(
            {
                "position": pv.position,
                "video_resource_id": vres.id,
                "title": vres.title,
                "url": vres.url,
                "duration_seconds": vres.duration_seconds,
                "language": vres.language,
                "cost_type": vres.cost_type,
                "verification_status": vres.verification_status,
                "has_caption_metadata": _parse_caption_bool(vres.metadata_json),
                "transcript_count": int(tx_count),
                "best_evidence_tier": tier,
                "added_to_playlist_at": pv.added_to_playlist_at,
            }
        )

    return {
        **base,
        "description": res.description,
        "external_id": res.external_id,
        "videos": videos_out,
    }


def add_video_to_playlist(
    db: Session,
    *,
    playlist_resource_id: uuid.UUID,
    video_resource_id: uuid.UUID,
    position: int,
) -> dict[str, Any]:
    """Attach an existing video resource to a playlist and recompute totals."""
    pl_res = db.get(Resource, playlist_resource_id)
    if pl_res is None or pl_res.resource_type != "youtube_playlist":
        raise AppError(code="NOT_FOUND", message="Playlist not found.", status_code=404)
    playlist = db.execute(
        select(Playlist).where(Playlist.resource_id == pl_res.id)
    ).scalar_one_or_none()
    if playlist is None:
        raise AppError(code="NOT_FOUND", message="Playlist metadata not found.", status_code=404)

    v_res = db.get(Resource, video_resource_id)
    if v_res is None or not v_res.is_active:
        raise AppError(code="NOT_FOUND", message="Video resource not found.", status_code=404)

    existing = db.execute(
        select(PlaylistVideo).where(
            PlaylistVideo.playlist_id == playlist.id,
            PlaylistVideo.video_resource_id == v_res.id,
        )
    ).scalar_one_or_none()
    if existing is None:
        db.add(
            PlaylistVideo(
                playlist_id=playlist.id,
                video_resource_id=v_res.id,
                position=position,
            )
        )
    else:
        existing.position = position
    db.flush()

    _recompute_playlist_totals(db, playlist)
    db.commit()
    return get_playlist_detail(db, playlist_resource_id=playlist_resource_id)


def _recompute_playlist_totals(db: Session, playlist: Playlist) -> None:
    rows = db.execute(
        select(Resource.duration_seconds)
        .join(PlaylistVideo, PlaylistVideo.video_resource_id == Resource.id)
        .where(PlaylistVideo.playlist_id == playlist.id)
    ).scalars().all()
    playlist.video_count = len(rows)
    known = [d for d in rows if d is not None and d >= 0]
    playlist.total_duration_seconds = sum(known) if known else None


def sync_playlist_from_youtube(
    db: Session,
    *,
    actor: User,
    playlist_resource_id: uuid.UUID | None = None,
    playlist_url: str | None = None,
    max_pages: int = 3,
) -> dict[str, Any]:
    """Sync playlist items and video durations/caption flags via official YouTube API v3."""
    yt_playlist_id: str | None = None
    pl_res: Resource | None = None
    playlist: Playlist | None = None

    if playlist_resource_id is not None:
        pl_res = db.get(Resource, playlist_resource_id)
        if pl_res is None or pl_res.resource_type != "youtube_playlist":
            raise AppError(code="NOT_FOUND", message="Playlist not found.", status_code=404)
        playlist = db.execute(
            select(Playlist).where(Playlist.resource_id == pl_res.id)
        ).scalar_one_or_none()
        yt_playlist_id = pl_res.external_id or extract_youtube_playlist_id(pl_res.url)
    elif playlist_url:
        safe = canonicalize_url(playlist_url)
        yt_playlist_id = extract_youtube_playlist_id(safe)
        if not yt_playlist_id:
            raise AppError(
                code="INVALID_PLAYLIST_URL",
                message="Provide a valid official YouTube playlist URL containing ?list=...",
                status_code=400,
            )
        pl_res = db.execute(
            select(Resource).where(
                (Resource.canonical_url == f"https://www.youtube.com/playlist?list={yt_playlist_id}")
                | (
                    (Resource.external_provider == "youtube")
                    & (Resource.external_id == yt_playlist_id)
                )
            )
        ).scalars().first()
        if pl_res is not None:
            playlist = db.execute(
                select(Playlist).where(Playlist.resource_id == pl_res.id)
            ).scalar_one_or_none()
    else:
        raise AppError(
            code="PLAYLIST_REQUIRED",
            message="Provide playlist_resource_id or playlist_url.",
            status_code=400,
        )

    if not yt_playlist_id:
        raise AppError(
            code="INVALID_PLAYLIST_ID",
            message="Could not determine YouTube playlist ID.",
            status_code=400,
        )

    # Fetch official playlist details (1 general unit, cached)
    details = youtube_client.fetch_playlist_details(db, playlist_id=yt_playlist_id)
    if details is None:
        raise AppError(
            code="PLAYLIST_NOT_FOUND_UPSTREAM",
            message="Playlist was not found on YouTube Data API.",
            status_code=404,
        )

    snippet = details.get("snippet") or {}
    title = snippet.get("title") or "Untitled Playlist"
    desc = snippet.get("description")
    url = f"https://www.youtube.com/playlist?list={yt_playlist_id}"
    lang = _detect_res_language(title, desc, "en")
    thumb = (
        ((snippet.get("thumbnails") or {}).get("medium") or {}).get("url")
        or ((snippet.get("thumbnails") or {}).get("default") or {}).get("url")
    )

    if pl_res is None:
        pl_res = Resource(
            resource_type="youtube_playlist",
            title=title[:360],
            description=desc,
            author_or_instructor=(snippet.get("channelTitle") or "")[:240] or None,
            url=url,
            canonical_url=canonicalize_url(url),
            external_provider="youtube",
            external_id=yt_playlist_id,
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
            created_by=actor.id,
        )
        db.add(pl_res)
        db.flush()
    else:
        pl_res.title = title[:360]
        pl_res.description = desc
        pl_res.author_or_instructor = (snippet.get("channelTitle") or "")[:240] or None
        pl_res.thumbnail_url = thumb or pl_res.thumbnail_url

    if playlist is None:
        playlist = Playlist(
            resource_id=pl_res.id,
            channel_title=snippet.get("channelTitle"),
            channel_id=snippet.get("channelId"),
            sync_status="pending",
        )
        db.add(playlist)
        db.flush()

    try:
        items = youtube_client.fetch_playlist_items(
            db, playlist_id=yt_playlist_id, max_pages=max_pages
        )
        video_ids: list[str] = []
        pos_by_vid: dict[str, int] = {}
        for idx, item in enumerate(items, start=1):
            cd = item.get("contentDetails") or {}
            vid = cd.get("videoId")
            if not vid:
                continue
            video_ids.append(vid)
            pos_by_vid[vid] = idx

        meta_items = (
            youtube_client.fetch_videos_metadata(db, video_ids=video_ids)
            if video_ids
            else []
        )
        upserted_by_vid: dict[str, Resource] = {}
        for m in meta_items:
            vid = m.get("id")
            if not vid:
                continue
            v_row = _upsert_youtube_video(
                db, video_item=m, fallback_lang=lang, created_by=actor.id
            )
            if v_row is not None:
                upserted_by_vid[vid] = v_row

        existing_pvs = {
            pv.video_resource_id: pv
            for pv in db.execute(
                select(PlaylistVideo).where(PlaylistVideo.playlist_id == playlist.id)
            )
            .scalars()
            .all()
        }
        for vid, v_row in upserted_by_vid.items():
            pos = pos_by_vid.get(vid, 1)
            pv = existing_pvs.get(v_row.id)
            if pv is None:
                db.add(
                    PlaylistVideo(
                        playlist_id=playlist.id,
                        video_resource_id=v_row.id,
                        position=pos,
                    )
                )
            else:
                pv.position = pos
        db.flush()

        _recompute_playlist_totals(db, playlist)
        total_remote = int((details.get("contentDetails") or {}).get("itemCount") or 0)
        playlist.sync_status = (
            "partial" if total_remote > len(upserted_by_vid) else "synced"
        )
        playlist.last_synced_at = datetime.now(UTC)
        db.commit()
    except AppError:
        playlist.sync_status = "failed"
        db.commit()
        raise

    return get_playlist_detail(db, playlist_resource_id=pl_res.id)
