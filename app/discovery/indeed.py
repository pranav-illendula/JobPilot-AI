"""Indeed India public RSS/search adapter (gracefully handles anti-bot limits)."""

from __future__ import annotations

from urllib.parse import quote_plus

import feedparser
import httpx

from app.discovery.base import DiscoveryAdapter, is_relevant_ai_internship_title
from app.storage.models import RawJobListing
from app.utils.logging import get_logger

logger = get_logger("discovery.indeed")


class IndeedAdapter(DiscoveryAdapter):
    """Queries public Indeed India RSS feeds for remote AI/ML/DS internships."""

    source_name = "indeed"

    def discover(self, queries: list[str]) -> list[RawJobListing]:
        listings: list[RawJobListing] = []
        seen_urls: set[str] = set()
        search_terms = queries[:3] if queries else [
            "AI machine learning intern remote",
            "data science intern remote",
            "NLP computer vision intern remote",
        ]
        with httpx.Client(timeout=self.timeout_seconds) as client:
            for q in search_terms:
                rss_url = f"https://in.indeed.com/rss?q={quote_plus(q)}&l=Remote"
                resp = self._safe_get(client, rss_url)
                if not resp:
                    continue
                feed = feedparser.parse(resp.text)
                for entry in feed.entries:
                    title = getattr(entry, "title", "")
                    link = getattr(entry, "link", "")
                    summary = getattr(entry, "summary", "")
                    org = getattr(entry, "source", "Indeed Listing")
                    if hasattr(org, "title"):
                        org = org.title
                    if not link or link in seen_urls:
                        continue
                    if not is_relevant_ai_internship_title(title, summary):
                        continue
                    seen_urls.add(link)
                    listings.append(
                        RawJobListing(
                            source_name="indeed",
                            organization=str(org),
                            title=title,
                            url=link,
                            apply_url=link,
                            location_text="India (Remote)",
                            work_mode_text="Remote",
                            date_posted=getattr(entry, "published", ""),
                            description=summary,
                            organization_category="Private",
                        )
                    )
                    if len(listings) >= self.max_results:
                        return listings
        logger.info("[indeed] Discovered %d listings", len(listings))
        return listings
