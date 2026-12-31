"""Shared API quota ledger (Pacific Time reset) and api_cache service."""

import hashlib
import json
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.models.ops import ApiCache, ApiQuotaUsage

_PT_TZ = ZoneInfo("America/Los_Angeles")


def today_pt() -> date:
    return datetime.now(_PT_TZ).date()


def build_cache_key(provider: str, params: dict[str, Any]) -> str:
    canonical = json.dumps(params, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(f"{provider}|{canonical}".encode()).hexdigest()


def get_cached_response(db: Session, cache_key: str) -> dict[str, Any] | list[Any] | None:
    row = db.get(ApiCache, cache_key)
    if row is None:
        return None
    if row.expires_at <= datetime.now(UTC):
        return None
    row.hit_count += 1
    db.commit()
    return row.response_json


def set_cached_response(
    db: Session,
    *,
    cache_key: str,
    provider: str,
    response_data: dict[str, Any] | list[Any],
    ttl_hours: int,
) -> None:
    expires_at = datetime.now(UTC) + timedelta(hours=ttl_hours)
    row = db.get(ApiCache, cache_key)
    if row is None:
        db.add(
            ApiCache(
                cache_key=cache_key,
                provider=provider,
                response_json=response_data,
                expires_at=expires_at,
                hit_count=0,
            )
        )
    else:
        row.response_json = response_data
        row.expires_at = expires_at
    db.commit()


def _ensure_quota_row_locked(
    db: Session,
    *,
    provider: str,
    usage_date: date,
    hard_limit: int,
) -> ApiQuotaUsage:
    """Race-free upsert + SELECT ... FOR UPDATE on (provider, usage_date)."""
    if hard_limit <= 0:
        raise ValueError("hard_limit must be positive.")
    soft_limit = max(1, int(hard_limit * 0.8))

    # Atomic ON CONFLICT DO NOTHING avoids concurrent first-of-day IntegrityError races.
    stmt = (
        pg_insert(ApiQuotaUsage)
        .values(
            provider=provider,
            usage_date=usage_date,
            units_used=0,
            soft_limit=soft_limit,
            hard_limit=hard_limit,
        )
        .on_conflict_do_nothing(index_elements=["provider", "usage_date"])
    )
    db.execute(stmt)

    row = db.execute(
        select(ApiQuotaUsage)
        .where(ApiQuotaUsage.provider == provider, ApiQuotaUsage.usage_date == usage_date)
        .with_for_update()
    ).scalar_one()

    # Keep configured hard/soft limits in sync if operator changed env configuration.
    if row.hard_limit != hard_limit or row.soft_limit != soft_limit:
        row.hard_limit = hard_limit
        row.soft_limit = soft_limit
    return row


def consume_quota(
    db: Session,
    *,
    provider: str,
    units: int,
    hard_limit: int,
    usage_date: date | None = None,
) -> ApiQuotaUsage:
    """Atomically check and increment daily PT-timezone quota for an external provider."""
    if units <= 0:
        raise ValueError("Quota units must be positive.")
    effective_date = usage_date or today_pt()
    row = _ensure_quota_row_locked(
        db, provider=provider, usage_date=effective_date, hard_limit=hard_limit
    )

    if row.units_used + units > row.hard_limit:
        raise AppError(
            code="PROVIDER_QUOTA_EXCEEDED",
            message=(
                f"Daily quota reached for '{provider}'. "
                "Cached results remain available until midnight PT reset."
            ),
            status_code=429,
            details={
                "provider": provider,
                "usage_date": effective_date.isoformat(),
                "units_used": row.units_used,
                "hard_limit": row.hard_limit,
                "units_requested": units,
            },
        )
    row.units_used += units
    db.commit()
    db.refresh(row)
    return row


def get_quota_snapshot(
    db: Session, *, provider: str, hard_limit: int, usage_date: date | None = None
) -> dict[str, Any]:
    """Return read-only daily PT quota snapshot without mutating units_used."""
    effective_date = usage_date or today_pt()
    row = db.execute(
        select(ApiQuotaUsage).where(
            ApiQuotaUsage.provider == provider,
            ApiQuotaUsage.usage_date == effective_date,
        )
    ).scalar_one_or_none()
    used = row.units_used if row is not None else 0
    return {
        "provider": provider,
        "usage_date": effective_date.isoformat(),
        "units_used": used,
        "hard_limit": hard_limit,
        "remaining": max(0, hard_limit - used),
        "soft_limit": max(1, int(hard_limit * 0.8)),
    }
