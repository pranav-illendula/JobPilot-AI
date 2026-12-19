"""Coordinates multi-source discovery, deduplication, and fraud exclusion."""

from __future__ import annotations

from typing import Any

from app.discovery.academic_portals import AcademicPortalsAdapter
from app.discovery.base import DiscoveryAdapter
from app.discovery.company_careers import CompanyCareersAdapter
from app.discovery.government_portals import GovernmentPortalsAdapter
from app.discovery.indeed import IndeedAdapter
from app.discovery.internshala import InternshalaAdapter
from app.discovery.linkedin import LinkedInAdapter
from app.discovery.naukri import NaukriAdapter
from app.discovery.wellfound import WellfoundAdapter
from app.extraction.fraud_filter import evaluate_fraud_risk
from app.storage.models import RawJobListing
from app.storage.repositories import ExclusionRepository
from app.utils.deduplication import generate_job_id, normalize_url
from app.utils.logging import get_logger

logger = get_logger("discovery.manager")


def build_adapters_from_preferences(prefs: dict[str, Any]) -> list[DiscoveryAdapter]:
    """Instantiate enabled discovery adapters from preferences.yaml."""
    disc = prefs.get("discovery", {})
    sources = disc.get("sources", {})
    common = {
        "timeout_seconds": int(disc.get("request_timeout_seconds", 15)),
        "rate_limit_delay": float(disc.get("rate_limit_delay_seconds", 1.0)),
        "respect_robots": bool(disc.get("respect_robots_txt", True)),
        "max_results": int(disc.get("max_results_per_source", 25)),
    }
    adapters: list[DiscoveryAdapter] = []

    if sources.get("company_careers", {}).get("enabled", True):
        cc = sources.get("company_careers", {})
        adapters.append(
            CompanyCareersAdapter(
                greenhouse_boards=cc.get("greenhouse_boards", []),
                lever_boards=cc.get("lever_boards", []),
                ashby_boards=cc.get("ashby_boards", []),
                remote_feeds=cc.get("remote_feeds", []),
                **common,
            )
        )
    if sources.get("internshala", {}).get("enabled", True):
        adapters.append(InternshalaAdapter(**common))
    if sources.get("linkedin", {}).get("enabled", True):
        adapters.append(LinkedInAdapter(**common))
    if sources.get("indeed", {}).get("enabled", True):
        adapters.append(IndeedAdapter(**common))
    if sources.get("wellfound", {}).get("enabled", True):
        adapters.append(WellfoundAdapter(**common))
    if sources.get("naukri", {}).get("enabled", True):
        adapters.append(NaukriAdapter(**common))
    if sources.get("government_portals", {}).get("enabled", True):
        adapters.append(
            GovernmentPortalsAdapter(
                portal_configs=sources.get("government_portals", {}).get("urls"),
                **common,
            )
        )
    if sources.get("academic_portals", {}).get("enabled", True):
        adapters.append(
            AcademicPortalsAdapter(
                portal_configs=sources.get("academic_portals", {}).get("urls"),
                **common,
            )
        )
    return adapters


class DiscoveryManager:
    """Runs all enabled discovery adapters with failure isolation, dedup, and fraud exclusion."""

    def __init__(
        self,
        adapters: list[DiscoveryAdapter],
        exclusion_repo: ExclusionRepository | None = None,
    ) -> None:
        self.adapters = adapters
        self.exclusion_repo = exclusion_repo

    def discover_all(
        self, queries: list[str]
    ) -> tuple[list[tuple[str, RawJobListing, list[str]]], list[str]]:
        """Run all adapters and return deduplicated listings + any adapter errors.

        Each returned item is (job_id, primary_raw_listing, alternative_urls).
        """
        raw_items: list[RawJobListing] = []
        errors: list[str] = []

        for adapter in self.adapters:
            try:
                found = adapter.discover(queries)
                raw_items.extend(found)
            except Exception as exc:
                msg = f"Source {adapter.source_name} failed: {exc}"
                logger.error(msg)
                errors.append(msg)

        deduped: dict[str, tuple[RawJobListing, list[str]]] = {}
        for item in raw_items:
            canon_url = normalize_url(item.url)
            if self.exclusion_repo and canon_url and self.exclusion_repo.is_excluded(canon_url):
                logger.debug("Skipping previously excluded listing: %s", canon_url)
                continue

            is_fraud, reason = evaluate_fraud_risk(item)
            if is_fraud:
                logger.warning("Excluded suspicious listing (%s - %s): %s", item.organization, item.title, reason)
                if self.exclusion_repo and canon_url:
                    self.exclusion_repo.add_exclusion(
                        canon_url, reason, item.organization, item.title
                    )
                continue

            job_id = generate_job_id(item.organization, item.title, canon_url)
            if job_id not in deduped:
                deduped[job_id] = (item, [])
            else:
                primary, alts = deduped[job_id]
                # Prefer official company/gov/academic source over third-party boards
                if _source_priority(item.source_name) > _source_priority(primary.source_name):
                    if primary.url and normalize_url(primary.url) != canon_url:
                        alts.append(primary.url)
                    deduped[job_id] = (item, alts)
                elif canon_url and canon_url != normalize_url(primary.url) and item.url not in alts:
                    alts.append(item.url)

        results = [(jid, primary, alts) for jid, (primary, alts) in deduped.items()]
        logger.info(
            "Discovery summary: %d raw -> %d deduplicated non-fraudulent listings (%d adapter errors)",
            len(raw_items),
            len(results),
            len(errors),
        )
        return results, errors


def _source_priority(source_name: str) -> int:
    s = (source_name or "").lower()
    if s.startswith(("gov:", "academic:", "greenhouse:", "lever:", "ashby:")):
        return 3
    if s in {"remotive", "himalayas"}:
        return 2
    return 1
