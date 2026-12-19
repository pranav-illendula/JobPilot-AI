"""Explainable 0-100 weighted scoring engine."""

from __future__ import annotations

from typing import Any

from app.matching.classification import classify_opportunity
from app.matching.eligibility_checker import check_eligibility
from app.matching.skill_matcher import match_skills, select_relevant_projects
from app.storage.models import (
    EligibilityStatus,
    ParsedJobDetails,
    RawJobListing,
    ScoreBreakdown,
    StipendLabel,
)


def _score_role_relevance(parsed: ParsedJobDetails, prefs: dict[str, Any]) -> float:
    """Score role relevance with strictly equal treatment across all 6 target domains."""
    target_domains = set(prefs.get("domains", {}).get("target_domains", []))
    if not target_domains:
        target_domains = {
            "Artificial Intelligence / Machine Learning",
            "Generative AI / LLMs",
            "Data Science",
            "Computer Vision",
            "Natural Language Processing",
            "AI Agents",
        }
    if parsed.technical_domain in target_domains:
        return 90.0 if "research" in parsed.opportunity_type.lower() or "intern" in parsed.opportunity_type.lower() else 80.0
    return 50.0


def _score_organization(parsed: ParsedJobDetails) -> float:
    """Objective organization/research-value score without fabricating reputation."""
    cat = (parsed.organization_category or "").lower()
    opp = (parsed.opportunity_type or "").lower()
    if cat in {"government", "academic"}:
        return 90.0
    if "research" in opp or "fellow" in opp:
        return 85.0
    if cat == "startup":
        return 75.0
    return 70.0


def _score_stipend(parsed: ParsedJobDetails) -> float:
    if parsed.stipend_label == StipendLabel.PAID:
        return 100.0
    if parsed.stipend_label == StipendLabel.NOT_DISCLOSED:
        return 60.0
    return 35.0


def _score_deadline(parsed: ParsedJobDetails) -> float:
    if not parsed.is_open:
        return 0.0
    urg = (parsed.deadline_urgency or "").lower()
    if "urgent" in urg:
        return 100.0
    if "rolling" in urg:
        return 90.0
    if parsed.date_posted:
        return 80.0
    return 70.0


class ScoringEngine:
    """Computes explainable weighted scores and match classifications."""

    def __init__(self, profile: dict[str, Any], preferences: dict[str, Any]) -> None:
        self.profile = profile
        self.preferences = preferences
        weights = preferences.get("scoring", {}).get("weights", {})
        self.w_tech = float(weights.get("technical_skill_alignment", 0.30))
        self.w_elig = float(weights.get("eligibility_match", 0.20))
        self.w_role = float(weights.get("role_relevance", 0.15))
        self.w_org = float(weights.get("organization_quality", 0.15))
        self.w_stip = float(weights.get("stipend_preference", 0.10))
        self.w_dead = float(weights.get("deadline_availability", 0.10))

        thresholds = preferences.get("scoring", {}).get("thresholds", {})
        self.strong_min = float(thresholds.get("strong_match_min", 75.0))
        self.stretch_min = float(thresholds.get("stretch_opportunity_min", 55.0))

    def score(self, raw: RawJobListing, parsed: ParsedJobDetails) -> ScoreBreakdown:
        matching_skills, missing_ess, missing_pref, tech_score = match_skills(
            parsed.essential_skills, parsed.preferred_skills, self.profile
        )
        (
            cgpa_status,
            year_status,
            nat_status,
            overall_elig,
            warnings,
            elig_score,
        ) = check_eligibility(parsed, self.profile)

        role_score = _score_role_relevance(parsed, self.preferences)
        org_score = _score_organization(parsed)
        stip_score = _score_stipend(parsed)
        dead_score = _score_deadline(parsed)

        overall = round(
            (tech_score * self.w_tech)
            + (elig_score * self.w_elig)
            + (role_score * self.w_role)
            + (org_score * self.w_org)
            + (stip_score * self.w_stip)
            + (dead_score * self.w_dead),
            2,
        )
        overall = min(100.0, max(0.0, overall))

        classification = classify_opportunity(
            overall_score=overall,
            overall_eligibility=overall_elig,
            strong_min=self.strong_min,
            stretch_min=self.stretch_min,
        )

        projects = select_relevant_projects(
            raw.title,
            parsed.technical_domain,
            parsed.essential_skills + parsed.preferred_skills,
            self.profile,
        )

        explanation = self._build_explanation(
            overall=overall,
            tech_score=tech_score,
            elig_score=elig_score,
            role_score=role_score,
            org_score=org_score,
            stip_score=stip_score,
            dead_score=dead_score,
            classification=classification.value,
            matching_skills=matching_skills,
            missing_ess=missing_ess,
            warnings=warnings,
        )

        return ScoreBreakdown(
            technical_match_score=tech_score,
            eligibility_score=elig_score,
            role_relevance_score=role_score,
            organization_score=org_score,
            stipend_score=stip_score,
            deadline_score=dead_score,
            overall_score=overall,
            classification=classification,
            matching_skills=matching_skills,
            missing_essential_skills=missing_ess,
            missing_preferred_skills=missing_pref,
            relevant_projects=projects,
            cgpa_eligibility=cgpa_status,
            academic_year_eligibility=year_status,
            nationality_eligibility=nat_status,
            overall_eligibility=overall_elig,
            eligibility_warnings=warnings,
            explanation=explanation,
        )

    @staticmethod
    def _build_explanation(
        overall: float,
        tech_score: float,
        elig_score: float,
        role_score: float,
        org_score: float,
        stip_score: float,
        dead_score: float,
        classification: str,
        matching_skills: list[str],
        missing_ess: list[str],
        warnings: list[str],
    ) -> str:
        parts = [
            f"Classification: {classification} (Score: {overall:.1f}/100).",
            f"Components -> Tech: {tech_score:.0f}, Eligibility: {elig_score:.0f}, "
            f"Role: {role_score:.0f}, Org: {org_score:.0f}, Stipend: {stip_score:.0f}, Deadline: {dead_score:.0f}.",
        ]
        if matching_skills:
            parts.append(f"Matched skills: {', '.join(matching_skills[:8])}.")
        if missing_ess:
            parts.append(f"Missing essential skills: {', '.join(missing_ess[:6])}.")
        if warnings:
            parts.append(f"Flags: {'; '.join(warnings)}.")
        return " ".join(parts)
