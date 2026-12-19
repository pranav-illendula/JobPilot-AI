"""Base modular job discovery connector with SSRF protection, robots.txt, rate limiting, and retries."""

from __future__ import annotations

import re
import time
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx
from bs4 import BeautifulSoup
from tenacity import Retrying, retry_if_exception_type, stop_after_attempt, wait_fixed

from app.core.config import get_web_settings
from app.core.logging import get_logger
from app.core.security import is_safe_http_url

logger = get_logger("connectors.base")

USER_AGENT = "AICareerMatch/1.0 (+https://github.com/ai-career-match)"

DEFAULT_HEADERS: dict[str, str] = {
    "User-Agent": USER_AGENT,
    "Accept": "application/json, application/xml, text/xml, application/rss+xml, text/html;q=0.9, */*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}


class ConnectorError(RuntimeError):
    """Raised when an upstream connector encounters a persistent failure or timeout."""


class _TransientHTTPFailure(RuntimeError):
    """Internal retryable exception for 5xx and timeout failures."""


@dataclass
class ConnectorListing:
    """Raw job/internship listing returned by a discovery connector before normalization."""

    source_key: str
    source_platform: str
    title: str
    company_name: str
    original_application_url: str
    company_website: str = ""
    source_url: str = ""
    description: str = ""
    location: str = ""
    work_mode_hint: str = ""
    compensation_text: str = ""
    opportunity_type_hint: str = ""
    employment_arrangement_hint: str = ""
    experience_hint: str = ""
    education_hint: str = ""
    duration_hint: str = ""
    posting_date_text: str = ""
    deadline_text: str = ""
    organization_type_hint: str = ""
    skills_hint: list[str] = field(default_factory=list)
    raw_metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ConnectorSearchContext:
    """Candidate-specific discovery search parameters derived from search_configuration_json."""

    queries: list[str] = field(default_factory=list)
    opportunity_types: list[str] = field(default_factory=list)
    primary_domains: list[str] = field(default_factory=list)
    secondary_domains: list[str] = field(default_factory=list)
    custom_domains: list[str] = field(default_factory=list)
    work_modes: list[str] = field(default_factory=list)
    preferred_countries: list[str] = field(default_factory=list)
    max_jobs: int | None = None
    board_slugs: dict[str, list[str]] = field(default_factory=dict)
    rss_urls: list[str] = field(default_factory=list)


def strip_html(html_text: str) -> str:
    """Extract clean readable text from HTML fragments."""
    if not html_text:
        return ""
    return BeautifulSoup(html_text, "html.parser").get_text(" ", strip=True)


def _expand_query_tokens(context: ConnectorSearchContext) -> list[str]:
    raw_phrases = (
        list(context.queries)
        + list(context.primary_domains)
        + list(context.secondary_domains)
        + list(context.custom_domains)
    )
    tokens: list[str] = []
    alias_expansions = {
        "sde": ["software", "engineer", "developer", "backend", "full stack"],
        "ml": ["machine learning", "ai", "pytorch", "tensorflow"],
        "ai": ["artificial intelligence", "machine learning", "llm", "genai"],
        "genai": ["generative ai", "llm", "rag", "ai"],
        "llm": ["large language model", "genai", "nlp"],
        "sre": ["devops", "cloud", "kubernetes", "infrastructure"],
        "qa": ["quality assurance", "testing", "automation", "selenium", "playwright"],
        "r&d": ["research", "scientist"],
    }
    for phrase in raw_phrases:
        cleaned = (phrase or "").strip()
        if not cleaned or cleaned.lower() == "other":
            continue
        low = cleaned.lower()
        if low not in tokens:
            tokens.append(low)
        for part in re.split(r"[/,\s]+", low):
            part = part.strip()
            if not part or part in {"and", "or", "for", "the", "in", "of", "with"}:
                continue
            if part not in tokens:
                tokens.append(part)
            for exp in alias_expansions.get(part, []):
                if exp not in tokens:
                    tokens.append(exp)
    return tokens


class RobotsCache:
    """In-memory per-host robots.txt cache with SSRF guard."""

    def __init__(self) -> None:
        self._cache: dict[str, RobotFileParser | None] = {}

    def is_allowed(
        self,
        url: str,
        client: httpx.Client | None = None,
        user_agent: str = "AICareerMatch",
        timeout: float = 5.0,
    ) -> bool:
        if not is_safe_http_url(url):
            return False
        parsed = urlparse(url)
        base = f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"
        if base not in self._cache:
            robots_url = f"{base}/robots.txt"
            if not is_safe_http_url(robots_url):
                self._cache[base] = None
                return False
            rp = RobotFileParser()
            try:
                if client is not None:
                    resp = client.get(robots_url, headers=DEFAULT_HEADERS)
                else:
                    with httpx.Client(
                        timeout=timeout, headers=DEFAULT_HEADERS, follow_redirects=True
                    ) as tmp_client:
                        resp = tmp_client.get(robots_url)
                if resp.status_code == 200:
                    rp.parse(resp.text.splitlines())
                    self._cache[base] = rp
                else:
                    self._cache[base] = None
            except Exception:
                self._cache[base] = None

        cached = self._cache[base]
        if cached is None:
            return True
        return cached.can_fetch(user_agent, url)


class BaseConnector(ABC):
    """Abstract base class for modular, failure-isolated job discovery connectors."""

    source_key: str = "base"
    display_name: str = "Base Connector"
    source_type: str = "public_api"
    requires_api_key: bool = False

    def __init__(
        self,
        timeout_seconds: float | None = None,
        rate_limit_seconds: float | None = None,
        max_jobs: int | None = None,
        respect_robots: bool = True,
        transport: httpx.BaseTransport | None = None,
        client_factory: Callable[[], httpx.Client] | None = None,
        retry_attempts: int = 2,
        retry_backoff_seconds: float | None = None,
    ) -> None:
        settings = get_web_settings()
        self.timeout_seconds = (
            float(timeout_seconds)
            if timeout_seconds is not None
            else float(settings.connector_timeout_seconds)
        )
        self.rate_limit_seconds = (
            float(rate_limit_seconds)
            if rate_limit_seconds is not None
            else float(settings.connector_rate_limit_seconds)
        )
        self.max_jobs = int(max_jobs) if max_jobs is not None else int(settings.max_jobs_per_connector)
        self.respect_robots = respect_robots
        self.transport = transport
        self.client_factory = client_factory
        self.retry_attempts = max(1, int(retry_attempts))
        if retry_backoff_seconds is not None:
            self.retry_backoff_seconds = max(0.0, float(retry_backoff_seconds))
        else:
            self.retry_backoff_seconds = 0.0 if self.rate_limit_seconds <= 0.0 else 0.25
        self.robots = RobotsCache()
        self._last_request_ts: float | None = None

    def is_enabled(self) -> bool:
        """Return whether this connector is enabled and properly configured."""
        return True

    def _build_client(self) -> httpx.Client:
        if self.client_factory is not None:
            return self.client_factory()
        kwargs: dict[str, Any] = {
            "timeout": self.timeout_seconds,
            "headers": DEFAULT_HEADERS,
            "follow_redirects": True,
        }
        if self.transport is not None:
            kwargs["transport"] = self.transport
        return httpx.Client(**kwargs)

    def _throttle(self) -> None:
        if self.rate_limit_seconds <= 0:
            return
        if self._last_request_ts is not None:
            elapsed = time.monotonic() - self._last_request_ts
            remaining = self.rate_limit_seconds - elapsed
            if remaining > 0:
                time.sleep(remaining)
        self._last_request_ts = time.monotonic()

    def _safe_get(
        self,
        client: httpx.Client,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
    ) -> httpx.Response | None:
        """Perform an SSRF-checked, robots-checked, rate-limited, retried HTTP GET."""
        if not is_safe_http_url(url):
            logger.warning("[%s] Blocked unsafe URL before HTTP request: %s", self.source_key, url)
            return None

        if self.respect_robots and not self.robots.is_allowed(
            url, client=client, user_agent="AICareerMatch", timeout=self.timeout_seconds
        ):
            logger.info("[%s] Skipped URL disallowed by robots.txt: %s", self.source_key, url)
            return None

        merged_headers = dict(DEFAULT_HEADERS)
        if headers:
            merged_headers.update(headers)

        def _attempt() -> httpx.Response | None:
            self._throttle()
            try:
                resp = client.get(url, headers=merged_headers, params=params)
            except (httpx.TimeoutException, TimeoutError) as exc:
                raise _TransientHTTPFailure(f"Request timed out for {url}: {exc}") from exc
            except httpx.TransportError as exc:
                raise _TransientHTTPFailure(f"Transport error for {url}: {exc}") from exc

            if resp.status_code >= 500:
                raise _TransientHTTPFailure(
                    f"Upstream HTTP {resp.status_code} from {url}"
                )
            if resp.status_code in {401, 403, 429, 999}:
                logger.warning(
                    "[%s] Access restricted (HTTP %d) at %s; respecting platform limits.",
                    self.source_key,
                    resp.status_code,
                    url,
                )
                return None
            if resp.status_code == 404:
                logger.info("[%s] Endpoint returned 404 at %s", self.source_key, url)
                return None
            resp.raise_for_status()
            return resp

        try:
            retrying = Retrying(
                stop=stop_after_attempt(self.retry_attempts),
                wait=wait_fixed(self.retry_backoff_seconds),
                retry=retry_if_exception_type(_TransientHTTPFailure),
                reraise=True,
            )
            return retrying(_attempt)
        except _TransientHTTPFailure as exc:
            raise ConnectorError(f"[{self.source_key}] {exc}") from exc
        except httpx.HTTPError as exc:
            raise ConnectorError(f"[{self.source_key}] HTTP failure for {url}: {exc}") from exc

    @staticmethod
    def matches_context(
        title: str,
        description: str,
        context: ConnectorSearchContext | None,
        tags: list[str] | None = None,
    ) -> bool:
        """Check whether a discovered job aligns with candidate search queries/domains."""
        if context is None:
            return True
        tokens = _expand_query_tokens(context)
        if not tokens:
            return True

        tag_text = " ".join(str(t) for t in (tags or []))
        haystack = f"{title} {tag_text} {description[:2500]}".lower()
        for tok in tokens:
            if len(tok) <= 3:
                if re.search(rf"(?<![a-z0-9]){re.escape(tok)}(?![a-z0-9])", haystack):
                    return True
            else:
                if tok in haystack:
                    return True
        return False

    @abstractmethod
    def discover(self, context: ConnectorSearchContext | None = None) -> list[ConnectorListing]:
        """Discover raw job listings for the given candidate search context."""
