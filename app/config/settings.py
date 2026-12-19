"""Application settings, YAML profile/preferences loader, and runtime paths."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PROFILE_PATH = Path(__file__).resolve().parent / "profile.yaml"
DEFAULT_PREFERENCES_PATH = Path(__file__).resolve().parent / "preferences.yaml"


class Settings(BaseSettings):
    """Typed runtime settings loaded from environment variables and .env."""

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    jobagent_env: str = Field(default="development", alias="JOBAGENT_ENV")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    timezone: str = Field(default="Asia/Kolkata", alias="TIMEZONE")
    dry_run: bool = Field(default=False, alias="DRY_RUN")

    # LLM settings
    gemini_api_key: str = Field(default="", alias="GEMINI_API_KEY")
    gemini_model: str = Field(default="gemini-2.5-flash", alias="GEMINI_MODEL")
    llm_provider: str = Field(default="gemini", alias="LLM_PROVIDER")
    antigravity_api_endpoint: str = Field(default="", alias="ANTIGRAVITY_API_ENDPOINT")
    antigravity_api_key: str = Field(default="", alias="ANTIGRAVITY_API_KEY")

    # Google Workspace settings
    google_client_secrets_file: str = Field(
        default="credentials.json", alias="GOOGLE_CLIENT_SECRETS_FILE"
    )
    google_token_file: str = Field(default="token.json", alias="GOOGLE_TOKEN_FILE")
    google_token_json: str = Field(default="", alias="GOOGLE_TOKEN_JSON")
    report_recipient_email: str = Field(
        default="pranav.illendula@gmail.com", alias="REPORT_RECIPIENT_EMAIL"
    )
    google_drive_root_folder_id: str = Field(
        default="", alias="GOOGLE_DRIVE_ROOT_FOLDER_ID"
    )
    google_sheets_spreadsheet_id: str = Field(
        default="", alias="GOOGLE_SHEETS_SPREADSHEET_ID"
    )

    # Storage & Paths
    database_path: str = Field(default="data/jobagent.db", alias="DATABASE_PATH")
    backup_db_to_drive: bool = Field(default=True, alias="BACKUP_DB_TO_DRIVE")

    # LaTeX
    pdflatex_binary: str = Field(default="pdflatex", alias="PDFLATEX_BINARY")
    latex_timeout_seconds: int = Field(default=45, alias="LATEX_TIMEOUT_SECONDS")

    @property
    def project_root(self) -> Path:
        return PROJECT_ROOT

    @property
    def db_path(self) -> Path:
        p = Path(self.database_path)
        return p if p.is_absolute() else PROJECT_ROOT / p

    @property
    def master_tex_path(self) -> Path:
        return PROJECT_ROOT / "templates" / "Original_Resume.tex"

    @property
    def master_pdf_path(self) -> Path:
        return PROJECT_ROOT / "templates" / "Original_Resume.pdf"

    @property
    def generated_resumes_dir(self) -> Path:
        return PROJECT_ROOT / "data" / "generated_resumes"

    @property
    def logs_dir(self) -> Path:
        return PROJECT_ROOT / "logs"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()


def load_profile(path: Path | None = None) -> dict[str, Any]:
    """Load the authoritative candidate profile YAML."""
    target = path or DEFAULT_PROFILE_PATH
    with target.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def load_preferences(path: Path | None = None) -> dict[str, Any]:
    """Load configurable matching, discovery, and notification preferences YAML."""
    target = path or DEFAULT_PREFERENCES_PATH
    with target.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}
