"""Match classification rules enforcing eligibility precedence."""

from __future__ import annotations

from app.storage.models import EligibilityStatus, MatchClassification


def classify_opportunity(
    overall_score: float,
    overall_eligibility: EligibilityStatus,
    strong_min: float = 75.0,
    stretch_min: float = 55.0,
) -> MatchClassification:
    """Classify opportunity; explicit eligibility failure overrides technical score."""
    if overall_eligibility == EligibilityStatus.NOT_ELIGIBLE:
        return MatchClassification.INELIGIBLE
    if overall_score >= strong_min:
        return MatchClassification.STRONG_MATCH
    if overall_score >= stretch_min:
        return MatchClassification.STRETCH_OPPORTUNITY
    return MatchClassification.LOW_MATCH
