"""Environment-based runtime configuration for the AI CAREER MATCH web platform."""

from __future__ import annotations

import base64
import hashlib
from functools import lru_cache
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet
from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]

_DEV_JWT_DEFAULT = "aicm-local-dev-jwt-secret-key-not-for-production-2026"
_DEV_ENCRYPTION_SEED = b"aicm-local-dev-fernet-key-seed-not-for-production-2026"
_DEV_ENCRYPTION_DEFAULT = base64.urlsafe_b64encode(
    hashlib.sha256(_DEV_ENCRYPTION_SEED).digest()
).decode("ascii")

_PLACEHOLDER_MARKERS = (
    "change-me",
    "changeme",
    "placeholder",
    "your_",
    "dev-only",
    "not-for-production",
    "secret_here",
)


class WebSettings(BaseSettings):
    """Typed multi-user web platform configuration loaded from environment variables and .env."""

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    # Runtime
    app_env: str = Field(default="development", alias="APP_ENV")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    timezone: str = Field(default="UTC", alias="TIMEZONE")

    # Database
    database_url: str = Field(default="sqlite:///./data/aicm.db", alias="DATABASE_URL")

    # Auth & Encryption
    jwt_secret_key: str = Field(default="", alias="JWT_SECRET_KEY")
    jwt_algorithm: str = Field(default="HS256", alias="JWT_ALGORITHM")
    jwt_expire_minutes: int = Field(default=1440, alias="JWT_EXPIRE_MINUTES")
    encryption_key: str = Field(default="", alias="ENCRYPTION_KEY")

    # CORS & Proxy
    cors_origins: str = Field(
        default="http://localhost:3000,http://127.0.0.1:3000",
        alias="CORS_ORIGINS",
    )
    trust_proxy_headers: bool = Field(default=False, alias="TRUST_PROXY_HEADERS")

    # Rate Limiting
    rate_limit_enabled: bool = Field(default=True, alias="RATE_LIMIT_ENABLED")
    rate_limit_auth_per_min: int = Field(default=20, alias="RATE_LIMIT_AUTH_PER_MIN")
    rate_limit_api_per_min: int = Field(default=120, alias="RATE_LIMIT_API_PER_MIN")

    # Optional OAuth2
    google_oauth_client_id: str = Field(default="", alias="GOOGLE_OAUTH_CLIENT_ID")
    google_oauth_client_secret: str = Field(default="", alias="GOOGLE_OAUTH_CLIENT_SECRET")
    github_oauth_client_id: str = Field(default="", alias="GITHUB_OAUTH_CLIENT_ID")
    github_oauth_client_secret: str = Field(default="", alias="GITHUB_OAUTH_CLIENT_SECRET")
    oauth_redirect_base_url: str = Field(
        default="http://localhost:8000", alias="OAUTH_REDIRECT_BASE_URL"
    )
    frontend_base_url: str = Field(
        default="http://localhost:3000", alias="FRONTEND_BASE_URL"
    )

    # Uploads & Artifact Paths
    max_upload_bytes: int = Field(default=5 * 1024 * 1024, alias="MAX_UPLOAD_BYTES")
    max_docx_uncompressed_bytes: int = Field(
        default=25 * 1024 * 1024, alias="MAX_DOCX_UNCOMPRESSED_BYTES"
    )
    upload_dir: str = Field(default="data/uploads", alias="UPLOAD_DIR")
    tailored_dir: str = Field(default="data/tailored", alias="TAILORED_DIR")

    # Discovery & Verification Bounds
    max_jobs_per_connector: int = Field(default=25, alias="MAX_JOBS_PER_CONNECTOR")
    max_verify_urls_per_run: int = Field(default=50, alias="MAX_VERIFY_URLS_PER_RUN")
    connector_timeout_seconds: float = Field(default=10.0, alias="CONNECTOR_TIMEOUT_SECONDS")
    connector_rate_limit_seconds: float = Field(
        default=0.5, alias="CONNECTOR_RATE_LIMIT_SECONDS"
    )
    stale_listing_hours: int = Field(default=24, alias="STALE_LISTING_HOURS")

    # Optional Key-Gated Aggregators
    adzuna_app_id: str = Field(default="", alias="ADZUNA_APP_ID")
    adzuna_app_key: str = Field(default="", alias="ADZUNA_APP_KEY")
    jsearch_api_key: str = Field(default="", alias="JSEARCH_API_KEY")
    usajobs_api_key: str = Field(default="", alias="USAJOBS_API_KEY")
    usajobs_user_agent: str = Field(default="", alias="USAJOBS_USER_AGENT")

    # Caching & Scheduler
    redis_url: str = Field(default="", alias="REDIS_URL")
    scheduler_enabled: bool = Field(default=False, alias="SCHEDULER_ENABLED")

    # AI / Hugging Face Local Embeddings & RAG
    embedding_backend: str = Field(default="auto", alias="EMBEDDING_BACKEND")
    hf_embedding_model: str = Field(
        default="sentence-transformers/all-MiniLM-L6-v2", alias="HF_EMBEDDING_MODEL"
    )
    hf_tailor_model: str = Field(default="", alias="HF_TAILOR_MODEL")
    hf_local_files_only: bool = Field(default=True, alias="HF_LOCAL_FILES_ONLY")

    # Optional SMTP Email Notifications
    smtp_host: str = Field(default="", alias="SMTP_HOST")
    smtp_port: int = Field(default=587, alias="SMTP_PORT")
    smtp_user: str = Field(default="", alias="SMTP_USER")
    smtp_password: str = Field(default="", alias="SMTP_PASSWORD")
    smtp_from_email: str = Field(default="", alias="SMTP_FROM_EMAIL")
    smtp_use_tls: bool = Field(default=True, alias="SMTP_USE_TLS")

    @field_validator("app_env")
    @classmethod
    def _normalize_app_env(cls, value: str) -> str:
        normalized = (value or "development").strip().lower()
        if normalized not in {"development", "test", "production"}:
            raise ValueError("APP_ENV must be one of: development, test, production")
        return normalized

    @field_validator("embedding_backend")
    @classmethod
    def _normalize_embedding_backend(cls, value: str) -> str:
        normalized = (value or "auto").strip().lower()
        if normalized not in {"auto", "hf", "tfidf"}:
            raise ValueError("EMBEDDING_BACKEND must be one of: auto, hf, tfidf")
        return normalized

    @staticmethod
    def _is_placeholder(value: str) -> bool:
        low = value.strip().lower()
        if not low:
            return True
        return any(marker in low for marker in _PLACEHOLDER_MARKERS)

    @model_validator(mode="after")
    def _validate_secrets(self) -> "WebSettings":
        if self.app_env == "production":
            if self._is_placeholder(self.jwt_secret_key) or len(self.jwt_secret_key.strip()) < 32:
                raise ValueError(
                    "JWT_SECRET_KEY must be set to a strong non-placeholder secret (>=32 chars) in production."
                )
            if self._is_placeholder(self.encryption_key):
                raise ValueError(
                    "ENCRYPTION_KEY must be set to a valid non-placeholder Fernet key in production."
                )
            try:
                Fernet(self.encryption_key.strip().encode("ascii"))
            except Exception as exc:
                raise ValueError(f"ENCRYPTION_KEY is not a valid Fernet key: {exc}") from exc
        else:
            if not self.jwt_secret_key.strip():
                self.jwt_secret_key = _DEV_JWT_DEFAULT
            if not self.encryption_key.strip():
                self.encryption_key = _DEV_ENCRYPTION_DEFAULT
            else:
                try:
                    Fernet(self.encryption_key.strip().encode("ascii"))
                except Exception:
                    # Normalize non-Fernet dev keys deterministically into valid 32-byte Fernet key
                    digest = hashlib.sha256(self.encryption_key.strip().encode("utf-8")).digest()
                    self.encryption_key = base64.urlsafe_b64encode(digest).decode("ascii")
        return self

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def upload_dir_path(self) -> Path:
        p = Path(self.upload_dir)
        return p if p.is_absolute() else PROJECT_ROOT / p

    @property
    def tailored_dir_path(self) -> Path:
        p = Path(self.tailored_dir)
        return p if p.is_absolute() else PROJECT_ROOT / p

    @property
    def logs_dir_path(self) -> Path:
        return PROJECT_ROOT / "logs"

    def oauth_provider_credentials(self, provider: str) -> tuple[str, str] | None:
        p = provider.strip().lower()
        if p == "google" and self.google_oauth_client_id and self.google_oauth_client_secret:
            return self.google_oauth_client_id, self.google_oauth_client_secret
        if p == "github" and self.github_oauth_client_id and self.github_oauth_client_secret:
            return self.github_oauth_client_id, self.github_oauth_client_secret
        return None


@lru_cache(maxsize=1)
def get_web_settings() -> WebSettings:
    """Return cached WebSettings instance."""
    return WebSettings()


def clear_settings_cache() -> None:
    """Reset cached WebSettings (useful in tests when env vars change)."""
    get_web_settings.cache_clear()
