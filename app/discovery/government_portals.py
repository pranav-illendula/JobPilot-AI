"""Central government and national research laboratory internship portal adapter."""

from __future__ import annotations

from typing import Any
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from app.discovery.base import DiscoveryAdapter
from app.storage.models import RawJobListing
from app.utils.logging import get_logger

logger = get_logger("discovery.government_portals")

_DEFAULT_GOV_PORTALS = [
    {"name": "DRDO", "url": "https://www.drdo.gov.in/drdo/whats-new"},
    {"name": "NITI Aayog", "url": "https://www.niti.gov.in/internship"},
    {"name": "AICTE Internship", "url": "https://internship.aicte-india.org/"},
    {"name": "IndiaAI", "url": "https://indiaai.gov.in/"},
]

_GOV_KEYWORDS = (
    "intern",
    "internship",
    "fellow",
    "fellowship",
    "research",
    "ai",
    "data",
    "student",
    "apprentice",
)


class GovernmentPortalsAdapter(DiscoveryAdapter):
    """Monitors official Indian government and national lab portals for internship notices."""

    source_name = "government_portals"

    def __init__(self, portal_configs: list[dict[str, str]] | None = None, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.portal_configs = portal_configs or _DEFAULT_GOV_PORTALS

    def discover(self, queries: list[str]) -> list[RawJobListing]:
        listings: list[RawJobListing] = []
        seen_urls: set[str] = set()
        with httpx.Client(timeout=self.timeout_seconds) as client:
            for portal in self.portal_configs:
                org_name = portal.get("name", "Government Portal")
                base_url = portal.get("url", "")
                if not base_url:
                    continue
                resp = self._safe_get(client, base_url)
                if not resp:
                    continue
                soup = BeautifulSoup(resp.text, "html.parser")
                for a in soup.select("a[href]"):
                    text = a.get_text(" ", strip=True)
                    low = text.lower()
                    if len(text) < 12 or not any(kw in low for kw in _GOV_KEYWORDS):
                        continue
                    if not ("intern" in low or "fellow" in low or "research" in low):
                        continue
                    href = a.get("href", "").strip()
                    if href.startswith("#") or href.lower().startswith("javascript:"):
                        continue
                    full_url = urljoin(base_url, href)
                    if full_url in seen_urls:
                        continue
                    seen_urls.add(full_url)
                    listings.append(
                        RawJobListing(
                            source_name=f"gov:{org_name}",
                            organization=org_name,
                            title=text[:140],
                            url=full_url,
                            apply_url=full_url,
                            location_text="India",
                            work_mode_text="Check Official Notice",
                            description=(
                                f"Official announcement from {org_name}: {text}. "
                                "Indian citizenship/student status typically applies. "
                                "Verify remote vs onsite mode on the official portal."
                            ),
                            organization_category="Government",
                            opportunity_type="Government Research / Internship",
                        )
                    )
                    if len(listings) >= self.max_results:
                        return listings
        logger.info("[government_portals] Discovered %d announcements", len(listings))
        return listings
