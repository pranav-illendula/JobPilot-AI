"""Free public Ashby ATS job board connector."""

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

logger = get_logger("connectors.ashby")

DEFAULT_ASHBY_SLUGS: tuple[str, ...] = (
    "cohere",
    "perplexity",
)


class AshbyConnector(BaseConnector):
    """Connector for official public Ashby job-board posting JSON API."""

    source_key = "ashby"
    display_name = "Ashby ATS"
    source_type = "ats_feed"
    requires_api_key = False

    def __init__(self, board_slugs: list[str] | tuple[str, ...] | None = None, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.board_slugs = list(board_slugs) if board_slugs is not None else list(DEFAULT_ASHBY_SLUGS)

    def discover(self, context: ConnectorSearchContext | None = None) -> list[ConnectorListing]:
        limit = context.max_jobs if (context and context.max_jobs) else self.max_jobs
        slugs = (
            context.board_slugs.get("ashby")
            if (context and context.board_slugs.get("ashby"))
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
                url = f"https://api.ashbyhq.com/posting-api/job-board/{clean_slug}"
                try:
                    resp = self._safe_get(client, url)
                except ConnectorError as exc:
                    last_error = exc
                    logger.warning("[ashby:%s] Fetch failed: %s", clean_slug, exc)
                    continue

                any_succeeded = True
                if resp is None:
                    continue
                try:
                    payload = resp.json()
                except ValueError as exc:
                    logger.warning("[ashby:%s] Invalid JSON: %s", clean_slug, exc)
                    continue

                jobs = payload.get("jobs", []) if isinstance(payload, dict) else []
                company_display = clean_slug.replace("-", " ").title()
                for item in jobs:
                    if not isinstance(item, dict):
                        continue
                    title = str(item.get("title") or "").strip()
                    job_url = str(item.get("jobUrl") or "").strip()
                    apply_url = str(item.get("applyUrl") or job_url).strip()
                    if not title or not apply_url:
                        continue

                    desc = strip_html(str(item.get("descriptionHtml") or "")) or str(
                        item.get("descriptionPlain") or ""
                    ).strip()
                    dept = str(item.get("department") or "").strip()
                    team = str(item.get("team") or "").strip()
                    tags = [t for t in (dept, team) if t]
                    if not self.matches_context(title, desc, context, tags=tags):
                        continue

                    loc = str(item.get("location") or "").strip()
                    is_remote = bool(item.get("isRemote"))
                    workplace = str(item.get("workplaceType") or "").strip()
                    work_mode_hint = workplace or ("Remote" if is_remote else "")
                    emp_type = str(item.get("employmentType") or "").strip()

                    listings.append(
                        ConnectorListing(
                            source_key=self.source_key,
                            source_platform=f"ashby:{clean_slug}",
                            title=title,
                            company_name=company_display,
                            original_application_url=apply_url,
                            source_url=job_url or apply_url,
                            description=desc,
                            location=loc,
                            work_mode_hint=work_mode_hint,
                            opportunity_type_hint=emp_type,
                            employment_arrangement_hint=emp_type,
                            posting_date_text=str(item.get("publishedAt") or "").strip(),
                            skills_hint=tags,
                            raw_metadata={"ashby_id": item.get("id"), "slug": clean_slug},
                        )
                    )
                    if len(listings) >= limit:
                        return listings

        if not any_succeeded and last_error is not None:
            raise last_error

        logger.info("[ashby] Discovered %d listings", len(listings))
        return listings
