"""Internshala public Work-From-Home AI/ML/DS/CV/NLP internship adapter."""

from __future__ import annotations

import re
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from app.discovery.base import DiscoveryAdapter, is_relevant_ai_internship_title
from app.storage.models import RawJobListing
from app.utils.logging import get_logger

logger = get_logger("discovery.internshala")

_INTERNSHALA_CATEGORY_URLS = [
    "https://internshala.com/internships/work-from-home-artificial-intelligence-internships/",
    "https://internshala.com/internships/work-from-home-machine-learning-internships/",
    "https://internshala.com/internships/work-from-home-data-science-internships/",
    "https://internshala.com/internships/work-from-home-computer-vision-internships/",
    "https://internshala.com/internships/work-from-home-natural-language-processing-internships/",
]


class InternshalaAdapter(DiscoveryAdapter):
    """Fetches public Work-From-Home listings from Internshala."""

    source_name = "internshala"

    def discover(self, queries: list[str]) -> list[RawJobListing]:
        listings: list[RawJobListing] = []
        seen_urls: set[str] = set()
        with httpx.Client(timeout=self.timeout_seconds) as client:
            for page_url in _INTERNSHALA_CATEGORY_URLS:
                resp = self._safe_get(client, page_url)
                if not resp:
                    continue
                soup = BeautifulSoup(resp.text, "html.parser")
                cards = soup.select(".individual_internship")
                for card in cards:
                    title_el = card.select_one(".job-internship-name, .profile h3, h3.heading_4_5")
                    org_el = card.select_one(".company-name, .company_name")
                    link_el = card.select_one("a.view_detail_button, a.job-title-href, h3 a")
                    if not title_el or not org_el:
                        continue
                    title = title_el.get_text(" ", strip=True)
                    org = re.sub(r"\s*Actively\s+hiring.*$", "", org_el.get_text(" ", strip=True), flags=re.IGNORECASE).strip()
                    href = link_el.get("href", "") if link_el else ""
                    full_url = urljoin("https://internshala.com", href) if href else page_url
                    if full_url in seen_urls:
                        continue
                    seen_urls.add(full_url)

                    stipend_el = card.select_one(".stipend")
                    stipend = stipend_el.get_text(" ", strip=True) if stipend_el else ""
                    loc_el = card.select_one(".locations, #location_names")
                    location = loc_el.get_text(" ", strip=True) if loc_el else "Work From Home"
                    meta_text = card.get_text(" ", strip=True)
                    if not is_relevant_ai_internship_title(title, meta_text):
                        continue

                    listings.append(
                        RawJobListing(
                            source_name="internshala",
                            organization=org,
                            title=title,
                            url=full_url,
                            apply_url=full_url,
                            location_text=f"{location}, India",
                            work_mode_text="Work From Home",
                            stipend_text=stipend,
                            description=meta_text,
                            organization_category="Private",
                        )
                    )
                    if len(listings) >= self.max_results:
                        return listings
        logger.info("[internshala] Discovered %d listings", len(listings))
        return listings
