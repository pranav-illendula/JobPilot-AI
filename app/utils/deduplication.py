"""URL normalization, stable Job ID generation, and deduplication."""

from __future__ import annotations

import hashlib
import re
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

_TRACKING_PARAMS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "ref",
    "refId",
    "trackingId",
    "trk",
    "fbclid",
    "gclid",
    "source",
}


def normalize_url(url: str) -> str:
    """Canonicalize an HTTP/HTTPS URL by stripping tracking query parameters and fragments."""
    if not url:
        return ""
    raw = url.strip()
    parsed = urlparse(raw)
    if not parsed.scheme or not parsed.netloc:
        return raw

    scheme = parsed.scheme.lower()
    netloc = parsed.netloc.lower()
    if netloc.startswith("www."):
        netloc = netloc[4:]

    path = re.sub(r"/+", "/", parsed.path or "/").rstrip("/") or "/"
    filtered_params = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if k not in _TRACKING_PARAMS
    ]
    filtered_params.sort(key=lambda kv: kv[0])
    query = urlencode(filtered_params)
    return urlunparse((scheme, netloc, path, "", query, ""))


def normalize_text_token(text: str) -> str:
    """Normalize organization or job title strings for deduplication keys."""
    if not text:
        return ""
    cleaned = re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()
    return re.sub(r"\s+", " ", cleaned)


def generate_job_id(organization: str, title: str, canonical_url: str = "") -> str:
    """Produce a stable, deterministic Job ID.

    Uses normalized organization + normalized title as the primary identity so that
    cross-posted listings for the same role resolve to a single master record, falling
    back to canonical URL if organization/title are missing.
    """
    org_norm = normalize_text_token(organization)
    title_norm = normalize_text_token(title)
    if org_norm and title_norm:
        key = f"{org_norm}::{title_norm}"
    else:
        key = normalize_url(canonical_url)
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:12].upper()
    return f"JOB-{digest}"
