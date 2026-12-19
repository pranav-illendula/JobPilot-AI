"""Modular job discovery orchestration, SSRF-guarded URL verification, deduplication, and stale refresh."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.connectors.base import (
    DEFAULT_HEADERS,
    BaseConnector,
    ConnectorListing,
    ConnectorSearchContext,
)
from app.connectors.registry import (
    build_connector_registry,
    sync_job_sources,
)
from app.core.config import get_web_settings
from app.core.logging import get_logger
from app.core.security import is_safe_http_url
from app.db.base import utc_now
from app.db.models import (
    CandidateProfile,
    Company,
    JobListing,
    JobSkill,
    JobSource,
    Skill,
    User,
)
from app.schemas.discovery import (
    DiscoveryRunRequest,
    DiscoveryRunResponse,
    JobSourceOut,
    SourceRunResult,
)
from app.services.job_normalizer import (
    UNAVAILABLE,
    NormalizedJobData,
    normalize_listing,
)
from app.utils.deduplication import normalize_text_token, normalize_url

logger = get_logger("services.discovery")

_CLOSED_BODY_INDICATORS = (
    "no longer accepting applications",
    "this job has expired",
    "position has been filled",
    "application closed",
    "job closed",
)


@dataclass
class VerificationResult:
    is_verified: bool
    listing_status: str
    notes: str


class WebSourceVerifier:
    """SSRF-guarded URL liveness verifier for discovered job listings."""

    def __init__(
        self,
        *,
        timeout_seconds: float | None = None,
        transport: httpx.BaseTransport | None = None,
        client_factory: Callable[[], httpx.Client] | None = None,
    ) -> None:
        settings = get_web_settings()
        self.timeout_seconds = (
            float(timeout_seconds)
            if timeout_seconds is not None
            else float(settings.connector_timeout_seconds)
        )
        self.transport = transport
        self.client_factory = client_factory

    def _build_client(self) -> httpx.Client:
        if self.client_factory is not None:
            return self.client_factory()
        kwargs: dict[str, Any] = {
            "timeout": self.timeout_seconds,
            "headers": DEFAULT_HEADERS,
            "follow_redirects": True,
        }
        if self.transport is not None:
            kwargs["transport"] = self.transport
        return httpx.Client(**kwargs)

    def verify_url(
        self,
        url: str,
        *,
        application_deadline: datetime | None = None,
        now: datetime | None = None,
    ) -> VerificationResult:
        current_now = now or utc_now()
        if application_deadline is not None and application_deadline < current_now:
            return VerificationResult(
                is_verified=False,
                listing_status="Expired",
                notes="Application deadline has passed.",
            )

        # CRITICAL: Always enforce SSRF guard BEFORE any outbound HTTP request
        if not is_safe_http_url(url):
            logger.warning("SSRF guard blocked verification of unsafe URL: %s", url)
            return VerificationResult(
                is_verified=False,
                listing_status="Needs Verification",
                notes="Blocked unsafe/private URL by SSRF guard.",
            )

        try:
            with self._build_client() as client:
                resp = client.get(url)
        except Exception as exc:
            return VerificationResult(
                is_verified=False,
                listing_status="Needs Verification",
                notes=f"URL verification request failed: {exc}"[:250],
            )

        if resp.status_code in {404, 410}:
            return VerificationResult(
                is_verified=False,
                listing_status="Closed",
                notes=f"HTTP {resp.status_code} (listing unavailable)",
            )
        if resp.status_code >= 500:
            return VerificationResult(
                is_verified=False,
                listing_status="Needs Verification",
                notes=f"Upstream HTTP {resp.status_code}",
            )
        if resp.status_code in {401, 403, 429}:
            return VerificationResult(
                is_verified=False,
                listing_status="Needs Verification",
                notes=f"Access restricted (HTTP {resp.status_code}); manual verification required.",
            )
        if resp.status_code >= 400:
            return VerificationResult(
                is_verified=False,
                listing_status="Needs Verification",
                notes=f"HTTP {resp.status_code}",
            )

        body_low = resp.text[:15000].lower()
        if any(ind in body_low for ind in _CLOSED_BODY_INDICATORS):
            return VerificationResult(
                is_verified=False,
                listing_status="Closed",
                notes="Listing page indicates applications are closed.",
            )

        return VerificationResult(
            is_verified=True,
            listing_status="Active",
            notes="Verified active URL.",
        )


def source_priority(source_platform: str) -> int:
    """Rank official/ATS boards above third-party aggregators and RSS feeds."""
    s = (source_platform or "").strip().lower()
    if s.startswith(("greenhouse", "lever", "ashby", "gov:", "academic:")):
        return 3
    if s in {"remotive", "himalayas", "usajobs"}:
        return 2
    return 1


def _get_or_create_company(
    db: Session,
    name: str,
    website: str,
    organization_type: str,
) -> Company:
    norm = normalize_text_token(name) or name.strip().lower()
    existing = db.scalar(select(Company).where(Company.normalized_name == norm))
    if existing is not None:
        if existing.website == UNAVAILABLE and website != UNAVAILABLE:
            existing.website = website
        if existing.organization_type == UNAVAILABLE and organization_type != UNAVAILABLE:
            existing.organization_type = organization_type
        return existing

    try:
        with db.begin_nested():
            company = Company(
                name=name[:255],
                normalized_name=norm[:255],
                website=website[:512] or UNAVAILABLE,
                organization_type=organization_type[:64] or UNAVAILABLE,
            )
            db.add(company)
            db.flush()
            return company
    except IntegrityError:
        existing = db.scalar(select(Company).where(Company.normalized_name == norm))
        if existing is not None:
            return existing
        raise


def _get_or_create_skill(db: Session, name: str, category: str) -> Skill:
    cleaned = name.strip()
    norm = cleaned.lower()
    existing = db.scalar(select(Skill).where(Skill.normalized_name == norm))
    if existing is not None:
        return existing
    try:
        with db.begin_nested():
            skill = Skill(name=cleaned[:120], normalized_name=norm[:120], category=category or "other")
            db.add(skill)
            db.flush()
            return skill
    except IntegrityError:
        existing = db.scalar(select(Skill).where(Skill.normalized_name == norm))
        if existing is not None:
            return existing
        raise


def _sync_job_skills(
    db: Session,
    job_id: str,
    required_skills: list[tuple[str, str]],
    preferred_skills: list[tuple[str, str]],
) -> None:
    existing_pairs = {
        (row.skill_id, row.requirement_type)
        for row in db.scalars(select(JobSkill).where(JobSkill.job_id == job_id)).all()
    }
    for req_type, items in (("required", required_skills), ("preferred", preferred_skills)):
        for skill_name, category in items:
            skill_obj = _get_or_create_skill(db, skill_name, category)
            key = (skill_obj.id, req_type)
            if key in existing_pairs:
                continue
            existing_pairs.add(key)
            try:
                with db.begin_nested():
                    db.add(
                        JobSkill(
                            job_id=job_id,
                            skill_id=skill_obj.id,
                            requirement_type=req_type,
                        )
                    )
                    db.flush()
            except IntegrityError:
                pass


def build_search_context(
    db: Session,
    user: User | None,
    request: DiscoveryRunRequest | None,
) -> ConnectorSearchContext:
    """Build candidate-specific ConnectorSearchContext from profile + optional overrides."""
    cfg: dict[str, Any] = {}
    if user is not None:
        profile = db.scalar(select(CandidateProfile).where(CandidateProfile.user_id == user.id))
        if profile is not None and isinstance(profile.search_configuration_json, dict):
            cfg = profile.search_configuration_json

    queries = list(cfg.get("queries") or [])
    if request and request.queries is not None:
        queries = [q.strip() for q in request.queries if q and q.strip()]

    return ConnectorSearchContext(
        queries=queries,
        opportunity_types=list(cfg.get("opportunity_types") or []),
        primary_domains=list(cfg.get("primary_domains") or []),
        secondary_domains=list(cfg.get("secondary_domains") or []),
        custom_domains=list(cfg.get("custom_domains") or []),
        work_modes=list(cfg.get("work_modes") or []),
        preferred_countries=list(cfg.get("preferred_countries") or []),
        max_jobs=request.max_jobs_per_connector if request else None,
        board_slugs=dict(request.board_slugs or {}) if request else {},
        rss_urls=list(request.rss_urls or []) if request else [],
    )


def refresh_stale_listings(
    db: Session,
    verifier: WebSourceVerifier,
    *,
    max_verify_budget: int,
    stale_hours: int,
    now: datetime | None = None,
) -> tuple[int, int, int]:
    """Recheck stale active listings or past-deadline listings.

    Returns `(updated_count, expired_count, budget_used)`.
    """
    current_now = now or utc_now()
    cutoff = current_now - timedelta(hours=max(1, stale_hours))

    stale_rows = list(
        db.scalars(
            select(JobListing)
            .where(
                JobListing.listing_status == "Active",
                or_(
                    JobListing.last_verified_at < cutoff,
                    JobListing.application_deadline < current_now,
                ),
            )
            .order_by(JobListing.last_verified_at.asc())
            .limit(max(0, max_verify_budget))
        ).all()
    )

    updated_count = 0
    expired_count = 0
    budget_used = 0

    for listing in stale_rows:
        if listing.application_deadline is not None and listing.application_deadline < current_now:
            listing.listing_status = "Expired"
            listing.is_verified = False
            listing.last_verified_at = current_now
            listing.verification_notes = "Application deadline has passed."
            expired_count += 1
            updated_count += 1
            continue

        if budget_used >= max_verify_budget:
            break
        result = verifier.verify_url(
            listing.original_application_url,
            application_deadline=listing.application_deadline,
            now=current_now,
        )
        budget_used += 1
        listing.last_verified_at = current_now
        listing.is_verified = result.is_verified
        listing.listing_status = result.listing_status
        listing.verification_notes = result.notes[:255]
        updated_count += 1
        if result.listing_status in {"Expired", "Closed"}:
            expired_count += 1

    return updated_count, expired_count, budget_used


def _merge_alt_urls(existing_alts: list[str], candidate_url: str, primary_canonical: str) -> list[str]:
    result = list(existing_alts or [])
    cand_norm = normalize_url(candidate_url)
    if not candidate_url or cand_norm == primary_canonical:
        return result
    existing_norms = {normalize_url(u) for u in result}
    if cand_norm not in existing_norms:
        result.append(candidate_url[:1024])
    return result


def run_discovery(
    db: Session,
    *,
    user: User | None = None,
    request: DiscoveryRunRequest | None = None,
    connectors: list[BaseConnector] | None = None,
    transport: httpx.BaseTransport | None = None,
    verifier: WebSourceVerifier | None = None,
    on_jobs_discovered: Callable[[Session, list[str]], None] | None = None,
) -> DiscoveryRunResponse:
    """Execute fault-isolated multi-source discovery, normalization, dedup, and storage."""
    settings = get_web_settings()
    now = utc_now()

    all_connectors = (
        connectors
        if connectors is not None
        else build_connector_registry(
            transport=transport,
            board_slugs=request.board_slugs if request else None,
            rss_urls=request.rss_urls if request else None,
            max_jobs=request.max_jobs_per_connector if request else None,
        )
    )
    source_map = sync_job_sources(db, all_connectors)
    context = build_search_context(db, user, request)
    active_verifier = verifier or WebSourceVerifier(transport=transport)

    max_verify_budget = int(settings.max_verify_urls_per_run)
    stale_updated, expired_count, budget_used = refresh_stale_listings(
        db,
        active_verifier,
        max_verify_budget=max_verify_budget,
        stale_hours=int(settings.stale_listing_hours),
        now=now,
    )

    allowed_sources = (
        {s.strip().lower() for s in request.sources if s and s.strip()}
        if (request and request.sources)
        else None
    )

    raw_listings: list[ConnectorListing] = []
    source_results: list[SourceRunResult] = []

    for conn in all_connectors:
        if allowed_sources is not None and conn.source_key.lower() not in allowed_sources:
            continue

        src_row = source_map.get(conn.source_key)
        if not conn.is_enabled():
            if src_row is not None:
                src_row.is_enabled = False
                src_row.last_status = "disabled"
            source_results.append(
                SourceRunResult(
                    source_key=conn.source_key,
                    display_name=conn.display_name,
                    status="disabled",
                    fetched_count=0,
                    error="",
                )
            )
            continue

        try:
            fetched = conn.discover(context)
            raw_listings.extend(fetched)
            if src_row is not None:
                src_row.last_run_at = utc_now()
                src_row.last_status = "success"
                src_row.last_error = ""
            source_results.append(
                SourceRunResult(
                    source_key=conn.source_key,
                    display_name=conn.display_name,
                    status="success",
                    fetched_count=len(fetched),
                    error="",
                )
            )
        except Exception as exc:
            err_msg = str(exc)[:1000]
            logger.error("Connector '%s' failed during discovery: %s", conn.source_key, err_msg)
            if src_row is not None:
                src_row.last_run_at = utc_now()
                src_row.last_status = "failed"
                src_row.last_error = err_msg
            source_results.append(
                SourceRunResult(
                    source_key=conn.source_key,
                    display_name=conn.display_name,
                    status="failed",
                    fetched_count=0,
                    error=err_msg,
                )
            )

    # Normalize & cross-source deduplicate in memory
    deduped_batch: dict[str, tuple[NormalizedJobData, list[str]]] = {}
    for raw in raw_listings:
        outcome = normalize_listing(raw)
        if not outcome.accepted or outcome.data is None:
            logger.debug(
                "Rejected listing '%s' (%s): %s",
                raw.title,
                raw.company_name,
                outcome.reason,
            )
            continue
        item = outcome.data
        if item.external_job_id not in deduped_batch:
            deduped_batch[item.external_job_id] = (item, [])
        else:
            current_primary, alt_urls = deduped_batch[item.external_job_id]
            if source_priority(item.source_platform) > source_priority(current_primary.source_platform):
                alt_urls = _merge_alt_urls(
                    alt_urls, current_primary.original_application_url, item.canonical_url
                )
                deduped_batch[item.external_job_id] = (item, alt_urls)
            else:
                alt_urls = _merge_alt_urls(
                    alt_urls, item.original_application_url, current_primary.canonical_url
                )
                deduped_batch[item.external_job_id] = (current_primary, alt_urls)

    new_count = 0
    updated_count = stale_updated
    touched_job_ids: list[str] = []

    for ext_id, (item, batch_alts) in deduped_batch.items():
        source_row = source_map.get(item.source_key)
        if source_row is None:
            source_row = sync_job_sources(db, all_connectors).get(item.source_key)
            assert source_row is not None

        company_row = _get_or_create_company(
            db, item.company_name, item.company_website, item.organization_type
        )

        existing = db.scalar(
            select(JobListing).where(
                or_(
                    JobListing.external_job_id == ext_id,
                    JobListing.canonical_url == item.canonical_url,
                )
            )
        )

        if existing is not None:
            alts = list(existing.alternative_urls_json or [])
            if source_priority(item.source_platform) > source_priority(existing.source_platform):
                alts = _merge_alt_urls(alts, existing.original_application_url, item.canonical_url)
                existing.source_id = source_row.id
                existing.source_platform = item.source_platform
                existing.original_application_url = item.original_application_url
                existing.canonical_url = item.canonical_url
                existing.company_id = company_row.id
                existing.company_name = item.company_name
                if item.company_website != UNAVAILABLE:
                    existing.company_website = item.company_website
                existing.description = item.description
                existing.description_hash = item.description_hash
            else:
                alts = _merge_alt_urls(alts, item.original_application_url, existing.canonical_url)

            for alt in batch_alts:
                alts = _merge_alt_urls(alts, alt, existing.canonical_url)
            existing.alternative_urls_json = alts

            # Update previously-unavailable metadata if incoming has better info
            if existing.technical_domain == UNAVAILABLE and item.technical_domain != UNAVAILABLE:
                existing.technical_domain = item.technical_domain
            if existing.opportunity_type == UNAVAILABLE and item.opportunity_type != UNAVAILABLE:
                existing.opportunity_type = item.opportunity_type
            if existing.compensation_text == UNAVAILABLE and item.compensation_text != UNAVAILABLE:
                existing.compensation_text = item.compensation_text
                existing.compensation_min_normalized = item.compensation_min_normalized
                existing.compensation_max_normalized = item.compensation_max_normalized
                existing.currency = item.currency

            if budget_used < max_verify_budget and not existing.is_verified:
                v_res = active_verifier.verify_url(
                    existing.original_application_url,
                    application_deadline=existing.application_deadline,
                    now=now,
                )
                budget_used += 1
                existing.is_verified = v_res.is_verified
                existing.listing_status = v_res.listing_status
                existing.verification_notes = v_res.notes[:255]
                existing.last_verified_at = now
                if v_res.listing_status in {"Expired", "Closed"}:
                    expired_count += 1

            _sync_job_skills(db, existing.id, item.required_skills, item.preferred_skills)
            updated_count += 1
            touched_job_ids.append(existing.id)
            continue

        # New JobListing
        if budget_used < max_verify_budget:
            v_res = active_verifier.verify_url(
                item.original_application_url,
                application_deadline=item.application_deadline,
                now=now,
            )
            budget_used += 1
        else:
            v_res = VerificationResult(
                is_verified=False,
                listing_status="Needs Verification",
                notes="Verification budget exceeded for this run.",
            )

        if v_res.listing_status in {"Expired", "Closed"}:
            expired_count += 1

        clean_alts: list[str] = []
        for alt in batch_alts:
            clean_alts = _merge_alt_urls(clean_alts, alt, item.canonical_url)

        job_row = JobListing(
            external_job_id=ext_id,
            company_id=company_row.id,
            source_id=source_row.id,
            title=item.title,
            company_name=item.company_name,
            company_website=item.company_website,
            description=item.description,
            description_hash=item.description_hash,
            technical_domain=item.technical_domain,
            opportunity_type=item.opportunity_type,
            employment_arrangement=item.employment_arrangement,
            experience_level=item.experience_level,
            experience_requirement=item.experience_requirement,
            min_experience_years=item.min_experience_years,
            education_requirement=item.education_requirement,
            location=item.location,
            country=item.country,
            work_mode=item.work_mode,
            remote_scope=item.remote_scope,
            work_authorization_required=item.work_authorization_required,
            cgpa_cutoff=item.cgpa_cutoff,
            compensation_text=item.compensation_text,
            compensation_min_normalized=item.compensation_min_normalized,
            compensation_max_normalized=item.compensation_max_normalized,
            currency=item.currency,
            internship_duration=item.internship_duration,
            duration_months=item.duration_months,
            application_deadline=item.application_deadline,
            deadline_text=item.deadline_text,
            posting_date=item.posting_date,
            posting_date_text=item.posting_date_text,
            source_platform=item.source_platform,
            original_application_url=item.original_application_url,
            canonical_url=item.canonical_url,
            alternative_urls_json=clean_alts,
            is_verified=v_res.is_verified,
            verification_notes=v_res.notes[:255],
            last_verified_at=now,
            listing_status=v_res.listing_status,
        )
        try:
            with db.begin_nested():
                db.add(job_row)
                db.flush()
            _sync_job_skills(db, job_row.id, item.required_skills, item.preferred_skills)
            new_count += 1
            touched_job_ids.append(job_row.id)
        except IntegrityError:
            logger.warning("Concurrent insert conflict for external_job_id=%s", ext_id)

    db.commit()

    if on_jobs_discovered is not None and touched_job_ids:
        on_jobs_discovered(db, touched_job_ids)

    return DiscoveryRunResponse(
        discovered_count=len(deduped_batch),
        new_count=new_count,
        updated_count=updated_count,
        expired_count=expired_count,
        source_results=source_results,
    )


def list_job_sources(
    db: Session,
    *,
    connectors: list[BaseConnector] | None = None,
) -> list[JobSourceOut]:
    """Return status metadata for all registered discovery connectors."""
    registry = connectors if connectors is not None else build_connector_registry()
    sync_job_sources(db, registry)
    db.commit()
    rows = list(db.scalars(select(JobSource).order_by(JobSource.source_key.asc())).all())
    return [
        JobSourceOut(
            id=row.id,
            source_key=row.source_key,
            display_name=row.display_name,
            source_type=row.source_type,
            is_enabled=row.is_enabled,
            requires_api_key=row.requires_api_key,
            last_run_at=row.last_run_at,
            last_status=row.last_status,
            last_error=row.last_error,
        )
        for row in rows
    ]
