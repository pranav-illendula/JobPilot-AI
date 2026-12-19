"""Wellfound public startup internship discovery adapter."""

from __future__ import annotations

from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from app.discovery.base import DiscoveryAdapter, is_relevant_ai_internship_title
from app.storage.models import RawJobListing
from app.utils.logging import get_logger

logger = get_logger("discovery.wellfound")

_WELLFOUND_PAGES = [
    "https://wellfound.com/role/r/machine-learning-engineer/intern",
    "https://wellfound.com/role/r/data-scientist/intern",
    "https://wellfound.com/role/l/artificial-intelligence/remote",
]


class WellfoundAdapter(DiscoveryAdapter):
    """Best-effort public adapter for Wellfound startup roles (respects anti-bot rules)."""

    source_name = "wellfound"

    def discover(self, queries: list[str]) -> list[RawJobListing]:
        listings: list[RawJobListing] = []
        seen_urls: set[str] = set()
        with httpx.Client(timeout=self.timeout_seconds) as client:
            for page_url in _WELLFOUND_PAGES:
                resp = self._safe_get(client, page_url)
                if not resp:
                    continue
                soup = BeautifulSoup(resp.text, "html.parser")
                for a in soup.select("a[href*='/jobs/']"):
                    title = a.get_text(" ", strip=True)
                    href = a.get("href", "")
                    full_url = urljoin("https://wellfound.com", href)
                    if full_url in seen_urls or not is_relevant_ai_internship_title(title):
                        continue
                    seen_urls.add(full_url)
                    parent_text = a.parent.get_text(" ", strip=True) if a.parent else title
                    listings.append(
                        RawJobListing(
                            source_name="wellfound",
                            organization="Startup on Wellfound",
                            title=title,
                            url=full_url,
                            apply_url=full_url,
                            location_text="Remote",
                            work_mode_text="Remote",
                            description=parent_text,
                            organization_category="Startup",
                        )
                    )
                    if len(listings) >= self.max_results:
                        return listings
        logger.info("[wellfound] Discovered %d listings", len(listings))
        return listings
