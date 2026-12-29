"""Regression tests for base_llm_client retry policy, log redaction, and model config."""

import json
import logging
import uuid
from collections.abc import Generator
from types import SimpleNamespace

import pytest
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.exceptions import AppError
from app.database import engine
from app.models.ops import ApiQuotaUsage
from app.services import quota_service
from app.services.ai import base_llm_client


class _DummyOut(BaseModel):
    answer: str


class _FakeError(Exception):
    def __init__(self, message: str, code: int | None = None) -> None:
        super().__init__(message)
        self.code = code


class _CaptureHandler(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.records: list[tuple[str, object]] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append((record.getMessage(), getattr(record, "extra_data", None)))


@pytest.fixture
def db() -> Generator[Session, None, None]:
    connection = engine.connect()
    outer_tx = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        outer_tx.rollback()
        connection.close()


def _isolate_llm_quota(db: Session) -> None:
    db.query(ApiQuotaUsage).filter(
        ApiQuotaUsage.provider == "gemini_llm",
        ApiQuotaUsage.usage_date == quota_service.today_pt(),
    ).delete(synchronize_session=False)
    db.flush()


@pytest.mark.parametrize("status_code", [400, 401, 403, 404])
def test_non_retryable_http_errors_fail_fast_and_sanitize_logs(
    db: Session, monkeypatch: pytest.MonkeyPatch, status_code: int
) -> None:
    _isolate_llm_quota(db)
    canary = "SUPER_SECRET_KEY_CANARY_4242"
    monkeypatch.setattr(get_settings(), "gemini_api_key", canary)
    monkeypatch.setattr(base_llm_client.time, "sleep", lambda *_: None)

    calls = {"count": 0}

    class _FakeModels:
        def generate_content(self, **_kw):  # type: ignore[no-untyped-def]
            calls["count"] += 1
            raise _FakeError(f"HTTP {status_code} url=https://api?key={canary}", code=status_code)

    monkeypatch.setattr(
        base_llm_client.genai,
        "Client",
        lambda **_kw: SimpleNamespace(models=_FakeModels()),
    )

    handler = _CaptureHandler()
    logger = logging.getLogger("app.services.ai.base_llm_client")
    logger.addHandler(handler)
    logger.setLevel(logging.ERROR)
    try:
        with pytest.raises(AppError) as exc:
            base_llm_client.generate_structured_json(
                db,
                system_prompt="sys",
                user_prompt=f"non-retryable-{status_code}-{uuid.uuid4().hex}",
                output_schema=_DummyOut,
                max_retries=2,
            )
    finally:
        logger.removeHandler(handler)

    assert exc.value.code == "AI_EXTRACTION_FAILED"
    assert calls["count"] == 1  # Fail fast — ZERO retries!
    serialized = json.dumps(handler.records, default=str)
    assert canary not in serialized
    assert canary not in exc.value.message
    assert "url=https://api" not in serialized
    assert handler.records[0][1] == {"error_type": "_FakeError", "status_code": status_code}


@pytest.mark.parametrize("status_code", [429, 500, 502, 503, None])
def test_retryable_errors_and_timeouts_retry_then_succeed(
    db: Session, monkeypatch: pytest.MonkeyPatch, status_code: int | None
) -> None:
    _isolate_llm_quota(db)
    monkeypatch.setattr(get_settings(), "gemini_api_key", "dummy-retry-test-key")
    sleeps: list[float] = []
    monkeypatch.setattr(base_llm_client.time, "sleep", lambda s: sleeps.append(s))

    calls = {"count": 0}

    class _FakeModels:
        def generate_content(self, **_kw):  # type: ignore[no-untyped-def]
            calls["count"] += 1
            if calls["count"] < 3:
                if status_code is None:
                    raise TimeoutError("transient timeout")
                raise _FakeError(f"Transient {status_code}", code=status_code)
            return SimpleNamespace(
                text='{"answer": "ok"}',
                usage_metadata=SimpleNamespace(
                    prompt_token_count=10, candidates_token_count=5
                ),
            )

    monkeypatch.setattr(
        base_llm_client.genai,
        "Client",
        lambda **_kw: SimpleNamespace(models=_FakeModels()),
    )

    out, meta = base_llm_client.generate_structured_json(
        db,
        system_prompt="sys",
        user_prompt=f"retryable-{status_code}-{uuid.uuid4().hex}",
        output_schema=_DummyOut,
        max_retries=2,
    )
    assert out.answer == "ok"
    assert meta["cached"] is False
    assert calls["count"] == 3  # Initial + 2 retries
    assert len(sleeps) == 2


def test_configured_gemini_model_is_not_deprecated() -> None:
    deprecated = {"gemini-2.5-flash", "gemini-1.5-flash", "gemini-1.5-pro", "gemini-1.0-pro"}
    effective_model = get_settings().gemini_model
    assert effective_model not in deprecated
    assert effective_model == "gemini-3.5-flash-lite"
