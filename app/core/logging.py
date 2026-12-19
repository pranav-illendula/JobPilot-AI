"""Structured logging with automatic secret, API key, JWT, and password redaction."""

from __future__ import annotations

import logging
import re
from logging.handlers import RotatingFileHandler
from pathlib import Path

from app.core.config import get_web_settings

_SECRET_TOKEN_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9\-_]{12,}"),
    re.compile(r"hf_[A-Za-z0-9]{12,}"),
    re.compile(r"gsk_[A-Za-z0-9]{12,}"),
    re.compile(r"AIza[0-9A-Za-z\-_]{16,}"),
    re.compile(r"ya29\.[0-9A-Za-z\-_]+"),
    re.compile(r"ghp_[0-9A-Za-z]{16,}"),
    re.compile(r"(?i)bearer\s+[A-Za-z0-9\-_\.=]{12,}"),
]

_KV_SECRET_PATTERN = re.compile(
    r"(?i)(api[_-]?key|token|secret|password|authorization|fernet|jwt)\s*[:=]\s*['\"]?([A-Za-z0-9\-_\.=+/]{6,})['\"]?"
)


def redact_secrets(text: str) -> str:
    """Mask API keys, JWT/Bearer tokens, and credential patterns in log strings."""
    if not text:
        return text
    redacted = text
    for pattern in _SECRET_TOKEN_PATTERNS:
        redacted = pattern.sub("[REDACTED_SECRET]", redacted)
    redacted = _KV_SECRET_PATTERN.sub(r"\1=[REDACTED]", redacted)
    return redacted


class RedactingFilter(logging.Filter):
    """Logging filter that redacts credentials before emitting log records."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_secrets(record.msg)
        if record.args:
            if isinstance(record.args, tuple):
                record.args = tuple(
                    redact_secrets(a) if isinstance(a, str) else a for a in record.args
                )
            elif isinstance(record.args, dict):
                record.args = {
                    k: redact_secrets(v) if isinstance(v, str) else v
                    for k, v in record.args.items()
                }
        return True


def setup_web_logging(level: str | None = None, log_dir: Path | None = None) -> logging.Logger:
    """Configure web logger with console + rotating file handlers and secret redaction."""
    settings = get_web_settings()
    target_level = (level or settings.log_level or "INFO").upper()
    target_dir = log_dir or settings.logs_dir_path
    target_dir.mkdir(parents=True, exist_ok=True)
    log_file = target_dir / "aicm_web.log"

    root_logger = logging.getLogger("aicm")
    root_logger.setLevel(getattr(logging, target_level, logging.INFO))

    if root_logger.handlers:
        return root_logger

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    redactor = RedactingFilter()

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)
    stream_handler.addFilter(redactor)

    file_handler = RotatingFileHandler(
        log_file, maxBytes=2 * 1024 * 1024, backupCount=5, encoding="utf-8"
    )
    file_handler.setFormatter(formatter)
    file_handler.addFilter(redactor)

    root_logger.addHandler(stream_handler)
    root_logger.addHandler(file_handler)
    return root_logger


def get_logger(name: str) -> logging.Logger:
    """Return a child logger under the aicm namespace."""
    if not logging.getLogger("aicm").handlers:
        setup_web_logging()
    return logging.getLogger(f"aicm.{name}")
