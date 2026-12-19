"""IIT / IISc / IIIT / NIT academic research internship portal adapter."""

from __future__ import annotations

from typing import Any
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from app.discovery.base import DiscoveryAdapter
from app.storage.models import RawJobListing
from app.utils.logging import get_logger

logger = get_logger("discovery.academic_portals")

_DEFAULT_ACADEMIC_PORTALS = [
    {"name": "IISc", "url": "https://iisc.ac.in/admissions/internship/"},
    {"name": "IIT Madras", "url": "https://ssp.iitm.ac.in/"},
    {"name": "IIT Bombay", "url": "https://www.iitb.ac.in/en/education/internship"},
    {"name": "IIT Delhi", "url": "https://academics.iitd.ac.in/"},
    {"name": "IIIT Hyderabad", "url": "https://www.iiit.ac.in/admissions/internship/"},
]

_ACAD_KEYWORDS = (
    "internship",
    "summer research",
    "research fellowship",
    "student researcher",
    "project intern",
    "visiting student",
    "ai",
    "machine learning",
    "data science",
)


class AcademicPortalsAdapter(DiscoveryAdapter):
    """Monitors IITs, IISc, IIITs, and NITs for undergraduate research internships."""

    source_name = "academic_portals"

    def __init__(self, portal_configs: list[dict[str, str]] | None = None, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.portal_configs = portal_configs or _DEFAULT_ACADEMIC_PORTALS

    def discover(self, queries: list[str]) -> list[RawJobListing]:
        listings: list[RawJobListing] = []
        seen_urls: set[str] = set()
        with httpx.Client(timeout=self.timeout_seconds) as client:
            for portal in self.portal_configs:
                inst = portal.get("name", "Academic Institution")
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
                    if len(text) < 15 or not any(kw in low for kw in _ACAD_KEYWORDS):
                        continue
                    if not ("intern" in low or "fellow" in low or ("research" in low and "student" in low)):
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
                            source_name=f"academic:{inst}",
                            organization=inst,
                            title=text[:140],
                            url=full_url,
                            apply_url=full_url,
                            location_text="India",
                            work_mode_text="Check Official Notice",
                            description=(
                                f"Academic research opportunity at {inst}: {text}. "
                                "Verify whether remote participation is permitted."
                            ),
                            organization_category="Academic",
                            opportunity_type="Academic Research Internship",
                        )
                    )
                    if len(listings) >= self.max_results:
                        return listings
        logger.info("[academic_portals] Discovered %d notices", len(listings))
        return listings
