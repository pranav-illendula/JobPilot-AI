"""Free public Lever ATS postings API connector."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.connectors.base import (
    BaseConnector,
    ConnectorError,
    ConnectorListing,
    ConnectorSearchContext,
    strip_html,
)
from app.core.logging import get_logger

logger = get_logger("connectors.lever")

DEFAULT_LEVER_SLUGS: tuple[str, ...] = (
    "palantir",
    "mistral",
)


class LeverConnector(BaseConnector):
    """Connector for official public Lever job postings JSON feeds."""

    source_key = "lever"
    display_name = "Lever ATS"
    source_type = "ats_feed"
    requires_api_key = False

    def __init__(self, board_slugs: list[str] | tuple[str, ...] | None = None, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.board_slugs = list(board_slugs) if board_slugs is not None else list(DEFAULT_LEVER_SLUGS)

    @staticmethod
    def _format_created_at(raw_ts: Any) -> str:
        if raw_ts is None or raw_ts == "":
            return ""
        try:
            ts = float(raw_ts)
            if ts > 1e12:
                ts /= 1000.0
            return datetime.fromtimestamp(ts, tz=timezone.utc).date().isoformat()
        except (TypeError, ValueError, OSError):
            return str(raw_ts).strip()

    def discover(self, context: ConnectorSearchContext | None = None) -> list[ConnectorListing]:
        limit = context.max_jobs if (context and context.max_jobs) else self.max_jobs
        slugs = (
            context.board_slugs.get("lever")
            if (context and context.board_slugs.get("lever"))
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
                url = f"https://api.lever.co/v0/postings/{clean_slug}?mode=json"
                try:
                    resp = self._safe_get(client, url)
                except ConnectorError as exc:
                    last_error = exc
                    logger.warning("[lever:%s] Fetch failed: %s", clean_slug, exc)
                    continue

                any_succeeded = True
                if resp is None:
                    continue
                try:
                    jobs = resp.json()
                except ValueError as exc:
                    logger.warning("[lever:%s] Invalid JSON: %s", clean_slug, exc)
                    continue

                if not isinstance(jobs, list):
                    continue

                company_display = clean_slug.replace("-", " ").title()
                for item in jobs:
                    if not isinstance(item, dict):
                        continue
                    title = str(item.get("text") or "").strip()
                    hosted_url = str(item.get("hostedUrl") or "").strip()
                    apply_url = str(item.get("applyUrl") or hosted_url).strip()
                    if not title or not apply_url:
                        continue

                    desc_parts = [
                        strip_html(str(item.get("description") or item.get("descriptionPlain") or "")),
                        strip_html(str(item.get("additional") or item.get("additionalPlain") or "")),
                    ]
                    desc = " ".join(p for p in desc_parts if p).strip()
                    cats = item.get("categories") if isinstance(item.get("categories"), dict) else {}
                    tags = [str(v) for v in cats.values() if v]
                    if not self.matches_context(title, desc, context, tags=tags):
                        continue

                    loc = str(cats.get("location") or "").strip()
                    workplace = str(item.get("workplaceType") or "").strip()
                    commitment = str(cats.get("commitment") or "").strip()
                    listings.append(
                        ConnectorListing(
                            source_key=self.source_key,
                            source_platform=f"lever:{clean_slug}",
                            title=title,
                            company_name=company_display,
                            original_application_url=apply_url,
                            source_url=hosted_url or apply_url,
                            description=desc,
                            location=loc,
                            work_mode_hint=workplace or ("Remote" if "remote" in loc.lower() else ""),
                            opportunity_type_hint=commitment,
                            employment_arrangement_hint=commitment,
                            posting_date_text=self._format_created_at(item.get("createdAt")),
                            skills_hint=tags,
                            raw_metadata={"lever_id": item.get("id"), "slug": clean_slug},
                        )
                    )
                    if len(listings) >= limit:
                        return listings

        if not any_succeeded and last_error is not None:
            raise last_error

        logger.info("[lever] Discovered %d listings", len(listings))
        return listings
