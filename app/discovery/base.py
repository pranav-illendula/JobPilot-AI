"""Base discovery adapter with robots.txt compliance, rate limiting, and error isolation."""

from __future__ import annotations

import re
import time
from abc import ABC, abstractmethod
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx

from app.storage.models import RawJobListing
from app.utils.logging import get_logger

logger = get_logger("discovery.base")

DEFAULT_HEADERS = {
    "User-Agent": "AIJobAgent/1.0 (+https://github.com/pranav-illendula; personal-internship-search)",
    "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

TARGET_ROLE_KEYWORDS = (
    "intern",
    "internship",
    "research",
    "fellow",
    "fellowship",
    "student",
    "trainee",
    "apprentice",
    "assistant",
)

TARGET_TECH_KEYWORDS = (
    "ai",
    "artificial intelligence",
    "machine learning",
    "ml",
    "deep learning",
    "generative ai",
    "genai",
    "llm",
    "large language model",
    "data science",
    "data scientist",
    "computer vision",
    "vision",
    "opencv",
    "nlp",
    "natural language",
    "agent",
    "agentic",
    "pytorch",
    "tensorflow",
    "rag",
    "transformer",
)


_TECH_PATTERNS = [
    re.compile(rf"(?<![a-z0-9]){re.escape(kw)}(?![a-z0-9])", re.IGNORECASE)
    for kw in TARGET_TECH_KEYWORDS
]

_NON_TECH_EXCLUSION_PATTERN = re.compile(
    r"\b(market\s+research|finance\s+research|legal\s+subjects?|judiciary|outreach\s+operations|student\s+affairs\s+council|sales\s+intern|hr\s+intern|campus\s+ambassador)\b",
    re.IGNORECASE,
)


def is_relevant_ai_internship_title(title: str, description: str = "") -> bool:
    """Check whether a title/description relates to AI/ML/DS/CV/NLP/Agents internships or research."""
    t_low = (title or "").lower()
    if _NON_TECH_EXCLUSION_PATTERN.search(t_low):
        return False
    combined = f"{t_low} {(description or '')[:600].lower()}"
    has_opp_type = any(kw in t_low for kw in TARGET_ROLE_KEYWORDS) or (
        "research" in t_low and ("student" in combined or "fellow" in combined)
    )
    has_tech = any(pat.search(combined) for pat in _TECH_PATTERNS)
    return has_opp_type and has_tech


class RobotsCache:
    """In-memory robots.txt cache per host."""

    def __init__(self, timeout: float = 8.0) -> None:
        self._cache: dict[str, RobotFileParser | None] = {}
        self.timeout = timeout

    def is_allowed(self, url: str, user_agent: str = "AIJobAgent") -> bool:
        parsed = urlparse(url)
        base = f"{parsed.scheme}://{parsed.netloc}"
        if base not in self._cache:
            rp = RobotFileParser()
            robots_url = f"{base}/robots.txt"
            try:
                resp = httpx.get(robots_url, timeout=self.timeout, follow_redirects=True)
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


class DiscoveryAdapter(ABC):
    """Base class for all job & internship source adapters."""

    source_name: str = "base"

    def __init__(
        self,
        timeout_seconds: int = 15,
        rate_limit_delay: float = 1.0,
        respect_robots: bool = True,
        max_results: int = 25,
    ) -> None:
        self.timeout_seconds = timeout_seconds
        self.rate_limit_delay = rate_limit_delay
        self.respect_robots = respect_robots
        self.max_results = max_results
        self.robots = RobotsCache()

    def _safe_get(self, client: httpx.Client, url: str) -> httpx.Response | None:
        if self.respect_robots and not self.robots.is_allowed(url):
            logger.info("[%s] Skipped disallowed URL per robots.txt: %s", self.source_name, url)
            return None
        time.sleep(self.rate_limit_delay)
        try:
            resp = client.get(url, headers=DEFAULT_HEADERS, follow_redirects=True)
            if resp.status_code in {403, 429, 999}:
                logger.warning(
                    "[%s] Access restricted (HTTP %d) at %s; respecting platform limits.",
                    self.source_name,
                    resp.status_code,
                    url,
                )
                return None
            resp.raise_for_status()
            return resp
        except Exception as exc:
            logger.warning("[%s] Request failed for %s: %s", self.source_name, url, exc)
            return None

    @abstractmethod
    def discover(self, queries: list[str]) -> list[RawJobListing]:
        """Discover raw internship/research listings for the given queries."""
