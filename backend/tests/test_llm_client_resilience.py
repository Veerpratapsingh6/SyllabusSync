"""Regression tests for base_llm_client retry policy, log redaction, and model config."""

import json
import logging
import uuid
from collections.abc import Generator
from types import SimpleNamespace

import pytest
from google.genai import types
from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.exceptions import AppError
from app.database import engine
from app.models.ops import ApiQuotaUsage
from app.schemas.ai_outputs import ExtractedSyllabusPayload, ExtractedTopic
from app.schemas.coverage import CoverageLLMVerdict
from app.schemas.planner import AIStudyTipsOutput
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
    assert handler.records[0][1] == {
        "model": get_settings().gemini_model,
        "error_type": "_FakeError",
        "status_code": status_code,
    }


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


@pytest.mark.parametrize(
    "schema_cls",
    [ExtractedSyllabusPayload, CoverageLLMVerdict, AIStudyTipsOutput],
)
def test_ai_output_schemas_accepted_by_google_genai_schema_converter(
    schema_cls: type[BaseModel],
) -> None:
    """B1 regression: all Gemini output schemas must convert cleanly via google-genai Schema."""
    from google.genai._transformers import process_schema, t_schema

    json_schema = schema_cls.model_json_schema()
    serialized = json.dumps(json_schema)
    assert "exclusiveMinimum" not in serialized
    assert "exclusiveMaximum" not in serialized

    process_schema(json_schema, client=None)
    sdk_schema = t_schema(None, schema_cls)
    assert sdk_schema is not None
    validated_sdk_schema = types.Schema.model_validate(sdk_schema.model_dump(exclude_none=True))
    assert validated_sdk_schema.type is not None

    if schema_cls is ExtractedSyllabusPayload:
        # Preserve exact validation semantics for integer estimated_minutes (must be >= 1)
        with pytest.raises(ValidationError):
            ExtractedTopic(title="Graphs", estimated_minutes=0)
        with pytest.raises(ValidationError):
            ExtractedTopic(title="Graphs", estimated_minutes=-5)
        ok_topic = ExtractedTopic(title="Graphs", estimated_minutes=1)
        assert ok_topic.estimated_minutes == 1


def test_fallback_model_used_only_on_transient_503_and_logs_safely(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    _isolate_llm_quota(db)
    canary = "FALLBACK_SECRET_CANARY_999"
    monkeypatch.setattr(get_settings(), "gemini_api_key", canary)
    monkeypatch.setattr(get_settings(), "gemini_fallback_model", "gemini-fallback-test")
    monkeypatch.setattr(base_llm_client.time, "sleep", lambda *_: None)

    models_called: list[str] = []

    class _FakeModels:
        def generate_content(self, **kw):  # type: ignore[no-untyped-def]
            models_called.append(kw["model"])
            if kw["model"] == get_settings().gemini_model:
                raise _FakeError(f"503 unavailable key={canary}", code=503)
            return SimpleNamespace(
                text='{"answer": "from-fallback"}',
                usage_metadata=SimpleNamespace(prompt_token_count=8, candidates_token_count=4),
            )

    monkeypatch.setattr(
        base_llm_client.genai,
        "Client",
        lambda **_kw: SimpleNamespace(models=_FakeModels()),
    )

    handler = _CaptureHandler()
    logger = logging.getLogger("app.services.ai.base_llm_client")
    logger.addHandler(handler)
    logger.setLevel(logging.WARNING)
    try:
        out, meta = base_llm_client.generate_structured_json(
            db,
            system_prompt="sys",
            user_prompt=f"fallback-503-{uuid.uuid4().hex}",
            output_schema=_DummyOut,
            max_retries=1,
        )
    finally:
        logger.removeHandler(handler)

    assert out.answer == "from-fallback"
    assert meta["model"] == "gemini-fallback-test"
    assert meta["used_fallback_model"] is True
    assert models_called == [
        get_settings().gemini_model,
        get_settings().gemini_model,
        "gemini-fallback-test",
    ]
    serialized = json.dumps(handler.records, default=str)
    assert canary not in serialized
    assert "gemini-fallback-test" in serialized
    assert get_settings().gemini_model in serialized


def test_fallback_model_not_used_on_non_retryable_400_or_when_both_fail(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    _isolate_llm_quota(db)
    monkeypatch.setattr(get_settings(), "gemini_api_key", "dummy-fallback-key")
    monkeypatch.setattr(get_settings(), "gemini_fallback_model", "gemini-fallback-test")
    monkeypatch.setattr(base_llm_client.time, "sleep", lambda *_: None)

    models_called: list[str] = []

    class _Fake400:
        def generate_content(self, **kw):  # type: ignore[no-untyped-def]
            models_called.append(kw["model"])
            raise _FakeError("Bad request", code=400)

    monkeypatch.setattr(
        base_llm_client.genai,
        "Client",
        lambda **_kw: SimpleNamespace(models=_Fake400()),
    )
    with pytest.raises(AppError) as exc:
        base_llm_client.generate_structured_json(
            db,
            system_prompt="sys",
            user_prompt=f"no-fallback-400-{uuid.uuid4().hex}",
            output_schema=_DummyOut,
            max_retries=1,
        )
    assert exc.value.code == "AI_EXTRACTION_FAILED"
    assert models_called == [get_settings().gemini_model]

    models_called.clear()

    class _FakeBoth503:
        def generate_content(self, **kw):  # type: ignore[no-untyped-def]
            models_called.append(kw["model"])
            raise _FakeError("Overloaded", code=503)

    monkeypatch.setattr(
        base_llm_client.genai,
        "Client",
        lambda **_kw: SimpleNamespace(models=_FakeBoth503()),
    )
    with pytest.raises(AppError) as exc2:
        base_llm_client.generate_structured_json(
            db,
            system_prompt="sys",
            user_prompt=f"both-503-{uuid.uuid4().hex}",
            output_schema=_DummyOut,
            max_retries=1,
        )
    assert exc2.value.code == "AI_EXTRACTION_FAILED"
    assert models_called[-1] == "gemini-fallback-test"
