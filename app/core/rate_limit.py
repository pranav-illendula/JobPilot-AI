"""Thread-safe sliding-window rate limiter with non-spoofable client IP extraction."""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request, status

from app.core.config import get_web_settings


class SlidingWindowRateLimiter:
    """In-memory thread-safe sliding-window rate limiter."""

    def __init__(self, window_seconds: int = 60) -> None:
        self.window_seconds = window_seconds
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, limit: int) -> tuple[bool, int]:
        """Record a request for `key` if under `limit`; returns `(allowed, retry_after_seconds)`."""
        if limit <= 0:
            return True, 0
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            bucket = self._buckets[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                retry_after = max(1, int(self.window_seconds - (now - bucket[0])) + 1)
                return False, retry_after
            bucket.append(now)
            return True, 0

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


_rate_limiter = SlidingWindowRateLimiter(window_seconds=60)


def reset_rate_limiter() -> None:
    """Clear all rate-limiter buckets (used in automated tests)."""
    _rate_limiter.reset()


def get_client_ip(request: Request) -> str:
    """Extract client IP safely, ignoring X-Forwarded-For unless TRUST_PROXY_HEADERS=true."""
    settings = get_web_settings()
    if settings.trust_proxy_headers:
        forwarded = request.headers.get("x-forwarded-for", "").strip()
        if forwarded:
            first_ip = forwarded.split(",")[0].strip()
            if first_ip:
                return first_ip
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def _enforce_rate_limit(request: Request, bucket_prefix: str, limit_per_min: int) -> None:
    settings = get_web_settings()
    if not settings.rate_limit_enabled:
        return
    client_ip = get_client_ip(request)
    key = f"{bucket_prefix}:{client_ip}"
    allowed, retry_after = _rate_limiter.check(key, limit_per_min)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={
                "code": "RATE_LIMIT_EXCEEDED",
                "message": "Too many requests. Please retry later.",
                "retry_after_seconds": retry_after,
            },
            headers={"Retry-After": str(retry_after)},
        )


def rate_limit_auth(request: Request) -> None:
    """FastAPI dependency enforcing auth rate limit."""
    settings = get_web_settings()
    _enforce_rate_limit(request, "auth", settings.rate_limit_auth_per_min)


def rate_limit_api(request: Request) -> None:
    """FastAPI dependency enforcing general API rate limit."""
    settings = get_web_settings()
    _enforce_rate_limit(request, "api", settings.rate_limit_api_per_min)
