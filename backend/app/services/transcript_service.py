"""Compliant transcript ingestion, parsing, chunking, provenance, and tier mapping.

Strict policy compliance:
- Accepts ONLY permitted sources: creator OAuth captions, open-licensed transcripts,
  contributor submissions, user-provided transcripts, official description chapters,
  or explicit `none_available` records.
- NEVER scrapes YouTube, NEVER calls youtube-transcript-api, and NEVER attempts to
  bypass third-party `captions.download` OAuth edit restrictions.
"""

import hashlib
import re
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.models.resource import Resource, ResourceTranscript
from app.models.user import User
from app.services import storage_service

_ALLOWED_SOURCE_TYPES = {
    "creator_oauth_caption",
    "open_licensed_transcript",
    "contributor_submitted",
    "user_provided",
    "description_chapters_only",
    "none_available",
}

_FULL_TRANSCRIPT_SOURCES = {
    "creator_oauth_caption",
    "open_licensed_transcript",
    "contributor_submitted",
    "user_provided",
}

_TS_RE = re.compile(
    r"(?:(?P<h>\d{1,2}):)?(?P<m>\d{1,2}):(?P<s>\d{2})(?:[.,](?P<ms>\d{1,3}))?"
)
_VTT_CUE_RE = re.compile(
    r"(?P<start>(?:\d{1,2}:)?\d{1,2}:\d{2}(?:[.,]\d{1,3})?)\s*-->\s*"
    r"(?P<end>(?:\d{1,2}:)?\d{1,2}:\d{2}(?:[.,]\d{1,3})?)"
)
_CHAPTER_LINE_RE = re.compile(
    r"^\s*(?:[-*•]\s*)?(?:\(?\[?)?(?P<ts>(?:\d{1,2}:)?\d{1,2}:\d{2})(?:\)?\]?)?"
    r"[\s\-–—:|]+(?P<title>.+?)\s*$"
)
_HTML_TAG_RE = re.compile(r"<[^>]+>")


def _to_seconds(raw: str) -> int:
    match = _TS_RE.fullmatch(raw.strip())
    if not match:
        raise ValueError(f"Invalid timestamp: {raw}")
    h = int(match.group("h") or 0)
    m = int(match.group("m") or 0)
    s = int(match.group("s") or 0)
    return h * 3600 + m * 60 + s


def _clean_caption_text(raw: str) -> str:
    text = _HTML_TAG_RE.sub("", raw)
    return re.sub(r"\s+", " ", text).strip()


def parse_vtt_or_srt(content: str) -> list[dict[str, Any]]:
    """Parse WebVTT or SRT subtitles into timestamp-bounded segments."""
    segments: list[dict[str, Any]] = []
    blocks = re.split(r"\r?\n\r?\n+", content.strip())
    for block in blocks:
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if not lines:
            continue
        if lines[0].upper().startswith(("WEBVTT", "NOTE", "STYLE", "REGION")):
            continue
        cue_idx = None
        for idx, line in enumerate(lines[:2]):
            if _VTT_CUE_RE.search(line):
                cue_idx = idx
                break
        if cue_idx is None:
            continue
        cue_match = _VTT_CUE_RE.search(lines[cue_idx])
        if cue_match is None:
            continue
        start_sec = _to_seconds(cue_match.group("start"))
        end_sec = _to_seconds(cue_match.group("end"))
        if end_sec < start_sec:
            end_sec = start_sec
        body = _clean_caption_text(" ".join(lines[cue_idx + 1 :]))
        if not body:
            continue
        segments.append({"start_sec": start_sec, "end_sec": end_sec, "text": body[:2000]})
    return segments


def parse_description_chapters(description: str | None) -> list[dict[str, Any]]:
    """Extract timestamped chapter markers from an official video description."""
    if not description:
        return []
    chapters: list[dict[str, Any]] = []
    for line in description.splitlines():
        match = _CHAPTER_LINE_RE.match(line)
        if not match:
            continue
        try:
            start_sec = _to_seconds(match.group("ts"))
        except ValueError:
            continue
        title = _clean_caption_text(match.group("title"))
        if len(title) < 2:
            continue
        chapters.append({"start_sec": start_sec, "end_sec": None, "text": title[:500]})

    # Sort and populate end_sec bounds where sequential chapters exist
    chapters.sort(key=lambda c: c["start_sec"])
    for idx in range(len(chapters) - 1):
        nxt = chapters[idx + 1]["start_sec"]
        if nxt >= chapters[idx]["start_sec"]:
            chapters[idx]["end_sec"] = nxt
    return chapters


def parse_plain_transcript(content: str) -> list[dict[str, Any]]:
    """Split untimed plain transcript text into clean paragraph segments."""
    segments: list[dict[str, Any]] = []
    paragraphs = [p.strip() for p in re.split(r"\r?\n\r?\n+", content.strip()) if p.strip()]
    if len(paragraphs) == 1 and len(paragraphs[0]) > 1500:
        # Break long single-block transcripts on sentence boundaries
        raw = re.sub(r"\s+", " ", paragraphs[0])
        sentences = re.split(r"(?<=[.?!।])\s+", raw)
        buf = ""
        for sent in sentences:
            if len(buf) + len(sent) + 1 > 1200 and buf:
                segments.append({"start_sec": None, "end_sec": None, "text": buf.strip()})
                buf = sent
            else:
                buf = f"{buf} {sent}".strip()
        if buf:
            segments.append({"start_sec": None, "end_sec": None, "text": buf.strip()})
        return segments

    for para in paragraphs:
        cleaned = re.sub(r"\s+", " ", para).strip()
        if cleaned:
            segments.append({"start_sec": None, "end_sec": None, "text": cleaned[:2000]})
    return segments


def parse_transcript_content(content: str, fmt: str) -> list[dict[str, Any]]:
    if fmt in {"vtt", "srt"}:
        segs = parse_vtt_or_srt(content)
        if not segs:
            raise AppError(
                code="INVALID_TRANSCRIPT_FORMAT",
                message=f"Could not parse any valid timestamped cues from {fmt.upper()} content.",
                status_code=400,
            )
        return segs
    if fmt == "chapters":
        segs = parse_description_chapters(content)
        if not segs:
            raise AppError(
                code="NO_CHAPTERS_FOUND",
                message="No timestamped chapter markers were found in the supplied text.",
                status_code=400,
            )
        return segs
    return parse_plain_transcript(content)


def build_full_text(segments: list[dict[str, Any]]) -> str:
    return "\n".join(str(s.get("text", "")).strip() for s in segments if s.get("text")).strip()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def chunk_transcript_segments(
    segments: list[dict[str, Any]],
    *,
    max_chars: int = 1100,
    overlap_segments: int = 1,
) -> list[dict[str, Any]]:
    """Build overlapping timestamp-bounded chunks for embedding and excerpt verification."""
    chunks: list[dict[str, Any]] = []
    if not segments:
        return chunks

    i = 0
    chunk_index = 0
    n = len(segments)
    while i < n:
        buf_texts: list[str] = []
        start_sec: int | None = None
        end_sec: int | None = None
        total_len = 0
        j = i
        while j < n:
            seg = segments[j]
            seg_text = str(seg.get("text") or "").strip()
            if not seg_text:
                j += 1
                continue
            if buf_texts and total_len + len(seg_text) + 1 > max_chars:
                break
            if start_sec is None and seg.get("start_sec") is not None:
                start_sec = int(seg["start_sec"])
            if seg.get("end_sec") is not None:
                end_sec = int(seg["end_sec"])
            elif seg.get("start_sec") is not None:
                end_sec = int(seg["start_sec"])
            buf_texts.append(seg_text)
            total_len += len(seg_text) + 1
            j += 1

        if buf_texts:
            text_blob = " ".join(buf_texts)
            if start_sec is not None and end_sec is not None and end_sec < start_sec:
                end_sec = start_sec
            chunks.append(
                {
                    "chunk_index": chunk_index,
                    "start_sec": start_sec,
                    "end_sec": end_sec,
                    "text": text_blob,
                    "content_hash": sha256_text(text_blob),
                }
            )
            chunk_index += 1

        if j >= n:
            break
        next_i = max(i + 1, j - overlap_segments)
        i = next_i

    return chunks


def resolve_evidence_tier(
    transcript: ResourceTranscript | None, *, has_official_toc: bool = False
) -> str:
    """Map transcript provenance & verification status strictly onto the Evidence Ladder."""
    if transcript is not None and transcript.verification_status != "rejected":
        if transcript.source_type in _FULL_TRANSCRIPT_SOURCES and transcript.segments_json:
            if transcript.verification_status == "verified":
                return "tier1_transcript_verified"
            return "tier1_transcript_unverified"
        if transcript.source_type == "description_chapters_only" and transcript.segments_json:
            return "tier2_chapters_description"
    if has_official_toc:
        return "official_syllabus_toc"
    if transcript is not None and transcript.source_type == "none_available":
        return "none_insufficient"
    return "tier3_title_metadata_only"


def get_best_transcript(db: Session, *, resource_id: uuid.UUID) -> ResourceTranscript | None:
    """Select the strongest non-rejected transcript for a resource without mutating records."""
    rows = list(
        db.execute(
            select(ResourceTranscript).where(
                ResourceTranscript.resource_id == resource_id,
                ResourceTranscript.verification_status != "rejected",
            )
        )
        .scalars()
        .all()
    )
    if not rows:
        return None

    rank = {
        "creator_oauth_caption": 0,
        "open_licensed_transcript": 1,
        "contributor_submitted": 2,
        "user_provided": 3,
        "description_chapters_only": 4,
        "none_available": 5,
    }
    rows.sort(
        key=lambda r: (
            0 if r.verification_status == "verified" else 1,
            rank.get(r.source_type, 9),
        )
    )
    return rows[0]


def submit_transcript(
    db: Session,
    *,
    resource_id: uuid.UUID,
    actor: User,
    source_type: str,
    fmt: str,
    language: str,
    content: str,
    license_note: str | None = None,
) -> ResourceTranscript:
    """Validate, parse, deduplicate, and store a compliant transcript with provenance."""
    if source_type not in _ALLOWED_SOURCE_TYPES:
        raise AppError(
            code="INVALID_TRANSCRIPT_SOURCE",
            message="Unsupported or non-compliant transcript source type.",
            status_code=400,
        )

    res = db.get(Resource, resource_id)
    if res is None or not res.is_active:
        raise AppError(code="NOT_FOUND", message="Resource not found.", status_code=404)

    # Students may only submit `user_provided` transcripts (and never self-verify).
    if actor.role == "student" and source_type != "user_provided":
        raise AppError(
            code="FORBIDDEN",
            message=(
                "Students can only submit 'user_provided' transcripts. "
                "Other provenance types require contributor or admin permissions."
            ),
            status_code=403,
        )

    if source_type == "open_licensed_transcript" and not (license_note and license_note.strip()):
        raise AppError(
            code="LICENSE_NOTE_REQUIRED",
            message="A license note (e.g. CC BY-SA 4.0) is required for open-licensed transcripts.",
            status_code=400,
        )

    if source_type == "none_available":
        segments: list[dict[str, Any]] = []
        full_text = ""
        digest = None
        storage_key = None
    else:
        segments = parse_transcript_content(content, fmt)
        full_text = build_full_text(segments)
        if not full_text:
            raise AppError(
                code="EMPTY_TRANSCRIPT",
                message="Transcript contains no usable text.",
                status_code=400,
            )
        digest = sha256_text(full_text)
        existing = db.execute(
            select(ResourceTranscript).where(
                ResourceTranscript.resource_id == resource_id,
                ResourceTranscript.source_type == source_type,
                ResourceTranscript.language == language,
                ResourceTranscript.sha256_hash == digest,
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing

        storage_key = f"transcripts/{resource_id}/{digest}.txt"
        storage_service.put_bytes(
            storage_key=storage_key,
            data=full_text.encode("utf-8"),
            content_type="text/plain; charset=utf-8",
        )

    verification_status = "unverified"
    if actor.role == "admin" and source_type == "creator_oauth_caption":
        verification_status = "verified"

    row = ResourceTranscript(
        resource_id=resource_id,
        source_type=source_type,
        language=language,
        full_text_storage_key=storage_key,
        segments_json=segments,
        license_note=license_note.strip() if license_note else None,
        sha256_hash=digest,
        verification_status=verification_status,
        submitted_by=actor.id,
        fetched_at=datetime.now(UTC),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def extract_chapters_from_resource_description(
    db: Session, *, resource_id: uuid.UUID, actor: User
) -> ResourceTranscript:
    """Create a Tier-2 transcript record from timestamped chapters in stored metadata."""
    res = db.get(Resource, resource_id)
    if res is None or not res.is_active:
        raise AppError(code="NOT_FOUND", message="Resource not found.", status_code=404)

    chapters = parse_description_chapters(res.description)
    if not chapters:
        raise AppError(
            code="NO_CHAPTERS_FOUND",
            message=(
                "No timestamped chapters were found in this resource's stored description. "
                "Upload a compliant transcript instead."
            ),
            status_code=400,
        )

    full_text = build_full_text(chapters)
    digest = sha256_text(full_text)
    existing = db.execute(
        select(ResourceTranscript).where(
            ResourceTranscript.resource_id == resource_id,
            ResourceTranscript.source_type == "description_chapters_only",
            ResourceTranscript.language == res.language,
            ResourceTranscript.sha256_hash == digest,
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing

    storage_key = f"transcripts/{resource_id}/chapters-{digest}.txt"
    storage_service.put_bytes(
        storage_key=storage_key,
        data=full_text.encode("utf-8"),
        content_type="text/plain; charset=utf-8",
    )

    row = ResourceTranscript(
        resource_id=resource_id,
        source_type="description_chapters_only",
        language=res.language if res.language in {"en", "hi", "hinglish", "other"} else "en",
        full_text_storage_key=storage_key,
        segments_json=chapters,
        license_note="Parsed from stored official resource description metadata.",
        sha256_hash=digest,
        verification_status="unverified",
        submitted_by=actor.id,
        fetched_at=datetime.now(UTC),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def verify_transcript(
    db: Session,
    *,
    transcript_id: uuid.UUID,
    verification_status: str,
    license_note: str | None = None,
) -> ResourceTranscript:
    if verification_status not in {"verified", "rejected"}:
        raise AppError(
            code="INVALID_VERIFICATION_STATUS",
            message="verification_status must be 'verified' or 'rejected'.",
            status_code=400,
        )
    row = db.get(ResourceTranscript, transcript_id)
    if row is None:
        raise AppError(code="NOT_FOUND", message="Transcript not found.", status_code=404)
    if verification_status == "verified" and row.source_type == "none_available":
        raise AppError(
            code="CANNOT_VERIFY_EMPTY",
            message="Cannot mark a 'none_available' placeholder as verified.",
            status_code=400,
        )
    row.verification_status = verification_status
    if license_note is not None:
        row.license_note = license_note.strip() or row.license_note
    db.commit()
    db.refresh(row)
    return row


def serialize_transcript(row: ResourceTranscript) -> dict[str, Any]:
    segs = list(row.segments_json or [])
    return {
        "id": row.id,
        "resource_id": row.resource_id,
        "source_type": row.source_type,
        "language": row.language,
        "full_text_storage_key": row.full_text_storage_key,
        "segment_count": len(segs),
        "segments_preview": segs[:8],
        "license_note": row.license_note,
        "sha256_hash": row.sha256_hash,
        "verification_status": row.verification_status,
        "submitted_by": row.submitted_by,
        "fetched_at": row.fetched_at,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }
