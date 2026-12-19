"""Structured logging with automatic secret redaction."""

from __future__ import annotations

import logging
import re
from logging.handlers import RotatingFileHandler
from pathlib import Path

from app.config.settings import PROJECT_ROOT

_SENSITIVE_PATTERNS = [
    re.compile(r"(AIza[0-9A-Za-z\-_]{20,})"),
    re.compile(r"(ya29\.[0-9A-Za-z\-_]+)"),
    re.compile(r"(ghp_[0-9A-Za-z]{20,})"),
    re.compile(r"(?i)(api[_-]?key|token|secret|password|authorization)\s*[:=]\s*['\"]?([A-Za-z0-9\-_\.]{8,})['\"]?"),
]


def redact_secrets(text: str) -> str:
    """Mask known API key, token, and credential patterns in log messages."""
    if not text:
        return text
    redacted = text
    for idx, pattern in enumerate(_SENSITIVE_PATTERNS):
        if idx < 3:
            redacted = pattern.sub("[REDACTED_SECRET]", redacted)
        else:
            redacted = pattern.sub(r"\1=[REDACTED]", redacted)
    return redacted


class RedactingFilter(logging.Filter):
    """Logging filter that redacts credentials before emitting records."""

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


def setup_logging(level: str = "INFO", log_dir: Path | None = None) -> logging.Logger:
    """Configure root logger with console + rotating file handlers and redaction."""
    target_dir = log_dir or (PROJECT_ROOT / "logs")
    target_dir.mkdir(parents=True, exist_ok=True)
    log_file = target_dir / "jobagent.log"

    root_logger = logging.getLogger("jobagent")
    root_logger.setLevel(getattr(logging, level.upper(), logging.INFO))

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
    """Return a child logger under the jobagent namespace."""
    if not logging.getLogger("jobagent").handlers:
        setup_logging()
    return logging.getLogger(f"jobagent.{name}")
