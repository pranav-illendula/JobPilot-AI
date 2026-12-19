"""Hybrid AI matching engine combining hard eligibility, weighted scoring, and embeddings (R5)."""

from __future__ import annotations

import math
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.ai.embeddings import EmbeddingProvider, get_embedding_provider
from app.core.constants import MATCH_WEIGHTS
from app.db.base import utc_now
from app.db.models import (
    CandidateProfile,
    CandidateSkill,
    Company,
    Education,
    Experience,
    JobListing,
    JobSkill,
    MatchResult,
    Preference,
)
from app.matching.skill_matcher import _SKILL_ALIASES as _LEGACY_SKILL_ALIASES
from app.schemas.matching import (
    ComponentScoresOut,
    EligibilityAssessmentOut,
    MatchResultOut,
)
from app.services.eligibility_service import (
    _canonical_country,
    _degree_rank,
    _extract_required_experience_years,
    _normalize_gpa_to_10,
    evaluate_hard_eligibility,
)

# Assert invariant: exact 100% weight sum across all 8 dimensions
assert math.isclose(sum(MATCH_WEIGHTS.values()), 1.0, rel_tol=1e-9, abs_tol=1e-9)

_EXTENDED_SKILL_ALIASES: dict[str, set[str]] = {
    **{k: set(v) for k, v in _LEGACY_SKILL_ALIASES.items()},
    "python": {"python", "python3", "py"},
    "javascript": {"javascript", "js", "ecmascript"},
    "typescript": {"typescript", "ts"},
    "react": {"react", "reactjs", "react.js"},
    "next.js": {"nextjs", "next.js", "next"},
    "node.js": {"nodejs", "node.js", "node"},
    "postgresql": {"postgres", "postgresql", "psql"},
    "mongodb": {"mongo", "mongodb"},
    "kubernetes": {"k8s", "kubernetes"},
    "docker": {"docker", "containers", "containerization"},
    "scikit-learn": {"sklearn", "scikit-learn", "scikit learn"},
    "pytorch": {"pytorch", "torch"},
    "fastapi": {"fastapi"},
    "aws": {"aws", "amazon web services"},
    "gcp": {"gcp", "google cloud", "google cloud platform"},
    "azure": {"azure", "microsoft azure"},
    "ci/cd": {"ci/cd", "cicd", "github actions", "gitlab ci"},
    "sql": {"sql", "t-sql", "pl/sql"},
    "git": {"git", "github", "gitlab"},
}

_PROFICIENCY_MULTIPLIER: dict[str, float] = {
    "Expert": 1.05,
    "Advanced": 1.0,
    "Intermediate": 0.90,
    "Beginner": 0.75,
}

# Static deterministic FX rates to USD for multi-currency compensation normalization
_FX_TO_USD: dict[str, float] = {
    "USD": 1.0,
    "$": 1.0,
    "INR": 1.0 / 83.5,
    "₹": 1.0 / 83.5,
    "RS": 1.0 / 83.5,
    "EUR": 1.08,
    "€": 1.08,
    "GBP": 1.27,
    "£": 1.27,
    "CAD": 0.73,
    "AUD": 0.65,
    "SGD": 0.74,
}

_LEVEL_ORDER: dict[str, int] = {
    "Entry-level/Fresher": 1,
    "Entry-level": 1,
    "Fresher": 1,
    "Junior": 2,
    "Mid-level": 3,
    "Senior": 4,
    "Lead/Principal": 5,
}

_DOMAIN_SYNONYMS: dict[str, tuple[str, ...]] = {
    "Software Development/SDE": ("software", "sde", "software engineer", "software development"),
    "Frontend": ("frontend", "front-end", "ui", "react", "next.js", "web ui"),
    "Backend": ("backend", "back-end", "api", "fastapi", "django", "microservices", "server"),
    "Full Stack": ("full stack", "fullstack", "full-stack"),
    "Mobile": ("mobile", "android", "ios", "flutter", "react native", "kotlin", "swift"),
    "AI/ML": ("ai/ml", "machine learning", "deep learning", "artificial intelligence", "ml", "pytorch", "tensorflow", "computer vision", "nlp"),
    "GenAI/LLM/AI Agents": ("genai", "generative ai", "llm", "large language model", "rag", "ai agent", "langchain", "langgraph"),
    "Data Science": ("data science", "data scientist", "analytics", "statistics", "predictive"),
    "Data Engineering": ("data engineering", "data engineer", "etl", "spark", "airflow", "warehouse", "pipeline"),
    "Cloud/DevOps/SRE": ("cloud", "devops", "sre", "kubernetes", "terraform", "docker", "aws", "gcp"),
    "Cybersecurity": ("cybersecurity", "security", "infosec", "pentest", "appsec", "soc"),
    "Blockchain/Web3": ("blockchain", "web3", "solidity", "smart contract", "ethereum"),
    "Embedded Systems/IoT": ("embedded", "iot", "firmware", "rtos", "microcontroller"),
    "Game Development": ("game dev", "game development", "unity", "unreal"),
    "QA/Automation Testing": ("qa", "quality assurance", "testing", "automation", "selenium", "playwright", "pytest"),
    "Research/R&D": ("research", "r&d", "scientist", "publications", "fellowship"),
}


def classify_match_band(score: float) -> str:
    """Exact R5 classification bands: Excellent (85-100), Strong (75-84.99), Stretch (55-74.99), Low (<55)."""
    if score >= 85.0:
        return "Excellent"
    if score >= 75.0:
        return "Strong"
    if score >= 55.0:
        return "Stretch"
    return "Low"


def _build_skill_index(
    candidate_skills: list[CandidateSkill],
) -> dict[str, tuple[str, str]]:
    """Map normalized skill name/alias -> `(canonical_name, proficiency)`."""
    index: dict[str, tuple[str, str]] = {}
    for cs in candidate_skills:
        if not cs.skill:
            continue
        canon = cs.skill.name.strip()
        prof = cs.proficiency or "Intermediate"
        norm = canon.lower()
        index[norm] = (canon, prof)
        for alias_key, alias_set in _EXTENDED_SKILL_ALIASES.items():
            if norm == alias_key or norm in alias_set:
                index[alias_key] = (canon, prof)
                for a in alias_set:
                    index.setdefault(a, (canon, prof))
    return index


def _score_technical_skills(
    candidate_skills: list[CandidateSkill],
    experience_rows: list[Experience],
    profile: CandidateProfile | None,
    job: JobListing,
    job_skills: list[JobSkill],
    embedder: EmbeddingProvider,
) -> tuple[float, float, list[str], list[str], list[str]]:
    """Compute technical skills score (0-100) + semantic similarity (0-100) + skill lists."""
    skill_index = _build_skill_index(candidate_skills)
    required_skills: list[str] = []
    preferred_skills: list[str] = []
    for js in job_skills:
        if not js.skill:
            continue
        name = js.skill.name.strip()
        if js.requirement_type == "preferred":
            if name not in preferred_skills:
                preferred_skills.append(name)
        else:
            if name not in required_skills:
                required_skills.append(name)

    def _lookup(jd_skill: str) -> tuple[str, str] | None:
        norm = jd_skill.strip().lower()
        if norm in skill_index:
            return skill_index[norm]
        for alias_key, pair in skill_index.items():
            if len(alias_key) >= 3 and (alias_key == norm or f" {alias_key} " in f" {norm} "):
                return pair
        return None

    matching: list[str] = []
    missing_req: list[str] = []
    missing_pref: list[str] = []

    earned_weight = 0.0
    total_weight = 0.0

    for s in required_skills:
        total_weight += 2.0
        hit = _lookup(s)
        if hit is not None:
            canon, prof = hit
            mult = _PROFICIENCY_MULTIPLIER.get(prof, 0.90)
            earned_weight += min(2.0, 2.0 * mult)
            if canon not in matching:
                matching.append(canon)
        else:
            if s not in missing_req:
                missing_req.append(s)

    for s in preferred_skills:
        total_weight += 1.0
        hit = _lookup(s)
        if hit is not None:
            canon, prof = hit
            mult = _PROFICIENCY_MULTIPLIER.get(prof, 0.90)
            earned_weight += min(1.0, 1.0 * mult)
            if canon not in matching:
                matching.append(canon)
        else:
            if s not in missing_pref:
                missing_pref.append(s)

    if total_weight > 0:
        deterministic_score = min(100.0, (earned_weight / total_weight) * 100.0)
    else:
        deterministic_score = 65.0 if candidate_skills else 40.0

    # Semantic similarity between candidate skills/projects and JD skills/title/description
    cand_skill_text = " ".join(cs.skill.name for cs in candidate_skills if cs.skill)
    exp_text = " ".join(
        f"{ex.title} {' '.join(ex.tech_stack_json or [])} {ex.description[:250]}"
        for ex in experience_rows
    )
    cand_text = " ".join(
        p for p in [profile.headline if profile else "", cand_skill_text, exp_text] if p and p.strip()
    )
    jd_skill_text = " ".join(required_skills + preferred_skills)
    job_text = f"{job.title} {job.technical_domain} {jd_skill_text} {job.description[:1200]}".strip()

    sim = embedder.cosine_similarity(cand_text, job_text)
    semantic_pct = round(min(100.0, max(0.0, sim * 100.0)), 2)

    # Blend 70% exact/alias proficiency-weighted match + 30% semantic similarity
    blended = (0.70 * deterministic_score) + (0.30 * max(semantic_pct, deterministic_score * 0.65))
    return (
        round(min(100.0, max(0.0, blended)), 2),
        semantic_pct,
        matching,
        missing_req,
        missing_pref,
    )


def _score_domain_relevance(
    profile: CandidateProfile | None,
    job: JobListing,
    embedder: EmbeddingProvider,
) -> float:
    primary = list(profile.primary_domains_json or []) if profile else []
    secondary = list(profile.secondary_domains_json or []) if profile else []
    custom = list(profile.custom_domains_json or []) if profile else []

    job_dom = (job.technical_domain or "").strip()
    job_dom_low = job_dom.lower()
    job_context = f"{job.title} {job_dom} {job.description[:600]}".lower()

    def _matches_domain(dom: str) -> bool:
        d_low = dom.strip().lower()
        if not d_low or d_low == "other":
            return False
        if job_dom_low and job_dom_low != "unavailable" and (d_low == job_dom_low or d_low in job_dom_low or job_dom_low in d_low):
            return True
        syns = _DOMAIN_SYNONYMS.get(dom, ())
        return any(s in job_context for s in syns)

    if any(_matches_domain(d) for d in primary):
        return 100.0
    if any(_matches_domain(d) for d in secondary):
        return 80.0
    if any(c.strip().lower() in job_context for c in custom if c and c.strip()):
        return 75.0

    # Semantic adjacency fallback
    all_dom_text = " ".join(primary + secondary + custom)
    sim = embedder.cosine_similarity(all_dom_text, f"{job.title} {job.technical_domain} {job.description[:500]}")
    if sim >= 0.25:
        return round(min(75.0, 50.0 + (sim - 0.25) * 40.0), 2)
    return round(20.0 + min(15.0, sim * 60.0), 2)


def _score_experience_eligibility(
    profile: CandidateProfile | None,
    job: JobListing,
    elig_result: dict[str, Any],
) -> float:
    if elig_result["checks"].get("experience") == "failed":
        return 15.0

    actual_years = 0.0
    pref_level = "No preference"
    if profile:
        actual_years = float(profile.experience_years) + (float(profile.experience_months) / 12.0)
        pref_level = profile.preferred_opportunity_level or "No preference"

    req_years = _extract_required_experience_years(job)
    if req_years is not None and actual_years < req_years:
        # Needs review small gap
        return 65.0

    job_level = (job.experience_level or "Unavailable").strip()
    if pref_level != "No preference" and job_level != "Unavailable":
        cand_lvl = _LEVEL_ORDER.get(pref_level, 2)
        job_lvl = _LEVEL_ORDER.get(job_level, 2)
        diff = abs(cand_lvl - job_lvl)
        if diff == 0:
            return 100.0
        if diff == 1:
            return 85.0
        return 65.0

    return 95.0 if elig_result["checks"].get("experience") == "passed" else 70.0


def _score_location_work_mode(
    profile: CandidateProfile | None,
    preference: Preference | None,
    job: JobListing,
    elig_result: dict[str, Any],
) -> float:
    if (
        elig_result["checks"].get("location_work_mode") == "failed"
        or elig_result["checks"].get("work_authorization") == "failed"
    ):
        return 10.0

    cand_modes = {m.strip() for m in (preference.work_modes_json if preference else []) if m}
    job_mode = (job.work_mode or "Unavailable").strip()
    job_scope = (job.remote_scope or "Unavailable").strip()

    if job_mode == "Unavailable":
        return 60.0

    mode_match = "All" in cand_modes or not cand_modes or job_mode in cand_modes
    if not mode_match:
        return 45.0

    if job_mode == "Remote":
        if job_scope == "anywhere":
            return 100.0
        return 90.0 if elig_result["checks"].get("location_work_mode") == "passed" else 65.0

    # On-site or Hybrid
    pref_cities = {c.strip().lower() for c in (preference.preferred_cities_json if preference else []) if c and c.strip()}
    pref_countries = {
        _canonical_country(c)
        for c in (preference.preferred_countries_json if preference else [])
        if _canonical_country(c)
    }
    job_loc_low = (job.location or "").lower()
    job_country = _canonical_country(job.country or job.location or "")

    if pref_cities and any(city in job_loc_low for city in pref_cities):
        return 100.0
    if pref_countries and job_country and job_country in pref_countries:
        return 85.0
    if elig_result["checks"].get("location_work_mode") == "review":
        return 60.0
    return 80.0


def _to_usd(amount: float, currency: str) -> float:
    cur = (currency or "USD").strip().upper()
    rate = _FX_TO_USD.get(cur, 1.0)
    return amount * rate


def _normalize_to_annual_usd(amount: float, currency: str, unit: str) -> float:
    usd = _to_usd(amount, currency)
    u = (unit or "annual").strip().lower()
    if u == "hourly":
        return usd * 2080.0
    if u in {"monthly", "monthly_stipend"}:
        return usd * 12.0
    if u == "project":
        return usd * 12.0
    return usd


def _infer_job_unit(job: JobListing) -> str:
    txt = f"{job.compensation_text} {job.opportunity_type}".lower()
    if "/hr" in txt or "per hour" in txt or "hourly" in txt:
        return "hourly"
    if "/mo" in txt or "per month" in txt or "monthly" in txt or "stipend" in txt or "internship" in (job.opportunity_type or "").lower():
        return "monthly_stipend"
    return "annual"


def _resolve_candidate_comp_tier(
    preference: Preference | None,
    opportunity_type: str,
) -> tuple[float | None, float | None, str, str, bool]:
    if preference is None:
        return None, None, "USD", "annual", True

    by_type = preference.compensation_by_type_json or {}
    tier = None
    if isinstance(by_type, dict):
        if opportunity_type in by_type and isinstance(by_type[opportunity_type], dict):
            tier = by_type[opportunity_type]
        else:
            for k, v in by_type.items():
                if k.lower() == (opportunity_type or "").lower() and isinstance(v, dict):
                    tier = v
                    break

    if tier is not None:
        return (
            tier.get("min_amount"),
            tier.get("preferred_amount"),
            str(tier.get("currency") or preference.compensation_currency or "USD"),
            str(tier.get("unit") or preference.compensation_unit or "annual"),
            bool(tier.get("negotiable", preference.compensation_negotiable)),
        )

    return (
        preference.compensation_min,
        preference.compensation_preferred,
        preference.compensation_currency or "USD",
        preference.compensation_unit or "annual",
        bool(preference.compensation_negotiable),
    )


def _score_compensation(
    preference: Preference | None,
    job: JobListing,
) -> tuple[float, list[str]]:
    concerns: list[str] = []
    flags = set(preference.additional_flags_json if preference else [])
    comp_text = (job.compensation_text or "Unavailable").strip()
    comp_low = comp_text.lower()

    is_explicit_unpaid = bool(
        re.search(r"\b(unpaid|no\s+stipend|without\s+stipend|voluntary)\b", comp_low)
    )
    if is_explicit_unpaid:
        if "Paid only" in flags:
            concerns.append("Job is explicitly unpaid, conflicting with candidate's 'Paid only' preference.")
            return 0.0, concerns
        return 45.0, concerns

    job_min = job.compensation_min_normalized
    job_max = job.compensation_max_normalized
    if job_min is None and job_max is None:
        if comp_low in {"unavailable", "not disclosed", "stipend not disclosed", ""}:
            return 60.0, concerns
        # Try parsing numeric amount from compensation_text
        nums = [float(n.replace(",", "")) for n in re.findall(r"\d+(?:,\d+)*(?:\.\d+)?", comp_text)]
        if not nums:
            return 60.0, concerns
        job_min = nums[0]
        job_max = nums[-1]

    job_val = job_max if job_max is not None else float(job_min or 0.0)
    job_currency = (
        job.currency
        if job.currency and job.currency.lower() != "unavailable"
        else ("INR" if ("₹" in comp_text or "inr" in comp_low) else "USD")
    )
    job_unit = _infer_job_unit(job)
    job_annual_usd = _normalize_to_annual_usd(job_val, job_currency, job_unit)

    cand_min, cand_pref, cand_curr, cand_unit, negotiable = _resolve_candidate_comp_tier(
        preference, job.opportunity_type
    )
    if cand_min is None and cand_pref is None:
        return 80.0, concerns

    cand_min_usd = (
        _normalize_to_annual_usd(float(cand_min), cand_curr, cand_unit)
        if cand_min is not None
        else None
    )
    cand_pref_usd = (
        _normalize_to_annual_usd(float(cand_pref), cand_curr, cand_unit)
        if cand_pref is not None
        else cand_min_usd
    )

    if cand_pref_usd is not None and job_annual_usd >= cand_pref_usd * 0.99:
        return 100.0, concerns
    if cand_min_usd is not None and job_annual_usd >= cand_min_usd * 0.99:
        return 80.0, concerns

    concerns.append(
        f"Compensation ({comp_text}) appears below candidate's expected minimum ({cand_min or cand_pref} {cand_curr}/{cand_unit})."
    )
    return (50.0 if negotiable else 30.0), concerns


def _score_education(
    education_rows: list[Education],
    job: JobListing,
    elig_result: dict[str, Any],
) -> float:
    if elig_result["checks"].get("education") == "failed":
        return 0.0

    edu_req = (job.education_requirement or "").strip()
    if (not edu_req or edu_req.lower() == "unavailable") and job.cgpa_cutoff is None:
        return 100.0

    primary_edu = next(
        (e for e in education_rows if e.is_primary),
        education_rows[0] if education_rows else None,
    )
    if primary_edu is None:
        return 60.0

    if job.cgpa_cutoff is not None and primary_edu.gpa_or_percentage is None:
        return 70.0

    req_rank = _degree_rank(edu_req)
    cand_rank = _degree_rank(f"{primary_edu.highest_qualification} {primary_edu.degree}")
    if req_rank > 0 and cand_rank > 0 and cand_rank < req_rank:
        return 40.0
    if job.cgpa_cutoff is not None and primary_edu.gpa_or_percentage is not None:
        gpa_10 = _normalize_gpa_to_10(primary_edu.gpa_or_percentage, primary_edu.gpa_scale)
        if gpa_10 is not None and gpa_10 >= job.cgpa_cutoff:
            return 100.0
    return 100.0


def _score_availability_duration(
    profile: CandidateProfile | None,
    preference: Preference | None,
    job: JobListing,
) -> float:
    score = 80.0
    opp_type = (job.opportunity_type or "").lower()
    if ("intern" in opp_type or "apprenticeship" in opp_type) and preference is not None:
        pref_durs = list(preference.internship_durations_json or [])
        if pref_durs and "Flexible" not in pref_durs and job.duration_months is not None:
            m = float(job.duration_months)
            matched_dur = False
            for d in pref_durs:
                if d == "1 month" and m <= 1.5:
                    matched_dur = True
                elif "2" in d and "3" in d and 1.5 <= m <= 3.5:
                    matched_dur = True
                elif "4" in d and "6" in d and 3.5 <= m <= 6.5:
                    matched_dur = True
                elif "6" in d and "12" in d and 6.0 <= m <= 12.0:
                    matched_dur = True
                elif ">12" in d and m > 12.0:
                    matched_dur = True
            score = 100.0 if matched_dur else 55.0
        elif pref_durs:
            score = 85.0

    avail = (profile.availability if profile else "").lower()
    if avail == "immediately":
        score = min(100.0, score + 10.0)
    elif "2" in avail and "3" in avail:
        score = max(50.0, score - 10.0)

    if job.application_deadline is not None:
        days_left = (job.application_deadline.date() - utc_now().date()).days
        if days_left < 0:
            score = min(score, 20.0)
        elif days_left <= 7:
            score = min(100.0, score + 5.0)
    return round(score, 2)


def _score_organization(
    preference: Preference | None,
    company: Company | None,
) -> float:
    prefs = list(preference.organization_preferences_json if preference else [])
    if not prefs or "No preference" in prefs:
        return 85.0
    org_type = (company.organization_type if company else "Unavailable").strip()
    if not org_type or org_type == "Unavailable":
        return 70.0
    org_low = org_type.lower()
    for p in prefs:
        p_low = p.lower()
        if p_low == org_low or p_low.rstrip("s") in org_low or org_low.rstrip("s") in p_low:
            return 100.0
    return 45.0


def _compute_fresher_suitability(
    profile: CandidateProfile | None,
    job: JobListing,
    elig_result: dict[str, Any],
) -> str:
    if not elig_result["passed"]:
        return "Not suitable — hard eligibility requirements are not met."
    actual_years = (
        float(profile.experience_years) + (float(profile.experience_months) / 12.0)
        if profile
        else 0.0
    )
    opp_low = (job.opportunity_type or "").lower()
    lvl_low = (job.experience_level or "").lower()
    req_years = _extract_required_experience_years(job)

    if "intern" in opp_low or "apprentice" in opp_low or "graduate" in opp_low:
        return "High — early-career / student-friendly opportunity."
    if "entry" in lvl_low or "fresher" in lvl_low or (req_years is not None and req_years <= 1.0):
        return "High — suitable for freshers and entry-level candidates."
    if "junior" in lvl_low or (req_years is not None and req_years <= 2.0):
        return (
            "Moderate — junior-level role; strong projects can bridge minor experience gaps."
            if actual_years < 1.0
            else "High — well aligned with candidate experience."
        )
    if req_years is None and lvl_low == "unavailable":
        return "Moderate — experience expectations not explicitly specified."
    return "Low — geared toward experienced professionals."


def _build_recommended_preparation(
    missing_req: list[str],
    missing_pref: list[str],
    elig_result: dict[str, Any],
    job: JobListing,
) -> list[str]:
    prep: list[str] = []
    if missing_req:
        prep.append(f"Prioritize core required skills: {', '.join(missing_req[:5])}.")
    if missing_pref:
        prep.append(f"Optional bonus skills to review: {', '.join(missing_pref[:4])}.")
    if not elig_result["passed"]:
        prep.append("Address or verify eligibility restrictions before investing time in applying.")
    if not prep:
        prep.append(
            f"Tailor your resume highlights to {job.title} and prepare concise STAR examples for your projects."
        )
    return prep


def _build_match_explanation(
    overall_score: float,
    match_band: str,
    elig_result: dict[str, Any],
    matching_skills: list[str],
    missing_req: list[str],
    missing_pref: list[str],
    components: dict[str, float],
) -> str:
    parts = [
        f"Overall match: {overall_score:.1f}% ({match_band}).",
        f"Eligibility: {elig_result['status']}.",
        (
            "Breakdown -> "
            f"Skills {components['technical_skills']:.0f}, "
            f"Domain {components['domain_relevance']:.0f}, "
            f"Experience {components['experience_eligibility']:.0f}, "
            f"Location {components['location_work_mode']:.0f}, "
            f"Compensation {components['compensation']:.0f}."
        ),
    ]
    if matching_skills:
        parts.append(f"Matched skills: {', '.join(matching_skills[:8])}.")
    if missing_req:
        parts.append(f"Missing required skills: {', '.join(missing_req[:6])}.")
    elif missing_pref:
        parts.append(f"Missing preferred (non-blocking) skills: {', '.join(missing_pref[:6])}.")
    if elig_result["failures"]:
        parts.append(f"Eligibility blockers: {'; '.join(elig_result['failures'])}.")
    return " ".join(parts)


def compute_match_for_job(
    db: Session,
    user_id: str,
    job: JobListing,
    profile: CandidateProfile | None,
    preference: Preference | None,
    candidate_skills: list[CandidateSkill],
    education_rows: list[Education],
    experience_rows: list[Experience],
    embedder: EmbeddingProvider | None = None,
) -> MatchResult:
    """Compute and persist (upsert) a MatchResult for `(user_id, job.id)`."""
    emb = embedder or get_embedding_provider()
    job_skills = list(
        db.scalars(
            select(JobSkill)
            .options(joinedload(JobSkill.skill))
            .where(JobSkill.job_id == job.id)
        ).all()
    )
    company = job.company or db.scalar(select(Company).where(Company.id == job.company_id))

    elig_result = evaluate_hard_eligibility(profile, preference, education_rows, job)

    skills_score, semantic_sim, matching_skills, missing_req, missing_pref = _score_technical_skills(
        candidate_skills, experience_rows, profile, job, job_skills, emb
    )
    domain_score = _score_domain_relevance(profile, job, emb)
    exp_score = _score_experience_eligibility(profile, job, elig_result)
    loc_score = _score_location_work_mode(profile, preference, job, elig_result)
    comp_score, comp_concerns = _score_compensation(preference, job)
    edu_score = _score_education(education_rows, job, elig_result)
    avail_score = _score_availability_duration(profile, preference, job)
    org_score = _score_organization(preference, company)

    components = {
        "technical_skills": skills_score,
        "domain_relevance": domain_score,
        "experience_eligibility": exp_score,
        "location_work_mode": loc_score,
        "compensation": comp_score,
        "education": edu_score,
        "availability_duration": avail_score,
        "organization_preferences": org_score,
    }

    overall_score = round(
        sum(components[key] * weight for key, weight in MATCH_WEIGHTS.items()),
        2,
    )
    overall_score = min(100.0, max(0.0, overall_score))
    band = classify_match_band(overall_score)

    potential_concerns = list(elig_result["failures"]) + list(elig_result["warnings"]) + comp_concerns
    if not job.is_verified:
        potential_concerns.append("Listing URL is not yet verified; confirm posting on official career site.")
    if missing_req:
        potential_concerns.append(f"Missing required skills: {', '.join(missing_req[:5])}.")
    # Deduplicate concerns preserving order
    potential_concerns = list(dict.fromkeys(potential_concerns))

    fresher_suitability = _compute_fresher_suitability(profile, job, elig_result)
    recommended_prep = _build_recommended_preparation(missing_req, missing_pref, elig_result, job)
    explanation = _build_match_explanation(
        overall_score,
        band,
        elig_result,
        matching_skills,
        missing_req,
        missing_pref,
        components,
    )

    existing = db.scalar(
        select(MatchResult).where(MatchResult.user_id == user_id, MatchResult.job_id == job.id)
    )
    now = utc_now()
    if existing is None:
        mr = MatchResult(
            user_id=user_id,
            job_id=job.id,
            overall_score=overall_score,
            match_band=band,
            skills_score=skills_score,
            domain_score=domain_score,
            experience_eligibility_score=exp_score,
            location_work_mode_score=loc_score,
            compensation_score=comp_score,
            education_score=edu_score,
            availability_duration_score=avail_score,
            organization_score=org_score,
            semantic_similarity_score=semantic_sim,
            hard_eligibility_passed=bool(elig_result["passed"]),
            eligibility_status=elig_result["status"],
            eligibility_assessment_json=elig_result,
            match_explanation=explanation,
            matching_skills_json=matching_skills,
            missing_required_skills_json=missing_req,
            missing_preferred_skills_json=missing_pref,
            fresher_suitability=fresher_suitability,
            potential_concerns_json=potential_concerns,
            recommended_preparation_json=recommended_prep,
            computed_at=now,
        )
        db.add(mr)
        return mr

    existing.overall_score = overall_score
    existing.match_band = band
    existing.skills_score = skills_score
    existing.domain_score = domain_score
    existing.experience_eligibility_score = exp_score
    existing.location_work_mode_score = loc_score
    existing.compensation_score = comp_score
    existing.education_score = edu_score
    existing.availability_duration_score = avail_score
    existing.organization_score = org_score
    existing.semantic_similarity_score = semantic_sim
    existing.hard_eligibility_passed = bool(elig_result["passed"])
    existing.eligibility_status = elig_result["status"]
    existing.eligibility_assessment_json = elig_result
    existing.match_explanation = explanation
    existing.matching_skills_json = matching_skills
    existing.missing_required_skills_json = missing_req
    existing.missing_preferred_skills_json = missing_pref
    existing.fresher_suitability = fresher_suitability
    existing.potential_concerns_json = potential_concerns
    existing.recommended_preparation_json = recommended_prep
    existing.computed_at = now
    return existing


def _load_user_context(
    db: Session, user_id: str
) -> tuple[
    CandidateProfile | None,
    Preference | None,
    list[CandidateSkill],
    list[Education],
    list[Experience],
]:
    profile = db.scalar(select(CandidateProfile).where(CandidateProfile.user_id == user_id))
    preference = db.scalar(select(Preference).where(Preference.user_id == user_id))
    candidate_skills = list(
        db.scalars(
            select(CandidateSkill)
            .options(joinedload(CandidateSkill.skill))
            .where(CandidateSkill.user_id == user_id)
        ).all()
    )
    education_rows = list(db.scalars(select(Education).where(Education.user_id == user_id)).all())
    experience_rows = list(db.scalars(select(Experience).where(Experience.user_id == user_id)).all())
    return profile, preference, candidate_skills, education_rows, experience_rows


def recompute_matches_for_user(db: Session, user_id: str) -> list[MatchResult]:
    """Recompute match scores for all Active jobs for `user_id`."""
    profile, preference, c_skills, edu_rows, exp_rows = _load_user_context(db, user_id)
    active_jobs = list(
        db.scalars(
            select(JobListing)
            .options(joinedload(JobListing.company))
            .where(JobListing.listing_status == "Active")
        ).all()
    )
    embedder = get_embedding_provider()
    results: list[MatchResult] = []
    for job in active_jobs:
        mr = compute_match_for_job(
            db, user_id, job, profile, preference, c_skills, edu_rows, exp_rows, embedder
        )
        results.append(mr)
    db.commit()
    for mr in results:
        db.refresh(mr)
    return results


def ensure_matches_for_user(db: Session, user_id: str) -> list[MatchResult]:
    """Lazily compute missing MatchResult rows for any Active job not yet scored for `user_id`."""
    existing_job_ids = set(
        db.scalars(select(MatchResult.job_id).where(MatchResult.user_id == user_id)).all()
    )
    stmt = (
        select(JobListing)
        .options(joinedload(JobListing.company))
        .where(JobListing.listing_status == "Active")
    )
    if existing_job_ids:
        stmt = stmt.where(~JobListing.id.in_(existing_job_ids))
    missing_jobs = list(db.scalars(stmt).all())
    if missing_jobs:
        profile, preference, c_skills, edu_rows, exp_rows = _load_user_context(db, user_id)
        embedder = get_embedding_provider()
        for job in missing_jobs:
            compute_match_for_job(
                db, user_id, job, profile, preference, c_skills, edu_rows, exp_rows, embedder
            )
        db.commit()

    return list(
        db.scalars(
            select(MatchResult)
            .where(MatchResult.user_id == user_id)
            .order_by(MatchResult.overall_score.desc())
        ).all()
    )


def score_job_for_user(db: Session, user_id: str, job: JobListing) -> MatchResult:
    """Compute/refresh MatchResult for a single `(user_id, job)` pair."""
    profile, preference, c_skills, edu_rows, exp_rows = _load_user_context(db, user_id)
    mr = compute_match_for_job(db, user_id, job, profile, preference, c_skills, edu_rows, exp_rows)
    db.commit()
    db.refresh(mr)
    return mr


def match_result_to_schema(mr: MatchResult, job: JobListing) -> MatchResultOut:
    """Serialize MatchResult + JobListing into the locked 8-field MatchResultOut contract."""
    req_missing = list(mr.missing_required_skills_json or [])
    pref_missing = list(mr.missing_preferred_skills_json or [])
    combined_missing = list(dict.fromkeys(req_missing + pref_missing))
    elig_raw = dict(mr.eligibility_assessment_json or {})
    elig_out = EligibilityAssessmentOut(
        passed=bool(elig_raw.get("passed", mr.hard_eligibility_passed)),
        status=str(elig_raw.get("status", mr.eligibility_status)),
        failures=list(elig_raw.get("failures", [])),
        warnings=list(elig_raw.get("warnings", [])),
        checks=dict(elig_raw.get("checks", {})),
    )
    return MatchResultOut(
        id=mr.id,
        job_id=mr.job_id,
        external_job_id=job.external_job_id,
        job_title=job.title,
        company_name=job.company_name,
        overall_score=mr.overall_score,
        match_band=mr.match_band,
        component_scores=ComponentScoresOut(
            technical_skills=mr.skills_score,
            domain_relevance=mr.domain_score,
            experience_eligibility=mr.experience_eligibility_score,
            location_work_mode=mr.location_work_mode_score,
            compensation=mr.compensation_score,
            education=mr.education_score,
            availability_duration=mr.availability_duration_score,
            organization_preferences=mr.organization_score,
            semantic_similarity=mr.semantic_similarity_score,
        ),
        hard_eligibility_passed=mr.hard_eligibility_passed,
        eligibility_status=mr.eligibility_status,
        eligibility_assessment=elig_out,
        match_explanation=mr.match_explanation,
        matching_skills=list(mr.matching_skills_json or []),
        missing_skills=combined_missing,
        missing_required_skills=req_missing,
        missing_preferred_skills=pref_missing,
        fresher_suitability=mr.fresher_suitability,
        potential_concerns=list(mr.potential_concerns_json or []),
        recommended_preparation=list(mr.recommended_preparation_json or []),
        is_dismissed=mr.is_dismissed,
        computed_at=mr.computed_at,
    )
