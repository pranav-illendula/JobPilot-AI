"""Verification of application links and listing liveness."""

from __future__ import annotations

import httpx

from app.security.validation import is_safe_http_url
from app.storage.models import ListingStatus, RawJobListing
from app.utils.logging import get_logger

logger = get_logger("extraction.source_verifier")

_CLOSED_INDICATORS = (
    "no longer accepting applications",
    "this job has expired",
    "position has been filled",
    "application closed",
    "job closed",
    "404 not found",
)


class SourceVerifier:
    """Verifies direct application URLs and checks whether active listings remain open."""

    def __init__(self, timeout_seconds: int = 10) -> None:
        self.timeout_seconds = timeout_seconds

    def resolve_links(self, listing: RawJobListing) -> tuple[str, str]:
        """Return (direct_application_link, official_source_link)."""
        official = listing.url.strip() if is_safe_http_url(listing.url) else ""
        apply = listing.apply_url.strip() if is_safe_http_url(listing.apply_url) else ""
        if not apply:
            apply = official
        if not official:
            official = apply
        return apply, official

    def check_url_status(self, url: str) -> ListingStatus:
        """Perform a lightweight GET/HEAD check to verify an active listing is still open."""
        if not is_safe_http_url(url):
            return ListingStatus.NEEDS_VERIFICATION
        try:
            with httpx.Client(
                timeout=self.timeout_seconds,
                follow_redirects=True,
                headers={"User-Agent": "AIJobAgent/1.0 (Personal Internship Discovery)"},
            ) as client:
                resp = client.get(url)
                if resp.status_code in {404, 410}:
                    return ListingStatus.CLOSED
                if resp.status_code >= 500:
                    return ListingStatus.NEEDS_VERIFICATION
                # 403/429 can be anti-bot protection, do not falsely close valid listings
                if resp.status_code in {401, 403, 429}:
                    return ListingStatus.ACTIVE
                text_low = resp.text[:15000].lower()
                if any(ind in text_low for ind in _CLOSED_INDICATORS):
                    return ListingStatus.CLOSED
                return ListingStatus.ACTIVE
        except Exception as exc:
            logger.debug("URL verification error for %s: %s", url, exc)
            return ListingStatus.NEEDS_VERIFICATION
