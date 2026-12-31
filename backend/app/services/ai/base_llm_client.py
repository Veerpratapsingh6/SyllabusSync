"""Reusable Google Gemini client with caching, quota ledger, retries, and schema validation."""

import hashlib
import json
import logging
import random
import time
from datetime import UTC, datetime, timedelta
from typing import TypeVar
from zoneinfo import ZoneInfo

from google import genai
from google.genai import types
from pydantic import BaseModel, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.exceptions import AppError
from app.models.ops import ApiCache, ApiQuotaUsage

logger = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)

_PT_TZ = ZoneInfo("America/Los_Angeles")


def _today_pt():  # type: ignore[no-untyped-def]
    return datetime.now(_PT_TZ).date()


def _make_cache_key(model: str, prompt_version: str, system_prompt: str, user_prompt: str) -> str:
    raw = f"gemini|{model}|{prompt_version}|{system_prompt}|{user_prompt}".encode()
    return hashlib.sha256(raw).hexdigest()


def _check_and_increment_quota(db: Session, *, provider: str, units: int, hard_limit: int) -> None:
    usage_date = _today_pt()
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
            code="AI_QUOTA_EXCEEDED",
            message="Daily AI request quota reached. Please try again after midnight PT.",
            status_code=429,
        )
    row.units_used += units
    db.commit()


def _extract_json_text(raw_text: str) -> str:
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        lines = [line for line in lines if not line.strip().startswith("```")]
        cleaned = "\n".join(lines).strip()
    return cleaned


def generate_structured_json(
    db: Session,
    *,
    system_prompt: str,
    user_prompt: str,
    output_schema: type[T],
    prompt_version: str = "v1",
    cache_ttl_hours: int = 168,
    max_retries: int = 2,
) -> tuple[T, dict[str, object]]:
    """Call Gemini API returning strictly validated Pydantic model + usage metadata."""
    settings = get_settings()
    primary_model = settings.gemini_model
    fallback_model = (settings.gemini_fallback_model or "").strip()
    models_to_try = [primary_model]
    if fallback_model and fallback_model != primary_model:
        models_to_try.append(fallback_model)

    cache_key = _make_cache_key(primary_model, prompt_version, system_prompt, user_prompt)

    cached = db.get(ApiCache, cache_key)
    now = datetime.now(UTC)
    if cached is not None and cached.expires_at > now:
        cached.hit_count += 1
        db.commit()
        validated = output_schema.model_validate(cached.response_json)
        return validated, {"cached": True, "model": primary_model, "prompt_version": prompt_version}

    if not settings.gemini_api_key:
        raise AppError(
            code="GEMINI_NOT_CONFIGURED",
            message=(
                "GEMINI_API_KEY is not configured. Add it to backend/.env to run AI extraction."
            ),
            status_code=503,
        )

    _check_and_increment_quota(
        db,
        provider="gemini_llm",
        units=1,
        hard_limit=settings.gemini_daily_request_limit,
    )

    client = genai.Client(
        api_key=settings.gemini_api_key,
        http_options=types.HttpOptions(timeout=settings.gemini_timeout_seconds * 1000),
    )

    last_error: Exception | None = None
    last_model_used = primary_model

    for model_idx, model in enumerate(models_to_try):
        is_fallback = model_idx > 0
        # Primary gets full retries; fallback gets 1 concise attempt on transient failures.
        model_max_retries = 0 if is_fallback else max_retries
        active_prompt = user_prompt
        saw_transient_provider_error = False
        last_model_used = model

        for attempt in range(model_max_retries + 1):
            try:
                response = client.models.generate_content(
                    model=model,
                    contents=active_prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=system_prompt,
                        response_mime_type="application/json",
                        response_schema=output_schema,
                        temperature=0.1,
                    ),
                )
                raw_text = response.text or ""
                json_text = _extract_json_text(raw_text)
                parsed = json.loads(json_text)
                validated = output_schema.model_validate(parsed)

                usage_meta = getattr(response, "usage_metadata", None)
                usage_info: dict[str, object] = {
                    "cached": False,
                    "model": model,
                    "used_fallback_model": is_fallback,
                    "prompt_version": prompt_version,
                    "prompt_tokens": getattr(usage_meta, "prompt_token_count", None),
                    "output_tokens": getattr(usage_meta, "candidates_token_count", None),
                }

                if cached is None:
                    db.add(
                        ApiCache(
                            cache_key=cache_key,
                            provider="gemini",
                            response_json=validated.model_dump(mode="json"),
                            expires_at=now + timedelta(hours=cache_ttl_hours),
                            hit_count=0,
                        )
                    )
                else:
                    cached.response_json = validated.model_dump(mode="json")
                    cached.expires_at = now + timedelta(hours=cache_ttl_hours)
                db.commit()
                return validated, usage_info

            except (json.JSONDecodeError, ValidationError) as exc:
                last_error = exc
                saw_transient_provider_error = False
                if attempt < model_max_retries:
                    active_prompt = (
                        f"{user_prompt}\n\n"
                        f"PREVIOUS OUTPUT FAILED SCHEMA VALIDATION: {str(exc)[:400]}\n"
                        "Return ONLY valid JSON strictly matching the schema. "
                        "Do not invent content."
                    )
                    continue
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                err_code = getattr(exc, "code", None)
                if err_code in {400, 401, 403, 404}:
                    saw_transient_provider_error = False
                    break
                # Distinguish schema/local ValidationError from transient provider failures
                if (
                    (isinstance(err_code, int) and err_code in {429, 500, 502, 503, 504})
                    or isinstance(exc, TimeoutError)
                    or "timeout" in type(exc).__name__.lower()
                ):
                    saw_transient_provider_error = True
                else:
                    saw_transient_provider_error = False
                    break
                if attempt < model_max_retries:
                    sleep_s = (1.5**attempt) + random.uniform(0.1, 0.5)  # noqa: S311
                    time.sleep(sleep_s)
                    continue

        if (
            not is_fallback
            and len(models_to_try) > 1
            and saw_transient_provider_error
        ):
            err_status = getattr(last_error, "code", None)
            logger.warning(
                "Gemini primary model unavailable; trying configured fallback model",
                extra={
                    "extra_data": {
                        "primary_model": primary_model,
                        "fallback_model": fallback_model,
                        "failure_category": type(last_error).__name__,
                        "status_code": err_status if isinstance(err_status, int) else None,
                    }
                },
            )
            continue
        break

    err_status = getattr(last_error, "code", None)
    logger.error(
        "Gemini request failed",
        extra={
            "extra_data": {
                "model": last_model_used,
                "error_type": type(last_error).__name__,
                "status_code": err_status if isinstance(err_status, int) else None,
            }
        },
    )
    raise AppError(
        code="AI_EXTRACTION_FAILED",
        message="AI analysis failed or returned malformed output. Please retry.",
        status_code=502,
    )
