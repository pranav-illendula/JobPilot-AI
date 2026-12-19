"""Security utilities: input sanitization, URL validation, and prompt-injection defense."""

from __future__ import annotations

import re
from urllib.parse import urlparse

_PROMPT_INJECTION_PATTERNS = [
    re.compile(r"(?i)ignore\s+(all\s+)?(previous|prior|above)\s+instructions"),
    re.compile(r"(?i)disregard\s+(all\s+)?(previous|system)\s+prompt"),
    re.compile(r"(?i)you\s+are\s+now\s+(a|an|in)\s+"),
    re.compile(r"(?i)system\s*:\s*"),
    re.compile(r"(?i)execute\s+(shell|bash|powershell|cmd|command)"),
]

_SAFE_SCHEMES = {"http", "https"}


def is_safe_http_url(url: str) -> bool:
    """Return True only if url is a valid HTTP/HTTPS URL with a public-looking host."""
    if not url or not isinstance(url, str):
        return False
    try:
        parsed = urlparse(url.strip())
    except ValueError:
        return False
    if parsed.scheme.lower() not in _SAFE_SCHEMES:
        return False
    host = (parsed.hostname or "").lower()
    if not host or host in {"localhost", "127.0.0.1", "0.0.0.0", "::1"}:
        return False
    if host.endswith(".local") or host.startswith("192.168.") or host.startswith("10."):
        return False
    return "." in host


def sanitize_untrusted_text(text: str, max_length: int = 12000) -> str:
    """Sanitize scraped webpage/JD text before passing to parsers or LLMs.

    Removes control characters, neutralizes obvious prompt-injection directives,
    and bounds length so untrusted HTML text cannot hijack prompts or blow up context.
    """
    if not text:
        return ""
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", " ", text)
    for pattern in _PROMPT_INJECTION_PATTERNS:
        cleaned = pattern.sub("[REMOVED_UNTRUSTED_DIRECTIVE]", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if len(cleaned) > max_length:
        cleaned = cleaned[:max_length] + "..."
    return cleaned
