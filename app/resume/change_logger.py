"""Modification logging and filename sanitization for tailored resumes."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


def build_resume_basename(organization: str, role: str) -> str:
    """Create a clean, meaningful filename like Organization_Role_Pranav_Resume."""
    def _clean(s: str, max_len: int = 30) -> str:
        tokens = re.findall(r"[A-Za-z0-9]+", s or "")
        joined = "_".join(tokens)
        return joined[:max_len].strip("_") or "Opportunity"

    org_part = _clean(organization, 28)
    role_part = _clean(role, 36)
    return f"{org_part}_{role_part}_Pranav_Resume"


def save_change_log(change_log: dict[str, Any], output_dir: Path, basename: str) -> Path:
    """Persist modification log JSON next to the tailored .tex and .pdf files."""
    output_dir.mkdir(parents=True, exist_ok=True)
    log_path = output_dir / f"{basename}_changelog.json"
    log_path.write_text(json.dumps(change_log, indent=2, ensure_ascii=False), encoding="utf-8")
    return log_path
