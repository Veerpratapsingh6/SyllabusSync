"""Shared API quota ledger (Pacific Time reset) and api_cache service."""

import hashlib
import json
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.models.ops import ApiCache, ApiQuotaUsage

_PT_TZ = ZoneInfo("America/Los_Angeles")


def today_pt():  # type: ignore[no-untyped-def]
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


def consume_quota(db: Session, *, provider: str, units: int, hard_limit: int) -> ApiQuotaUsage:
    """Atomically check and increment daily PT-timezone quota for an external provider."""
    if units <= 0:
        raise ValueError("Quota units must be positive.")
    usage_date = today_pt()
    row = db.execute(
        select(ApiQuotaUsage)
        .where(ApiQuotaUsage.provider == provider, ApiQuotaUsage.usage_date == usage_date)
        .with_for_update()
    ).scalar_one_or_none()

    if row is None:
        row = ApiQuotaUsage(
            provider=provider,
            usage_date=usage_date,
            units_used=0,
            soft_limit=max(1, int(hard_limit * 0.8)),
            hard_limit=hard_limit,
        )
        db.add(row)
        db.flush()

    if row.units_used + units > row.hard_limit:
        raise AppError(
            code="PROVIDER_QUOTA_EXCEEDED",
            message=(
                f"Daily quota reached for '{provider}'. "
                "Cached results remain available until midnight PT reset."
            ),
            status_code=429,
        )
    row.units_used += units
    db.commit()
    db.refresh(row)
    return row
