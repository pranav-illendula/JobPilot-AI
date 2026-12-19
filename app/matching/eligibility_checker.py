"""Candidate eligibility verification against JD constraints."""

from __future__ import annotations

from typing import Any

from app.storage.models import (
    EligibilityStatus,
    ParsedJobDetails,
    RemoteEligibility,
)


def check_eligibility(
    parsed: ParsedJobDetails, profile: dict[str, Any]
) -> tuple[
    EligibilityStatus,
    EligibilityStatus,
    EligibilityStatus,
    EligibilityStatus,
    list[str],
    float,
]:
    """Evaluate CGPA, academic year, nationality, and remote eligibility.

    Returns:
      (cgpa_status, year_status, nationality_status, overall_status, warnings, eligibility_score)
    """
    edu = profile.get("education", {})
    candidate_cgpa = float(edu.get("cgpa", 7.6))
    warnings: list[str] = []

    # 1. CGPA evaluation
    if parsed.cgpa_cutoff is None:
        cgpa_status = EligibilityStatus.ELIGIBLE
    elif candidate_cgpa >= parsed.cgpa_cutoff:
        cgpa_status = EligibilityStatus.ELIGIBLE
    else:
        cgpa_status = EligibilityStatus.NOT_ELIGIBLE
        warnings.append(
            f"CGPA cutoff {parsed.cgpa_cutoff}/10 exceeds candidate CGPA {candidate_cgpa}/10"
        )

    # 2. Academic year evaluation (Candidate: 3rd year B.Tech, graduating May 2028)
    yr_req = (parsed.required_academic_year or "").lower()
    if any(tok in yr_req for tok in ("final year", "2026 graduates only", "masters/phd only", "phd only")):
        year_status = EligibilityStatus.NOT_ELIGIBLE
        warnings.append(f"Academic year mismatch: '{parsed.required_academic_year}' vs 3rd-year B.Tech (2028)")
    elif any(tok in yr_req for tok in ("3rd year", "undergraduate", "b.tech", "2nd year", "4th year", "not specified")):
        year_status = EligibilityStatus.ELIGIBLE
    else:
        year_status = EligibilityStatus.UNCLEAR

    # 3. Nationality evaluation (Candidate: Indian citizen)
    nat_req = (parsed.nationality_requirement or "").lower()
    if "us citizen" in nat_req or "eu citizen" in nat_req:
        nat_status = EligibilityStatus.NOT_ELIGIBLE
        warnings.append(f"Nationality restriction: {parsed.nationality_requirement}")
    else:
        nat_status = EligibilityStatus.ELIGIBLE

    # 4. Remote eligibility check
    if parsed.remote_eligibility == RemoteEligibility.INELIGIBLE:
        warnings.append(f"Work mode/location ineligible: {parsed.remote_evidence}")

    # 5. Document check (Bonafide, Transcripts, NOC already available; flag extra docs)
    available_lower = " ".join(profile.get("documents_available", [])).lower()
    extra_docs = [
        d for d in parsed.document_requirements
        if not any(tok in available_lower for tok in d.lower().split()[:1])
    ]
    if extra_docs:
        warnings.append(f"Additional documents requested: {', '.join(extra_docs)}")

    # Combine into overall eligibility status
    if (
        cgpa_status == EligibilityStatus.NOT_ELIGIBLE
        or year_status == EligibilityStatus.NOT_ELIGIBLE
        or nat_status == EligibilityStatus.NOT_ELIGIBLE
        or parsed.remote_eligibility == RemoteEligibility.INELIGIBLE
    ):
        overall = EligibilityStatus.NOT_ELIGIBLE
        score = 0.0
    elif (
        parsed.remote_eligibility == RemoteEligibility.UNCLEAR
        or year_status == EligibilityStatus.UNCLEAR
    ):
        overall = EligibilityStatus.UNCLEAR
        score = 65.0
    else:
        overall = EligibilityStatus.ELIGIBLE
        score = 100.0

    return cgpa_status, year_status, nat_status, overall, warnings, score
