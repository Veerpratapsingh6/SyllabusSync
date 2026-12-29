"""Admin-curated NPTEL/SWAYAM CSV catalog importer (no scraping; strictly ToS-compliant)."""

import csv
import io
import uuid
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote_plus

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.csv_safety import strip_csv_formula_prefix
from app.core.exceptions import AppError
from app.core.url_validator import canonicalize_url
from app.models.resource import Resource
from app.models.user import User

_ALLOWED_PROVIDERS = {"nptel", "swayam"}
_ALLOWED_TYPES = {"nptel_course", "swayam_course"}
_ALLOWED_LANGUAGES = {"en", "hi", "hinglish", "other"}
_ALLOWED_DIFFICULTY = {"beginner", "intermediate", "advanced", "unspecified"}
_REQUIRED_COLUMNS = {"title", "url", "provider"}


def build_official_search_links(query: str) -> dict[str, str]:
    """Return official referral URLs without inventing course metadata."""
    q = quote_plus(query.strip())
    return {
        "nptel_catalog": "https://nptel.ac.in/courses",
        "swayam_explorer": f"https://swayam.gov.in/explorer?searchText={q}",
    }


def import_nptel_swayam_csv(
    db: Session,
    *,
    csv_bytes: bytes,
    actor: User,
) -> dict[str, Any]:
    """Validate and idempotently import curated NPTEL/SWAYAM courses from CSV."""
    try:
        decoded = csv_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise AppError(
            code="INVALID_CSV_ENCODING",
            message="CSV file must be UTF-8 encoded.",
            status_code=400,
        ) from exc

    reader = csv.DictReader(io.StringIO(decoded))
    headers = {h.strip().lower() for h in (reader.fieldnames or []) if h}
    missing = _REQUIRED_COLUMNS - headers
    if missing:
        raise AppError(
            code="MISSING_CSV_COLUMNS",
            message=f"CSV is missing required columns: {', '.join(sorted(missing))}",
            status_code=400,
        )

    inserted = 0
    updated = 0
    skipped = 0
    errors: list[dict[str, Any]] = []

    for row_idx, raw_row in enumerate(reader, start=2):
        row = {(k or "").strip().lower(): (v or "").strip() for k, v in raw_row.items()}
        provider = row.get("provider", "").lower()
        title = strip_csv_formula_prefix(row.get("title", ""))
        raw_url = row.get("url", "")

        if provider not in _ALLOWED_PROVIDERS:
            errors.append({"row": row_idx, "error": f"Invalid provider '{provider}'."})
            skipped += 1
            continue
        if not title:
            errors.append({"row": row_idx, "error": "Title is required."})
            skipped += 1
            continue
        try:
            canon_url = canonicalize_url(raw_url)
        except AppError as exc:
            errors.append({"row": row_idx, "error": exc.message})
            skipped += 1
            continue

        ext_id = strip_csv_formula_prefix(row.get("course_id", "")) or None
        instructor = strip_csv_formula_prefix(row.get("instructor", "")) or None
        description = strip_csv_formula_prefix(row.get("description", "")) or None
        institution = strip_csv_formula_prefix(row.get("institution", "")) or None
        lang = row.get("language", "en").lower()
        if lang not in _ALLOWED_LANGUAGES:
            lang = "en"
        diff = row.get("difficulty_level", "unspecified").lower()
        if diff not in _ALLOWED_DIFFICULTY:
            diff = "unspecified"
        duration_seconds: int | None = None
        dur_raw = row.get("duration_hours", "")
        if dur_raw:
            try:
                hours = float(dur_raw)
                if hours >= 0:
                    duration_seconds = int(hours * 3600)
            except ValueError:
                pass

        res_type = "nptel_course" if provider == "nptel" else "swayam_course"
        if res_type not in _ALLOWED_TYPES:
            skipped += 1
            continue

        # Dedup by canonical_url OR (external_provider, external_id)
        filters = [Resource.canonical_url == canon_url]
        if ext_id is not None:
            filters.append(
                (Resource.external_provider == provider) & (Resource.external_id == ext_id)
            )
        existing = db.execute(select(Resource).where(or_(*filters))).scalars().first()

        metadata_json = {"institution": institution} if institution else None
        if existing is not None:
            existing.title = title
            existing.author_or_instructor = instructor or existing.author_or_instructor
            existing.description = description or existing.description
            existing.language = lang
            existing.difficulty_level = diff
            if duration_seconds is not None:
                existing.duration_seconds = duration_seconds
            if metadata_json:
                existing.metadata_json = {**(existing.metadata_json or {}), **metadata_json}
            updated += 1
        else:
            db.add(
                Resource(
                    id=uuid.uuid4(),
                    resource_type=res_type,
                    title=title,
                    description=description,
                    author_or_instructor=instructor,
                    url=raw_url,
                    canonical_url=canon_url,
                    external_provider=provider,
                    external_id=ext_id,
                    language=lang,
                    difficulty_level=diff,
                    cost_type="free",
                    duration_seconds=duration_seconds,
                    legal_link_type="official_free",
                    metadata_json=metadata_json,
                    metadata_source="admin_seed",
                    verification_status="verified",
                    verified_by=actor.id,
                    verified_at=datetime.now(UTC),
                    created_by=actor.id,
                )
            )
            inserted += 1

    db.commit()
    return {
        "inserted": inserted,
        "updated": updated,
        "skipped": skipped,
        "errors": errors,
    }
