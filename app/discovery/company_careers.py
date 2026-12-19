"""Public company career boards and remote tech job JSON feeds."""

from __future__ import annotations

from typing import Any

import httpx
from bs4 import BeautifulSoup

from app.discovery.base import DiscoveryAdapter, is_relevant_ai_internship_title
from app.storage.models import RawJobListing
from app.utils.logging import get_logger

logger = get_logger("discovery.company_careers")


def _strip_html(html_text: str) -> str:
    if not html_text:
        return ""
    return BeautifulSoup(html_text, "html.parser").get_text(" ", strip=True)


class CompanyCareersAdapter(DiscoveryAdapter):
    """Queries public unauthenticated Greenhouse, Lever, Ashby, Remotive, and Himalayas endpoints."""

    source_name = "company_careers"

    def __init__(
        self,
        greenhouse_boards: list[str] | None = None,
        lever_boards: list[str] | None = None,
        ashby_boards: list[str] | None = None,
        remote_feeds: list[str] | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self.greenhouse_boards = greenhouse_boards or []
        self.lever_boards = lever_boards or []
        self.ashby_boards = ashby_boards or []
        self.remote_feeds = remote_feeds or []

    def discover(self, queries: list[str]) -> list[RawJobListing]:
        results: list[RawJobListing] = []
        with httpx.Client(timeout=self.timeout_seconds) as client:
            for slug in self.greenhouse_boards:
                results.extend(self._fetch_greenhouse(client, slug))
            for slug in self.lever_boards:
                results.extend(self._fetch_lever(client, slug))
            for slug in self.ashby_boards:
                results.extend(self._fetch_ashby(client, slug))
            for feed_url in self.remote_feeds:
                if "remotive.com" in feed_url:
                    results.extend(self._fetch_remotive(client, feed_url))
                elif "himalayas.app" in feed_url:
                    results.extend(self._fetch_himalayas(client, feed_url))
        logger.info("[company_careers] Discovered %d candidate listings", len(results))
        return results[: self.max_results * 2]

    def _fetch_greenhouse(self, client: httpx.Client, slug: str) -> list[RawJobListing]:
        url = f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true"
        resp = self._safe_get(client, url)
        if not resp:
            return []
        listings: list[RawJobListing] = []
        try:
            jobs = resp.json().get("jobs", [])
        except Exception:
            return []
        for item in jobs:
            title = item.get("title", "")
            desc = _strip_html(item.get("content", ""))
            if not is_relevant_ai_internship_title(title, desc):
                continue
            loc = (item.get("location") or {}).get("name", "")
            job_url = item.get("absolute_url", "")
            listings.append(
                RawJobListing(
                    source_name=f"greenhouse:{slug}",
                    organization=slug.replace("-", " ").title(),
                    title=title,
                    url=job_url,
                    apply_url=job_url,
                    location_text=loc,
                    work_mode_text="Remote" if "remote" in loc.lower() else loc,
                    date_posted=str(item.get("updated_at", ""))[:10],
                    description=desc,
                    organization_category="Private",
                    opportunity_type="Research Internship" if "research" in title.lower() else "Internship",
                )
            )
        return listings

    def _fetch_lever(self, client: httpx.Client, slug: str) -> list[RawJobListing]:
        url = f"https://api.lever.co/v0/postings/{slug}?mode=json"
        resp = self._safe_get(client, url)
        if not resp:
            return []
        listings: list[RawJobListing] = []
        try:
            jobs = resp.json()
        except Exception:
            return []
        if not isinstance(jobs, list):
            return []
        for item in jobs:
            title = item.get("text", "")
            desc = _strip_html(item.get("description", "")) + " " + _strip_html(item.get("additional", ""))
            if not is_relevant_ai_internship_title(title, desc):
                continue
            cats = item.get("categories") or {}
            loc = cats.get("location", "")
            workplace = item.get("workplaceType", "")
            job_url = item.get("hostedUrl", "")
            apply_url = item.get("applyUrl", job_url)
            listings.append(
                RawJobListing(
                    source_name=f"lever:{slug}",
                    organization=slug.replace("-", " ").title(),
                    title=title,
                    url=job_url,
                    apply_url=apply_url,
                    location_text=loc,
                    work_mode_text=workplace or ("Remote" if "remote" in loc.lower() else loc),
                    schedule_text=cats.get("commitment", ""),
                    description=desc,
                    organization_category="Private",
                    opportunity_type="Research Internship" if "research" in title.lower() else "Internship",
                )
            )
        return listings

    def _fetch_ashby(self, client: httpx.Client, slug: str) -> list[RawJobListing]:
        url = f"https://api.ashbyhq.com/posting-api/job-board/{slug}"
        resp = self._safe_get(client, url)
        if not resp:
            return []
        listings: list[RawJobListing] = []
        try:
            jobs = resp.json().get("jobs", [])
        except Exception:
            return []
        for item in jobs:
            title = item.get("title", "")
            desc = _strip_html(item.get("descriptionHtml", "")) or item.get("descriptionPlain", "")
            if not is_relevant_ai_internship_title(title, desc):
                continue
            loc = item.get("location", "")
            is_remote = bool(item.get("isRemote"))
            job_url = item.get("jobUrl", "")
            apply_url = item.get("applyUrl", job_url)
            listings.append(
                RawJobListing(
                    source_name=f"ashby:{slug}",
                    organization=slug.replace("-", " ").title(),
                    title=title,
                    url=job_url,
                    apply_url=apply_url,
                    location_text=loc,
                    work_mode_text="Remote" if is_remote else loc,
                    date_posted=str(item.get("publishedAt", ""))[:10],
                    description=desc,
                    organization_category="Private",
                    opportunity_type="Research Internship" if "research" in title.lower() else "Internship",
                )
            )
        return listings

    def _fetch_remotive(self, client: httpx.Client, feed_url: str) -> list[RawJobListing]:
        resp = self._safe_get(client, feed_url)
        if not resp:
            return []
        listings: list[RawJobListing] = []
        try:
            jobs = resp.json().get("jobs", [])
        except Exception:
            return []
        for item in jobs:
            title = item.get("title", "")
            desc = _strip_html(item.get("description", ""))
            if not is_relevant_ai_internship_title(title, desc):
                continue
            loc = item.get("candidate_required_location", "")
            listings.append(
                RawJobListing(
                    source_name="remotive",
                    organization=item.get("company_name", ""),
                    title=title,
                    url=item.get("url", ""),
                    apply_url=item.get("url", ""),
                    location_text=loc,
                    work_mode_text="Remote",
                    stipend_text=item.get("salary", ""),
                    schedule_text=item.get("job_type", ""),
                    date_posted=str(item.get("publication_date", ""))[:10],
                    description=desc,
                    organization_category="Private",
                )
            )
        return listings

    def _fetch_himalayas(self, client: httpx.Client, feed_url: str) -> list[RawJobListing]:
        resp = self._safe_get(client, feed_url)
        if not resp:
            return []
        listings: list[RawJobListing] = []
        try:
            jobs = resp.json().get("jobs", [])
        except Exception:
            return []
        for item in jobs:
            title = item.get("title", "")
            desc = _strip_html(item.get("description", ""))
            if not is_relevant_ai_internship_title(title, desc):
                continue
            locs = item.get("locationRestrictions") or []
            loc_str = ", ".join(locs) if isinstance(locs, list) and locs else "Worldwide"
            listings.append(
                RawJobListing(
                    source_name="himalayas",
                    organization=item.get("companyName", ""),
                    title=title,
                    url=item.get("applicationLink", ""),
                    apply_url=item.get("applicationLink", ""),
                    location_text=loc_str,
                    work_mode_text="Remote",
                    description=desc,
                    organization_category="Private",
                )
            )
        return listings
