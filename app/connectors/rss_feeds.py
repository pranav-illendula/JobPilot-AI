"""Configurable public RSS/Atom job feed connector."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlparse

import feedparser

from app.connectors.base import (
    BaseConnector,
    ConnectorError,
    ConnectorListing,
    ConnectorSearchContext,
    strip_html,
)
from app.core.logging import get_logger

logger = get_logger("connectors.rss")

DEFAULT_RSS_FEEDS: tuple[str, ...] = (
    "https://weworkremotely.com/remote-jobs.rss",
    "https://www.python.org/jobs/feed/rss/",
)


def _extract_company_and_title(raw_title: str, raw_author: str) -> tuple[str, str]:
    title = (raw_title or "").strip()
    author = (raw_author or "").strip()
    if author:
        return author, title

    # Common RSS patterns: "Company: Role Title" or "Role Title at Company"
    if ": " in title:
        left, right = title.split(": ", 1)
        if 2 <= len(left) <= 60 and len(right) >= 4:
            return left.strip(), right.strip()
    m = re.match(r"^(?P<role>.+?)\s+(?:at|@)\s+(?P<company>[A-Za-z0-9&.,\- ]{2,60})$", title)
    if m:
        return m.group("company").strip(), m.group("role").strip()
    return "Unavailable", title


class RSSFeedConnector(BaseConnector):
    """Connector for configurable public RSS and Atom job feeds using httpx + feedparser."""

    source_key = "rss"
    display_name = "Public RSS/Atom Feeds"
    source_type = "rss"
    requires_api_key = False

    def __init__(self, feed_urls: list[str] | tuple[str, ...] | None = None, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.feed_urls = list(feed_urls) if feed_urls is not None else list(DEFAULT_RSS_FEEDS)

    def discover(self, context: ConnectorSearchContext | None = None) -> list[ConnectorListing]:
        limit = context.max_jobs if (context and context.max_jobs) else self.max_jobs
        urls = context.rss_urls if (context and context.rss_urls) else self.feed_urls
        if not urls:
            return []

        listings: list[ConnectorListing] = []
        seen_links: set[str] = set()
        last_error: ConnectorError | None = None
        any_succeeded = False

        with self._build_client() as client:
            for feed_url in urls:
                clean_feed = feed_url.strip()
                if not clean_feed:
                    continue
                try:
                    resp = self._safe_get(client, clean_feed)
                except ConnectorError as exc:
                    last_error = exc
                    logger.warning("[rss] Feed fetch failed for %s: %s", clean_feed, exc)
                    continue

                any_succeeded = True
                if resp is None:
                    continue

                parsed = feedparser.parse(resp.text)
                feed_host = (urlparse(clean_feed).hostname or "rss").lower().removeprefix("www.")
                for entry in getattr(parsed, "entries", []):
                    raw_title = str(getattr(entry, "title", "") or "").strip()
                    link = str(getattr(entry, "link", "") or "").strip()
                    if not raw_title or not link or link in seen_links:
                        continue

                    summary_html = str(
                        getattr(entry, "summary", "")
                        or getattr(entry, "description", "")
                        or ""
                    )
                    desc = strip_html(summary_html)
                    tags = [
                        str(t.get("term") or "")
                        for t in (getattr(entry, "tags", None) or [])
                        if isinstance(t, dict) and t.get("term")
                    ]

                    if not self.matches_context(raw_title, desc, context, tags=tags):
                        continue

                    source_obj = getattr(entry, "source", None)
                    author = ""
                    if source_obj is not None and hasattr(source_obj, "title"):
                        author = str(getattr(source_obj, "title") or "")
                    elif getattr(entry, "author", None):
                        author = str(getattr(entry, "author") or "")

                    company, clean_title = _extract_company_and_title(raw_title, author)
                    seen_links.add(link)
                    published = str(
                        getattr(entry, "published", "") or getattr(entry, "updated", "") or ""
                    ).strip()
                    work_mode_hint = "Remote" if "remote" in f"{clean_feed} {clean_title} {desc[:400]}".lower() else ""

                    listings.append(
                        ConnectorListing(
                            source_key=self.source_key,
                            source_platform=f"rss:{feed_host}",
                            title=clean_title,
                            company_name=company,
                            original_application_url=link,
                            source_url=link,
                            description=desc,
                            work_mode_hint=work_mode_hint,
                            posting_date_text=published,
                            skills_hint=tags,
                            raw_metadata={"feed_url": clean_feed},
                        )
                    )
                    if len(listings) >= limit:
                        return listings

        if not any_succeeded and last_error is not None:
            raise last_error

        logger.info("[rss] Discovered %d listings", len(listings))
        return listings
