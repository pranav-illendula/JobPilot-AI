"""Secret loading helpers with environment-variable priority."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any


def get_secret(name: str, default: str = "") -> str:
    """Read a secret from environment variables without logging its value."""
    return os.environ.get(name, default).strip()


def load_json_secret(env_var: str, file_path: Path | None = None) -> dict[str, Any] | None:
    """Load JSON credential payload from an environment variable or fallback file."""
    raw = os.environ.get(env_var, "").strip()
    if raw:
        return json.loads(raw)
    if file_path and file_path.exists():
        with file_path.open("r", encoding="utf-8") as f:
            return json.load(f)
    return None
