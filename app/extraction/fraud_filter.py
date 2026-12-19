"""Strict fraud prevention and authenticity screening for internship listings."""

from __future__ import annotations

import re
from urllib.parse import urlparse

from app.storage.models import RawJobListing

_FEE_PATTERNS = [
    re.compile(r"(?i)\b(registration|application|training|certificate|exam|processing)\s+(fee|fees|charge|charges|deposit)\b"),
    re.compile(r"(?i)\bpay\s+to\s+(apply|join|register|enroll)\b"),
    re.compile(r"(?i)\b(refundable|security)\s+deposit\b"),
    re.compile(r"(?i)\b(stipend|internship)\s+after\s+paying\b"),
    re.compile(r"(?i)\bpurchase\s+(our\s+)?(course|training|kit|product|software)\b"),
    re.compile(r"(?i)\b(₹|rs\.?|inr|\$)\s*\d+\s*(only\s*)?(registration|fee|training\s+cost)\b"),
]

_FAKE_TRAINING_PATTERNS = [
    re.compile(r"(?i)\b(industrial|virtual)\s+training\s+program\b.*\b(certificate\s+fee|paid\s+course)\b"),
    re.compile(r"(?i)\bguaranteed\s+(placement|job)\s+(program|course)\b.*\bfee\b"),
    re.compile(r"(?i)\bpay\s+for\s+certification\b"),
]

_SUSPICIOUS_LINK_DOMAINS = {
    "bit.ly",
    "tinyurl.com",
    "t.co",
    "goo.gl",
    "rb.gy",
    "cutt.ly",
    "shorturl.at",
    "t.me",
    "telegram.me",
    "wa.me",
    "chat.whatsapp.com",
}

_SUSPICIOUS_TEXT_SIGNALS = [
    re.compile(r"(?i)\bsend\s+money\b"),
    re.compile(r"(?i)\bwhatsapp\s+your\s+fee\b"),
    re.compile(r"(?i)\bearn\s+\$?\d{4,}\s+per\s+day\s+no\s+skills\b"),
]


def evaluate_fraud_risk(listing: RawJobListing) -> tuple[bool, str]:
    """Return (is_suspicious, reason).

    Suspicious listings must NEVER enter the main sheet, Needs Verification tab,
    daily email, or resume-generation pipeline.
    """
    org = (listing.organization or "").strip()
    title = (listing.title or "").strip()
    if not org or org.lower() in {"unknown", "confidential", "n/a", "none"}:
        return True, "Unverifiable or missing organization identity"
    if not title:
        return True, "Missing internship or role title"

    for url_str in (listing.url, listing.apply_url):
        if not url_str:
            continue
        parsed = urlparse(url_str)
        host = (parsed.hostname or "").lower()
        if host in _SUSPICIOUS_LINK_DOMAINS:
            return True, f"Suspicious shortened or messaging-only recruitment link ({host})"

    combined = "\n".join(
        [title, org, listing.stipend_text or "", listing.description or ""]
    )
    for pattern in _FEE_PATTERNS:
        if pattern.search(combined):
            return True, "Requires registration/application/training fee or deposit"

    for pattern in _FAKE_TRAINING_PATTERNS:
        if pattern.search(combined):
            return True, "Paid training course disguised as internship"

    for pattern in _SUSPICIOUS_TEXT_SIGNALS:
        if pattern.search(combined):
            return True, "Matches fraudulent recruitment signal"

    return False, ""
