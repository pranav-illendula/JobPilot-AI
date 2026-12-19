"""Free public Himalayas remote jobs API connector."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.connectors.base import (
    BaseConnector,
    ConnectorListing,
    ConnectorSearchContext,
    strip_html,
)
from app.core.logging import get_logger

logger = get_logger("connectors.himalayas")


class HimalayasConnector(BaseConnector):
    """Connector for the public unauthenticated Himalayas remote jobs JSON API."""

    source_key = "himalayas"
    display_name = "Himalayas"
    source_type = "public_api"
    requires_api_key = False
    BASE_URL = "https://himalayas.app/jobs/api"

    def __init__(self, base_url: str | None = None, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.base_url = base_url or self.BASE_URL

    @staticmethod
    def _format_salary(item: dict[str, Any]) -> str:
        min_sal = item.get("minSalary")
        max_sal = item.get("maxSalary")
        currency = str(item.get("currency") or "USD").strip()
        if min_sal is None and max_sal is None:
            return ""
        try:
            if min_sal is not None and max_sal is not None:
                return f"{currency} {float(min_sal):,.0f} - {float(max_sal):,.0f}/year"
            val = float(min_sal if min_sal is not None else max_sal)
            return f"{currency} {val:,.0f}/year"
        except (TypeError, ValueError):
            return ""

    @staticmethod
    def _format_pub_date(raw_pub: Any) -> str:
        if raw_pub is None or raw_pub == "":
            return ""
        if isinstance(raw_pub, (int, float)):
            try:
                ts = float(raw_pub)
                if ts > 1e12:
                    ts /= 1000.0
                return datetime.fromtimestamp(ts, tz=timezone.utc).date().isoformat()
            except (OSError, ValueError):
                return ""
        return str(raw_pub).strip()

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
                logger.warning("[himalayas] Invalid JSON response: %s", exc)
                return []

        jobs = payload.get("jobs", []) if isinstance(payload, dict) else []
        for item in jobs:
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or "").strip()
            company = str(item.get("companyName") or "").strip()
            apply_url = str(item.get("applicationLink") or item.get("guid") or "").strip()
            if not title or not apply_url:
                continue

            desc = strip_html(str(item.get("description") or item.get("excerpt") or ""))
            categories = [str(c) for c in (item.get("categories") or []) if c]
            seniority = [str(s) for s in (item.get("seniority") or []) if s]
            if not self.matches_context(title, desc, context, tags=categories):
                continue

            locs = item.get("locationRestrictions") or []
            if isinstance(locs, list) and locs:
                loc_str = ", ".join(str(x).strip() for x in locs if str(x).strip())
            else:
                loc_str = "Worldwide"

            listings.append(
                ConnectorListing(
                    source_key=self.source_key,
                    source_platform="himalayas",
                    title=title,
                    company_name=company,
                    original_application_url=apply_url,
                    source_url=str(item.get("guid") or apply_url).strip(),
                    description=desc,
                    location=loc_str,
                    work_mode_hint="Remote",
                    compensation_text=self._format_salary(item),
                    experience_hint=", ".join(seniority),
                    opportunity_type_hint=str(item.get("employmentType") or "").strip(),
                    posting_date_text=self._format_pub_date(item.get("pubDate")),
                    skills_hint=categories,
                    raw_metadata={"guid": item.get("guid"), "seniority": seniority},
                )
            )
            if len(listings) >= limit:
                break

        logger.info("[himalayas] Discovered %d listings", len(listings))
        return listings
