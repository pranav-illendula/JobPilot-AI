"""Free public Greenhouse ATS job board connector."""

from __future__ import annotations

from typing import Any

from app.connectors.base import (
    BaseConnector,
    ConnectorError,
    ConnectorListing,
    ConnectorSearchContext,
    strip_html,
)
from app.core.logging import get_logger

logger = get_logger("connectors.greenhouse")

DEFAULT_GREENHOUSE_SLUGS: tuple[str, ...] = (
    "huggingface",
    "anthropic",
    "databricks",
)


class GreenhouseConnector(BaseConnector):
    """Connector for official public Greenhouse job-board JSON feeds."""

    source_key = "greenhouse"
    display_name = "Greenhouse ATS"
    source_type = "ats_feed"
    requires_api_key = False

    def __init__(self, board_slugs: list[str] | tuple[str, ...] | None = None, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.board_slugs = list(board_slugs) if board_slugs is not None else list(DEFAULT_GREENHOUSE_SLUGS)

    def discover(self, context: ConnectorSearchContext | None = None) -> list[ConnectorListing]:
        limit = context.max_jobs if (context and context.max_jobs) else self.max_jobs
        slugs = (
            context.board_slugs.get("greenhouse")
            if (context and context.board_slugs.get("greenhouse"))
            else self.board_slugs
        )
        if not slugs:
            return []

        listings: list[ConnectorListing] = []
        last_error: ConnectorError | None = None
        any_succeeded = False

        with self._build_client() as client:
            for slug in slugs:
                clean_slug = slug.strip()
                if not clean_slug:
                    continue
                url = f"https://boards-api.greenhouse.io/v1/boards/{clean_slug}/jobs?content=true"
                try:
                    resp = self._safe_get(client, url)
                except ConnectorError as exc:
                    last_error = exc
                    logger.warning("[greenhouse:%s] Fetch failed: %s", clean_slug, exc)
                    continue

                any_succeeded = True
                if resp is None:
                    continue
                try:
                    payload = resp.json()
                except ValueError as exc:
                    logger.warning("[greenhouse:%s] Invalid JSON: %s", clean_slug, exc)
                    continue

                jobs = payload.get("jobs", []) if isinstance(payload, dict) else []
                company_display = clean_slug.replace("-", " ").title()
                for item in jobs:
                    if not isinstance(item, dict):
                        continue
                    title = str(item.get("title") or "").strip()
                    job_url = str(item.get("absolute_url") or "").strip()
                    if not title or not job_url:
                        continue
                    desc = strip_html(str(item.get("content") or ""))
                    depts = [
                        str(d.get("name") or "")
                        for d in (item.get("departments") or [])
                        if isinstance(d, dict) and d.get("name")
                    ]
                    if not self.matches_context(title, desc, context, tags=depts):
                        continue

                    loc = str(((item.get("location") or {}).get("name")) or "").strip()
                    listings.append(
                        ConnectorListing(
                            source_key=self.source_key,
                            source_platform=f"greenhouse:{clean_slug}",
                            title=title,
                            company_name=company_display,
                            original_application_url=job_url,
                            source_url=job_url,
                            description=desc,
                            location=loc,
                            work_mode_hint="Remote" if "remote" in loc.lower() else "",
                            posting_date_text=str(item.get("updated_at") or "").strip(),
                            skills_hint=depts,
                            raw_metadata={"greenhouse_id": item.get("id"), "slug": clean_slug},
                        )
                    )
                    if len(listings) >= limit:
                        return listings

        if not any_succeeded and last_error is not None:
            raise last_error

        logger.info("[greenhouse] Discovered %d listings", len(listings))
        return listings
