"""Pluggable key-gated job aggregator connectors (disabled unless API keys are configured)."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote_plus

from app.connectors.base import (
    BaseConnector,
    ConnectorListing,
    ConnectorSearchContext,
    strip_html,
)
from app.core.config import get_web_settings
from app.core.logging import get_logger

logger = get_logger("connectors.key_gated")


class AdzunaConnector(BaseConnector):
    """Pluggable connector for the official Adzuna Jobs API (requires ADZUNA_APP_ID & ADZUNA_APP_KEY)."""

    source_key = "adzuna"
    display_name = "Adzuna"
    source_type = "key_gated"
    requires_api_key = True

    def is_enabled(self) -> bool:
        settings = get_web_settings()
        return bool(settings.adzuna_app_id.strip() and settings.adzuna_app_key.strip())

    def discover(self, context: ConnectorSearchContext | None = None) -> list[ConnectorListing]:
        if not self.is_enabled():
            logger.debug("[adzuna] Disabled (ADZUNA_APP_ID/ADZUNA_APP_KEY not configured).")
            return []

        settings = get_web_settings()
        limit = context.max_jobs if (context and context.max_jobs) else self.max_jobs
        query = (context.queries[0] if (context and context.queries) else "software engineer").strip()
        url = (
            f"https://api.adzuna.com/v1/api/jobs/us/search/1"
            f"?app_id={quote_plus(settings.adzuna_app_id.strip())}"
            f"&app_key={quote_plus(settings.adzuna_app_key.strip())}"
            f"&results_per_page={min(limit, 50)}&what={quote_plus(query)}"
        )

        listings: list[ConnectorListing] = []
        with self._build_client() as client:
            resp = self._safe_get(client, url)
            if resp is None:
                return []
            try:
                payload = resp.json()
            except ValueError:
                return []

        for item in (payload.get("results") or []):
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or "").strip()
            apply_url = str(item.get("redirect_url") or "").strip()
            if not title or not apply_url:
                continue
            company = str(((item.get("company") or {}).get("display_name")) or "").strip()
            loc = str(((item.get("location") or {}).get("display_name")) or "").strip()
            sal_min = item.get("salary_min")
            sal_max = item.get("salary_max")
            comp_text = ""
            if sal_min is not None and sal_max is not None:
                comp_text = f"USD {float(sal_min):,.0f} - {float(sal_max):,.0f}/year"
            elif sal_min is not None:
                comp_text = f"USD {float(sal_min):,.0f}/year"

            listings.append(
                ConnectorListing(
                    source_key=self.source_key,
                    source_platform="adzuna",
                    title=strip_html(title),
                    company_name=company or "Unavailable",
                    original_application_url=apply_url,
                    source_url=apply_url,
                    description=strip_html(str(item.get("description") or "")),
                    location=loc,
                    compensation_text=comp_text,
                    opportunity_type_hint=str(item.get("contract_type") or "").strip(),
                    posting_date_text=str(item.get("created") or "").strip(),
                )
            )
            if len(listings) >= limit:
                break
        return listings


class JSearchConnector(BaseConnector):
    """Pluggable connector for JSearch RapidAPI (requires JSEARCH_API_KEY)."""

    source_key = "jsearch"
    display_name = "JSearch (RapidAPI)"
    source_type = "key_gated"
    requires_api_key = True

    def is_enabled(self) -> bool:
        settings = get_web_settings()
        return bool(settings.jsearch_api_key.strip())

    def discover(self, context: ConnectorSearchContext | None = None) -> list[ConnectorListing]:
        if not self.is_enabled():
            logger.debug("[jsearch] Disabled (JSEARCH_API_KEY not configured).")
            return []

        settings = get_web_settings()
        limit = context.max_jobs if (context and context.max_jobs) else self.max_jobs
        query = (context.queries[0] if (context and context.queries) else "software engineer").strip()
        url = f"https://jsearch.p.rapidapi.com/search?query={quote_plus(query)}&num_pages=1"
        headers = {
            "X-RapidAPI-Key": settings.jsearch_api_key.strip(),
            "X-RapidAPI-Host": "jsearch.p.rapidapi.com",
        }

        listings: list[ConnectorListing] = []
        with self._build_client() as client:
            resp = self._safe_get(client, url, headers=headers)
            if resp is None:
                return []
            try:
                payload = resp.json()
            except ValueError:
                return []

        for item in (payload.get("data") or []):
            if not isinstance(item, dict):
                continue
            title = str(item.get("job_title") or "").strip()
            apply_url = str(item.get("job_apply_link") or "").strip()
            if not title or not apply_url:
                continue
            city = str(item.get("job_city") or "").strip()
            country = str(item.get("job_country") or "").strip()
            loc = ", ".join(p for p in (city, country) if p)
            listings.append(
                ConnectorListing(
                    source_key=self.source_key,
                    source_platform="jsearch",
                    title=title,
                    company_name=str(item.get("employer_name") or "Unavailable").strip(),
                    company_website=str(item.get("employer_website") or "").strip(),
                    original_application_url=apply_url,
                    source_url=apply_url,
                    description=strip_html(str(item.get("job_description") or "")),
                    location=loc,
                    work_mode_hint="Remote" if item.get("job_is_remote") else "",
                    opportunity_type_hint=str(item.get("job_employment_type") or "").strip(),
                    posting_date_text=str(item.get("job_posted_at_datetime_utc") or "").strip(),
                )
            )
            if len(listings) >= limit:
                break
        return listings


class USAJobsConnector(BaseConnector):
    """Pluggable connector for the official USAJOBS API (requires USAJOBS_API_KEY)."""

    source_key = "usajobs"
    display_name = "USAJOBS"
    source_type = "key_gated"
    requires_api_key = True

    def is_enabled(self) -> bool:
        settings = get_web_settings()
        return bool(settings.usajobs_api_key.strip())

    def discover(self, context: ConnectorSearchContext | None = None) -> list[ConnectorListing]:
        if not self.is_enabled():
            logger.debug("[usajobs] Disabled (USAJOBS_API_KEY not configured).")
            return []

        settings = get_web_settings()
        limit = context.max_jobs if (context and context.max_jobs) else self.max_jobs
        query = (context.queries[0] if (context and context.queries) else "software").strip()
        url = (
            f"https://data.usajobs.gov/api/search?Keyword={quote_plus(query)}"
            f"&ResultsPerPage={min(limit, 50)}"
        )
        headers: dict[str, Any] = {
            "Authorization-Key": settings.usajobs_api_key.strip(),
            "Host": "data.usajobs.gov",
        }
        if settings.usajobs_user_agent.strip():
            headers["User-Agent"] = settings.usajobs_user_agent.strip()

        listings: list[ConnectorListing] = []
        with self._build_client() as client:
            resp = self._safe_get(client, url, headers=headers)
            if resp is None:
                return []
            try:
                payload = resp.json()
            except ValueError:
                return []

        items = ((payload.get("SearchResult") or {}).get("SearchResultItems")) or []
        for entry in items:
            if not isinstance(entry, dict):
                continue
            desc_obj = entry.get("MatchedObjectDescriptor") or {}
            title = str(desc_obj.get("PositionTitle") or "").strip()
            apply_uris = desc_obj.get("ApplyURI") or []
            apply_url = str(apply_uris[0] if apply_uris else desc_obj.get("PositionURI") or "").strip()
            if not title or not apply_url:
                continue
            org = str(desc_obj.get("OrganizationName") or "US Federal Agency").strip()
            loc = str(desc_obj.get("PositionLocationDisplay") or "").strip()
            qual_summary = str(desc_obj.get("QualificationSummary") or "").strip()
            listings.append(
                ConnectorListing(
                    source_key=self.source_key,
                    source_platform="usajobs",
                    title=title,
                    company_name=org,
                    original_application_url=apply_url,
                    source_url=str(desc_obj.get("PositionURI") or apply_url).strip(),
                    description=qual_summary,
                    location=loc,
                    organization_type_hint="Government organizations",
                    posting_date_text=str(desc_obj.get("PublicationStartDate") or "").strip(),
                    deadline_text=str(desc_obj.get("ApplicationCloseDate") or "").strip(),
                )
            )
            if len(listings) >= limit:
                break
        return listings
