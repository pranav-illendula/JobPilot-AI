"""Naukri public internship search adapter (respects robots.txt & platform limits)."""

from __future__ import annotations

import httpx
from bs4 import BeautifulSoup

from app.discovery.base import DiscoveryAdapter, is_relevant_ai_internship_title
from app.storage.models import RawJobListing
from app.utils.logging import get_logger

logger = get_logger("discovery.naukri")

_NAUKRI_PAGES = [
    "https://www.naukri.com/artificial-intelligence-intern-work-from-home-jobs",
    "https://www.naukri.com/machine-learning-intern-work-from-home-jobs",
    "https://www.naukri.com/data-science-intern-work-from-home-jobs",
]


class NaukriAdapter(DiscoveryAdapter):
    """Best-effort public adapter for Naukri WFH internship pages."""

    source_name = "naukri"

    def discover(self, queries: list[str]) -> list[RawJobListing]:
        listings: list[RawJobListing] = []
        seen_urls: set[str] = set()
        with httpx.Client(timeout=self.timeout_seconds) as client:
            for url in _NAUKRI_PAGES:
                resp = self._safe_get(client, url)
                if not resp:
                    continue
                soup = BeautifulSoup(resp.text, "html.parser")
                for card in soup.select(".srp-jobtuple-wrapper, article.jobTuple"):
                    title_el = card.select_one("a.title")
                    org_el = card.select_one("a.comp-name, .subTitle")
                    if not title_el or not org_el:
                        continue
                    title = title_el.get_text(" ", strip=True)
                    org = org_el.get_text(" ", strip=True)
                    job_url = title_el.get("href", "")
                    if not job_url or job_url in seen_urls:
                        continue
                    desc_text = card.get_text(" ", strip=True)
                    if not is_relevant_ai_internship_title(title, desc_text):
                        continue
                    seen_urls.add(job_url)
                    listings.append(
                        RawJobListing(
                            source_name="naukri",
                            organization=org,
                            title=title,
                            url=job_url,
                            apply_url=job_url,
                            location_text="Work From Home, India",
                            work_mode_text="Remote",
                            description=desc_text,
                            organization_category="Private",
                        )
                    )
                    if len(listings) >= self.max_results:
                        return listings
        logger.info("[naukri] Discovered %d listings", len(listings))
        return listings
