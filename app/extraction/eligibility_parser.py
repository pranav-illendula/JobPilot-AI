"""Deterministic extraction of geographic, remote, academic, CGPA, and document eligibility."""

from __future__ import annotations

import re

from app.storage.models import RemoteEligibility

_ONSITE_OR_HYBRID_PATTERNS = [
    re.compile(r"(?i)\b(on-?site|onsite|in-?office|work\s+from\s+office|wfo)\b"),
    re.compile(r"(?i)\bhybrid\b"),
    re.compile(r"(?i)\boccasional\s+(office\s+)?visits?\b"),
    re.compile(r"(?i)\bmust\s+(relocate|commute|be\s+based\s+in|work\s+from\s+our\s+office)\b"),
    re.compile(r"(?i)\bremote[- ]first\b.*\b(office|in-person)\b"),
]

_FOREIGN_RESTRICTION_PATTERNS = [
    re.compile(r"(?i)\b(us|u\.s\.|united\s+states|usa)\s+(only|residents?|citizens?|work\s+authorization)\b"),
    re.compile(r"(?i)\bauthorized\s+to\s+work\s+in\s+the\s+(us|united\s+states|uk|eu|canada|australia)\b"),
    re.compile(r"(?i)\b(uk|eu|europe|canada|germany|singapore|australia)\s+(only|residents?|based)\b"),
    re.compile(r"(?i)\bmust\s+reside\s+in\s+(the\s+)?(us|usa|uk|eu|canada|europe)\b"),
    re.compile(r"(?i)\bremote\s*[-–(]\s*(us|usa|uk|eu|emea|americas|north\s+america)\s*[)]?\b"),
    re.compile(r"(?i)\bno\s+(visa\s+)?sponsorship\b.*\b(us|uk|eu|canada)\b"),
]

_INDIA_REMOTE_PATTERNS = [
    re.compile(r"(?i)\b(work\s+from\s+home|wfh)\b"),
    re.compile(r"(?i)\bremote\s*[-–(,]\s*(india|anywhere\s+in\s+india|pan\s+india)\b"),
    re.compile(r"(?i)\b(india|indian\s+applicants?)\b.*\bfully\s+remote\b"),
    re.compile(r"(?i)\bfully\s+remote\b.*\b(india|worldwide|global|anywhere)\b"),
    re.compile(r"(?i)\b(worldwide|global|work\s+from\s+anywhere)\b.*\bremote\b"),
    re.compile(r"(?i)\bremote\b.*\b(worldwide|global|work\s+from\s+anywhere|india)\b"),
]

_GENERIC_REMOTE_PATTERN = re.compile(r"(?i)\b(fully\s+)?remote\b")


def evaluate_remote_eligibility(
    location_text: str,
    work_mode_text: str,
    description: str,
    source_country_hint: str = "",
) -> tuple[RemoteEligibility, str, str]:
    """Evaluate strict remote-from-India eligibility.

    Returns (RemoteEligibility, work_mode, evidence).
    """
    combined_loc = f"{location_text} {work_mode_text}".strip()
    full_text = f"{combined_loc}\n{description}".strip()

    for pat in _ONSITE_OR_HYBRID_PATTERNS:
        m = pat.search(full_text)
        if m:
            # Guard against "not hybrid" or "no onsite required"
            start = max(0, m.start() - 12)
            prefix = full_text[start:m.start()].lower()
            if "not " not in prefix and "no " not in prefix:
                return (
                    RemoteEligibility.INELIGIBLE,
                    "Onsite/Hybrid",
                    f"Matched non-remote phrase: '{m.group(0)}'",
                )

    for pat in _FOREIGN_RESTRICTION_PATTERNS:
        m = pat.search(full_text)
        if m:
            return (
                RemoteEligibility.INELIGIBLE,
                "Location Restricted",
                f"Matched foreign restriction: '{m.group(0)}'",
            )

    for pat in _INDIA_REMOTE_PATTERNS:
        m = pat.search(full_text)
        if m:
            return (
                RemoteEligibility.VERIFIED_INDIA,
                "Remote",
                f"Verified remote India/global phrase: '{m.group(0)}'",
            )

    # If the source is Indian (e.g., Internshala WFH, Indian org) and says Remote
    if _GENERIC_REMOTE_PATTERN.search(combined_loc) or _GENERIC_REMOTE_PATTERN.search(description):
        if source_country_hint.lower() == "india" or re.search(
            r"(?i)\b(india|bengaluru|bangalore|hyderabad|mumbai|delhi|pune|chennai|inr|₹)\b",
            full_text,
        ):
            return (
                RemoteEligibility.VERIFIED_INDIA,
                "Remote",
                "Remote listing from India-based organization/currency",
            )
        return (
            RemoteEligibility.UNCLEAR,
            "Remote (Country Unclear)",
            "Marked remote without explicit India/worldwide eligibility",
        )

    return (
        RemoteEligibility.UNCLEAR,
        "Unknown",
        "Remote work mode not clearly confirmed",
    )


def extract_cgpa_cutoff(text: str) -> float | None:
    """Extract an explicit CGPA cutoff (on a 10-point scale) if stated."""
    patterns = [
        re.compile(r"(?i)(?:minimum|min\.?|at\s+least|>=?)\s*(?:cgpa|gpa|cpi)\s*(?:of|:)?\s*(\d+(?:\.\d+)?)"),
        re.compile(r"(?i)(?:cgpa|gpa|cpi)\s*(?:of|:|>=?|above|more\s+than)\s*(\d+(?:\.\d+)?)"),
        re.compile(r"(?i)(\d+(?:\.\d+)?)\s*/\s*10\s*(?:cgpa|cpi)"),
    ]
    for pat in patterns:
        m = pat.search(text or "")
        if m:
            val = float(m.group(1))
            if 1.0 <= val <= 10.0:
                return val
    return None


def extract_academic_year_requirement(text: str) -> str:
    """Extract stated target academic years or student levels."""
    low = (text or "").lower()
    matches: list[str] = []
    if re.search(r"\b(2nd|second)\s*year\b", low):
        matches.append("2nd year")
    if re.search(r"\b(3rd|third|pre-?final)\s*year\b", low):
        matches.append("3rd year")
    if re.search(r"\b(4th|fourth|final)\s*year\b", low):
        matches.append("4th year")
    if re.search(r"\b(b\.?tech|b\.?e\.?|undergraduate|bachelor)\b", low) and not matches:
        matches.append("Undergraduate / B.Tech")
    if re.search(r"\b(only\s+final\s+year|2026\s+graduates?\s+only|graduating\s+in\s+2026)\b", low):
        return "Final year / 2026 graduates only"
    if re.search(r"\b(m\.?tech|masters?|phd|doctoral)\s+only\b", low):
        return "Masters/PhD only"
    return ", ".join(matches) if matches else "Not specified"


def extract_nationality_requirement(text: str) -> str:
    """Extract citizenship or nationality criteria."""
    low = (text or "").lower()
    if re.search(r"\b(indian\s+citizen|citizens?\s+of\s+india|indian\s+national)\b", low):
        return "Indian citizen required"
    if re.search(r"\b(us\s+citizen|u\.s\.\s+citizen|us\s+person)\b", low):
        return "US citizen required"
    return "Not specified"


def extract_document_requirements(text: str) -> list[str]:
    """Extract required application documents from JD."""
    low = (text or "").lower()
    docs: list[str] = []
    checks = [
        ("Bonafide certificate", r"\bbonafide\b"),
        ("NOC", r"\b(noc|no\s+objection\s+certificate)\b"),
        ("Transcripts / Grade sheets", r"\b(transcript|marksheet|grade\s*sheet)\b"),
        ("Recommendation letter (LOR)", r"\b(lor|letter\s+of\s+recommendation|recommendation\s+letter)\b"),
        ("Statement of Purpose (SOP)", r"\b(sop|statement\s+of\s+purpose)\b"),
        ("Cover letter", r"\bcover\s+letter\b"),
    ]
    for label, pattern in checks:
        if re.search(pattern, low):
            docs.append(label)
    return docs
