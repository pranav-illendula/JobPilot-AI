"""OAuth2 authentication manager for Google Drive, Sheets, and Gmail with least-privilege scopes."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials

from app.utils.logging import get_logger

logger = get_logger("integrations.google_auth")

SCOPES = [
    "https://www.googleapis.com/auth/drive.file",
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/gmail.send",
]


def load_google_credentials(
    token_file: Path,
    token_json_env: str = "",
) -> Credentials | None:
    """Load and refresh Google OAuth2 credentials from env JSON or local token file."""
    creds: Credentials | None = None

    raw_env = (token_json_env or os.environ.get("GOOGLE_TOKEN_JSON", "")).strip()
    if raw_env:
        info = json.loads(raw_env)
        creds = Credentials.from_authorized_user_info(info, SCOPES)
    elif token_file.exists():
        creds = Credentials.from_authorized_user_file(str(token_file), SCOPES)

    if not creds:
        return None

    if creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
            if not raw_env and token_file:
                token_file.write_text(creds.to_json(), encoding="utf-8")
        except Exception as exc:
            logger.error("Failed to refresh Google OAuth token: %s", exc)
            return None

    return creds if creds.valid else None


def run_local_oauth_flow(client_secrets_file: Path, token_file: Path) -> Credentials:
    """Run one-time interactive desktop OAuth consent flow and save token.json."""
    from google_auth_oauthlib.flow import InstalledAppFlow  # type: ignore

    if not client_secrets_file.exists():
        raise FileNotFoundError(
            f"OAuth client secrets file not found: {client_secrets_file}. "
            "Download Desktop App OAuth credentials JSON from Google Cloud Console."
        )
    flow = InstalledAppFlow.from_client_secrets_file(str(client_secrets_file), SCOPES)
    creds = flow.run_local_server(port=0)
    token_file.write_text(creds.to_json(), encoding="utf-8")
    logger.info("Saved Google OAuth token to %s", token_file)
    return creds


def build_google_services(creds: Credentials) -> dict[str, Any]:
    """Construct Drive v3, Sheets v4, and Gmail v1 API clients."""
    from googleapiclient.discovery import build  # type: ignore

    return {
        "drive": build("drive", "v3", credentials=creds, cache_discovery=False),
        "sheets": build("sheets", "v4", credentials=creds, cache_discovery=False),
        "gmail": build("gmail", "v1", credentials=creds, cache_discovery=False),
    }
