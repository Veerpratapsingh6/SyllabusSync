import secrets
from functools import lru_cache
from typing import Literal

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_WEAK_SECRET_MARKERS = ("change_me", "dev_only", "secret", "example", "replace_with")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "SyllabusSync API"
    app_env: Literal["development", "test", "staging", "production"] = "development"
    debug: bool = False
    log_level: str = "INFO"
    api_v1_prefix: str = "/api/v1"

    # Database
    database_url: str = (
        "postgresql+psycopg://syllabussync:change_me_local_only@localhost:5432/syllabussync"
    )
    direct_database_url: str = (
        "postgresql+psycopg://syllabussync:change_me_local_only@localhost:5432/syllabussync"
    )
    db_pool_size: int = 5
    db_max_overflow: int = 10

    # Auth & Security (ephemeral secret generated per process in dev/test if unset)
    jwt_secret_key: str = ""
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 7
    cookie_secure: bool = False
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"

    # CORS & frontend links
    cors_allowed_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    frontend_base_url: str = "http://localhost:5173"

    # Auth hardening & token lifetimes
    auth_rate_limit_per_minute: int = 10
    rate_limit_enabled: bool = True
    lockout_threshold: int = 5
    lockout_minutes: int = 15
    email_verification_expire_hours: int = 24
    password_reset_expire_minutes: int = 30

    # Transactional email (optional in dev; SMTP or Resend in prod)
    resend_api_key: str = ""
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    email_from: str = "no-reply@syllabussync.org"

    # Embeddings (locked per blueprint)
    gemini_embedding_model: str = "gemini-embedding-001"
    gemini_embedding_dimensions: int = 768

    # External API keys (server-side only; never exposed to frontend)
    gemini_api_key: str = ""
    youtube_api_key: str = ""
    # Single shared configurable YouTube Data API v3 daily pool (Pacific Time reset).
    # Legacy youtube_search_daily_limit / youtube_general_daily_limit kept for backward compat.
    youtube_daily_quota_limit: int = 10000
    youtube_search_unit_cost: int = 100
    youtube_read_unit_cost: int = 1
    youtube_user_daily_limit: int = 2500
    youtube_search_daily_limit: int = 100
    youtube_general_daily_limit: int = 10000
    google_books_api_key: str = ""
    open_library_user_agent: str = "SyllabusSync/0.1 (contact: admin@syllabussync.org)"

    # Storage / PDF / OCR / Worker settings (Phase 4)
    s3_endpoint: str = ""
    s3_bucket: str = ""
    s3_access_key_id: str = ""
    s3_secret_access_key: str = ""
    s3_region: str = "auto"
    local_storage_dir: str = ".local_storage"
    presigned_url_expire_seconds: int = 900
    max_pdf_upload_bytes: int = 15_728_640  # 15 MB
    max_pdf_pages: int = 50
    upload_daily_limit_per_user: int = 15

    # PyMuPDF / Tesseract OCR & Gemini extraction
    tesseract_cmd: str = ""
    ocr_dpi: int = 180
    ocr_max_page_pixels: int = 16_000_000
    ocr_text_threshold_chars: int = 40
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_fallback_model: str = ""
    gemini_timeout_seconds: int = 60
    gemini_daily_request_limit: int = 200
    gemini_embed_daily_limit: int = 1500
    embedding_batch_size: int = 32
    coverage_min_similarity_strong: float = 0.72
    coverage_min_similarity_partial: float = 0.52

    # Background worker
    embedded_worker_enabled: bool = True
    worker_poll_seconds: float = 0.5
    worker_stale_lock_seconds: int = 600

    @field_validator("api_v1_prefix")
    @classmethod
    def validate_prefix(cls, value: str) -> str:
        if not value.startswith("/") or value.endswith("/"):
            raise ValueError("api_v1_prefix must start with '/' and not end with '/'")
        return value

    @field_validator("gemini_embedding_dimensions")
    @classmethod
    def validate_embedding_dims(cls, value: int) -> int:
        if value <= 0 or value > 2000:
            raise ValueError("gemini_embedding_dimensions must be in (0, 2000] for pgvector HNSW")
        return value

    @model_validator(mode="after")
    def enforce_production_security(self) -> "Settings":
        if self.app_env == "production":
            lowered = self.jwt_secret_key.lower()
            if len(self.jwt_secret_key) < 32 or any(m in lowered for m in _WEAK_SECRET_MARKERS):
                raise ValueError(
                    "JWT_SECRET_KEY must be a strong random secret (>= 32 chars) in production."
                )
            if not self.cookie_secure:
                raise ValueError("COOKIE_SECURE must be true in production.")
            if "*" in self.parsed_cors_origins:
                raise ValueError("Wildcard CORS origin '*' is forbidden in production.")
            if self.debug:
                raise ValueError("DEBUG must be false in production.")
        elif not self.jwt_secret_key:
            self.jwt_secret_key = secrets.token_urlsafe(48)
        return self

    @property
    def parsed_cors_origins(self) -> list[str]:
        return [o.strip() for o in self.cors_allowed_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
