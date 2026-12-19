"""LinkedIn public guest search adapter (respects rate limits and robots.txt)."""

from __future__ import annotations

from urllib.parse import quote_plus

import httpx
from bs4 import BeautifulSoup

from app.discovery.base import DiscoveryAdapter, is_relevant_ai_internship_title
from app.storage.models import RawJobListing
from app.utils.logging import get_logger

logger = get_logger("discovery.linkedin")


class LinkedInAdapter(DiscoveryAdapter):
    """Queries LinkedIn's public guest jobs search endpoint with India + Remote filter."""

    source_name = "linkedin"

    def discover(self, queries: list[str]) -> list[RawJobListing]:
        listings: list[RawJobListing] = []
        seen_urls: set[str] = set()
        # f_WT=2 is Remote on LinkedIn public search; geoId=102713980 is India
        search_terms = queries[:4] if queries else [
            "AI ML intern",
            "Generative AI intern",
            "Data Science intern",
            "Computer Vision NLP intern",
        ]
        with httpx.Client(timeout=self.timeout_seconds) as client:
            for q in search_terms:
                url = (
                    "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"
                    f"?keywords={quote_plus(q)}&location=India&f_WT=2&f_E=1&start=0"
                )
                resp = self._safe_get(client, url)
                if not resp:
                    continue
                soup = BeautifulSoup(resp.text, "html.parser")
                for card in soup.select("li"):
                    title_el = card.select_one("h3.base-search-card__title")
                    org_el = card.select_one("h4.base-search-card__subtitle")
                    loc_el = card.select_one("span.job-search-card__location")
                    link_el = card.select_one("a.base-card__full-link")
                    if not title_el or not org_el or not link_el:
                        continue
                    title = title_el.get_text(" ", strip=True)
                    org = org_el.get_text(" ", strip=True)
                    loc = loc_el.get_text(" ", strip=True) if loc_el else "India (Remote)"
                    job_url = (link_el.get("href") or "").split("?")[0]
                    if not job_url or job_url in seen_urls:
                        continue
                    seen_urls.add(job_url)
                    if not is_relevant_ai_internship_title(title):
                        continue
                    date_el = card.select_one("time")
                    posted = date_el.get("datetime", "") if date_el else ""
                    listings.append(
                        RawJobListing(
                            source_name="linkedin",
                            organization=org,
                            title=title,
                            url=job_url,
                            apply_url=job_url,
                            location_text=loc,
                            work_mode_text="Remote",
                            date_posted=posted,
                            description=f"{title} at {org}. Location: {loc}. Remote India search result.",
                            organization_category="Private",
                        )
                    )
                    if len(listings) >= self.max_results:
                        return listings
        logger.info("[linkedin] Discovered %d listings", len(listings))
        return listings
