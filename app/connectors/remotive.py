"""Free public Remotive remote jobs API connector."""

from __future__ import annotations

from typing import Any

from app.connectors.base import (
    BaseConnector,
    ConnectorListing,
    ConnectorSearchContext,
    strip_html,
)
from app.core.logging import get_logger

logger = get_logger("connectors.remotive")


class RemotiveConnector(BaseConnector):
    """Connector for the public unauthenticated Remotive remote jobs JSON feed."""

    source_key = "remotive"
    display_name = "Remotive"
    source_type = "public_api"
    requires_api_key = False
    BASE_URL = "https://remotive.com/api/remote-jobs"

    def __init__(self, base_url: str | None = None, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.base_url = base_url or self.BASE_URL

    def discover(self, context: ConnectorSearchContext | None = None) -> list[ConnectorListing]:
        limit = context.max_jobs if (context and context.max_jobs) else self.max_jobs
        listings: list[ConnectorListing] = []
        with self._build_client() as client:
            resp = self._safe_get(client, self.base_url)
            if resp is None:
                return []
            try:
                payload = resp.json()
            except ValueError as exc:
                logger.warning("[remotive] Invalid JSON response: %s", exc)
                return []

        jobs = payload.get("jobs", []) if isinstance(payload, dict) else []
        for item in jobs:
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or "").strip()
            company = str(item.get("company_name") or "").strip()
            url = str(item.get("url") or "").strip()
            if not title or not url:
                continue

            desc = strip_html(str(item.get("description") or ""))
            tags = [str(t) for t in (item.get("tags") or []) if t]
            category = str(item.get("category") or "").strip()
            if category:
                tags.append(category)

            if not self.matches_context(title, desc, context, tags=tags):
                continue

            loc = str(item.get("candidate_required_location") or "").strip()
            job_type = str(item.get("job_type") or "").strip()
            listings.append(
                ConnectorListing(
                    source_key=self.source_key,
                    source_platform="remotive",
                    title=title,
                    company_name=company,
                    original_application_url=url,
                    source_url=url,
                    description=desc,
                    location=loc,
                    work_mode_hint="Remote",
                    compensation_text=str(item.get("salary") or "").strip(),
                    opportunity_type_hint=job_type,
                    employment_arrangement_hint=job_type,
                    posting_date_text=str(item.get("publication_date") or "").strip(),
                    skills_hint=tags,
                    raw_metadata={"remotive_id": item.get("id"), "category": category},
                )
            )
            if len(listings) >= limit:
                break

        logger.info("[remotive] Discovered %d listings", len(listings))
        return listings
