"""Deterministic hard eligibility gate evaluated independently of weighted scores (R5)."""

from __future__ import annotations

import re
from typing import Any

from app.db.models import CandidateProfile, Education, JobListing, Preference
from app.extraction.eligibility_parser import (
    extract_academic_year_requirement,
    extract_cgpa_cutoff,
    extract_nationality_requirement,
)

_COUNTRY_ALIASES: dict[str, set[str]] = {
    "united states": {"us", "u.s.", "usa", "u.s.a.", "united states", "united states of america", "americas", "north america"},
    "india": {"india", "in", "pan india", "bharat"},
    "united kingdom": {"uk", "u.k.", "united kingdom", "britain", "great britain", "england"},
    "europe": {"eu", "europe", "emea", "european union"},
    "canada": {"canada", "ca"},
    "germany": {"germany", "de", "deutschland"},
    "australia": {"australia", "au"},
    "singapore": {"singapore", "sg"},
}

_NO_SPONSORSHIP_RE = re.compile(
    r"(?i)\b(no\s+(?:visa\s+)?sponsorship|unable\s+to\s+sponsor|will\s+not\s+sponsor|"
    r"cannot\s+sponsor|without\s+(?:visa\s+)?sponsorship|sponsorship\s+is\s+not\s+available)\b"
)

_MIN_EXP_RE = re.compile(
    r"(?i)(?:minimum|min\.?|at\s+least|requires?|required|must\s+have)?\s*"
    r"(\d+(?:\.\d+)?)\s*\+?\s*(?:-\s*\d+(?:\.\d+)?)?\s*years?\s*(?:of\s+)?(?:experience|exp\.?|yoe)?"
)

_WORK_AUTH_COUNTRY_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("united states", re.compile(r"(?i)\b(?:us|u\.s\.|usa|united\s+states)\s+(?:only|residents?|citizens?|work\s+authorization|persons?)\b")),
    ("united states", re.compile(r"(?i)\bauthorized\s+to\s+work\s+in\s+(?:the\s+)?(?:us|u\.s\.|usa|united\s+states)\b")),
    ("united states", re.compile(r"(?i)\bremote\s*[-–(]\s*(?:us|usa|united\s+states)\s*[)]?\b")),
    ("united kingdom", re.compile(r"(?i)\b(?:uk|u\.k\.|united\s+kingdom)\s+(?:only|residents?|citizens?|work\s+authorization)\b")),
    ("united kingdom", re.compile(r"(?i)\bauthorized\s+to\s+work\s+in\s+(?:the\s+)?(?:uk|u\.k\.|united\s+kingdom)\b")),
    ("europe", re.compile(r"(?i)\b(?:eu|europe|emea)\s+(?:only|residents?|citizens?|based)\b")),
    ("canada", re.compile(r"(?i)\b(?:canada|canadian)\s+(?:only|residents?|citizens?|work\s+authorization)\b")),
    ("australia", re.compile(r"(?i)\b(?:australia|australian)\s+(?:only|residents?|citizens?|work\s+authorization)\b")),
    ("india", re.compile(r"(?i)\b(?:india|indian)\s+(?:only|residents?|citizens?|nationals?)\b")),
]


def _canonical_country(value: str) -> str:
    low = (value or "").strip().lower()
    if not low or low in {"unavailable", "global", "worldwide", "anywhere", "remote global"}:
        return ""
    for canon, aliases in _COUNTRY_ALIASES.items():
        if low in aliases:
            return canon
    for canon, aliases in _COUNTRY_ALIASES.items():
        for alias in aliases:
            if len(alias) >= 3 and re.search(rf"(?i)\b{re.escape(alias)}\b", low):
                return canon
    return low


def _candidate_countries_and_auths(
    profile: CandidateProfile | None,
    preference: Preference | None,
) -> tuple[str, set[str]]:
    home = _canonical_country(profile.country if profile else "")
    auths: set[str] = set()
    if home:
        auths.add(home)
    if profile:
        for item in profile.work_authorizations_json or []:
            c = _canonical_country(str(item))
            if c:
                auths.add(c)
    if preference:
        for item in preference.preferred_countries_json or []:
            c = _canonical_country(str(item))
            if c and not profile:
                auths.add(c)
    # EU membership implies Germany etc., and vice versa for regional checks
    if "germany" in auths:
        auths.add("europe")
    return home, auths


def _degree_rank(text: str) -> int:
    low = (text or "").lower()
    if not low or low == "unavailable":
        return 0
    if re.search(r"\b(ph\.?d|doctorate|doctoral)\b", low):
        return 5
    if re.search(r"\b(master|m\.?tech|m\.?s\.?|mca|mba|postgraduate|post-graduate)\b", low):
        return 4
    if re.search(r"\b(bachelor|b\.?tech|b\.?e\.?|b\.?sc|bca|undergraduate|b\.s\.|b\.a\.)\b", low):
        return 3
    if re.search(r"\b(associate|diploma)\b", low):
        return 2
    if re.search(r"\b(high\s*school|12th|secondary)\b", low):
        return 1
    return 0


def _normalize_gpa_to_10(gpa: float | None, scale: float | None) -> float | None:
    if gpa is None:
        return None
    if scale is not None and scale > 0:
        if scale <= 4.5:
            return round((gpa / scale) * 10.0, 2)
        if scale >= 50.0:
            return round((gpa / scale) * 10.0, 2)
        return round((gpa / scale) * 10.0, 2)
    if gpa <= 4.0:
        return round((gpa / 4.0) * 10.0, 2)
    if gpa > 10.0:
        return round(gpa / 10.0, 2)
    return round(gpa, 2)


def _extract_required_experience_years(job: JobListing) -> float | None:
    if job.min_experience_years is not None:
        return float(job.min_experience_years)
    exp_text = job.experience_requirement or ""
    if exp_text and exp_text.lower() != "unavailable":
        m = _MIN_EXP_RE.search(exp_text)
        if m:
            return float(m.group(1))
    desc = job.description or ""
    # Look specifically for mandatory experience phrases in description
    mandatory_match = re.search(
        r"(?i)(?:minimum|min\.?|at\s+least|must\s+have|required)\s+(\d+(?:\.\d+)?)\s*\+?\s*years?\s*(?:of\s+)?(?:relevant\s+|industry\s+|software\s+|professional\s+)?experience",
        desc,
    )
    if mandatory_match:
        return float(mandatory_match.group(1))
    return None


def evaluate_hard_eligibility(
    profile: CandidateProfile | None,
    preference: Preference | None,
    education_rows: list[Education],
    job: JobListing,
) -> dict[str, Any]:
    """Evaluate mandatory eligibility rules independently of weighted scoring.

    Returns `{passed: bool, status: "Eligible" | "Ineligible" | "Needs Review",
    failures: list[str], warnings: list[str], checks: dict[str, Any]}`.
    """
    failures: list[str] = []
    warnings: list[str] = []
    checks: dict[str, str] = {
        "location_work_mode": "passed",
        "work_authorization": "passed",
        "education": "passed",
        "experience": "passed",
    }

    cand_modes = {m.strip() for m in (preference.work_modes_json if preference else []) if m}
    pref_countries = {
        _canonical_country(c)
        for c in (preference.preferred_countries_json if preference else [])
        if _canonical_country(c)
    }
    pref_cities = {c.strip().lower() for c in (preference.preferred_cities_json if preference else []) if c and c.strip()}
    remote_flex = (preference.remote_flexibility if preference else "any") or "any"
    home_country, auth_countries = _candidate_countries_and_auths(profile, preference)
    flags = set(preference.additional_flags_json if preference else [])

    job_work_mode = (job.work_mode or "Unavailable").strip()
    job_remote_scope = (job.remote_scope or "Unavailable").strip()
    job_country_raw = (job.country or "").strip()
    job_country = _canonical_country(job_country_raw)
    job_loc_raw = (job.location or "").strip()
    job_loc_country = _canonical_country(job_loc_raw)
    effective_job_country = job_country or job_loc_country
    full_jd_text = f"{job.title}\n{job.location}\n{job.work_authorization_required}\n{job.description}"

    # 1. Mandatory work mode & location restriction
    wants_all = "All" in cand_modes or not cand_modes
    wants_remote_only = (
        not wants_all
        and "Remote" in cand_modes
        and "Hybrid" not in cand_modes
        and "On-site" not in cand_modes
    )

    if wants_remote_only and (
        job_work_mode in {"On-site", "Hybrid"} or job_remote_scope == "onsite_only"
    ):
        checks["location_work_mode"] = "failed"
        loc_label = job_loc_raw if job_loc_raw and job_loc_raw != "Unavailable" else "an office location"
        failures.append(
            f"Work mode mismatch: role requires {job_work_mode} ({loc_label}), while candidate requires Remote-only."
        )
    elif job_work_mode in {"On-site", "Hybrid"} and not wants_all:
        # Candidate accepts On-site/Hybrid; check country/city mismatch when city/country explicitly required
        if effective_job_country and auth_countries and effective_job_country not in auth_countries:
            checks["location_work_mode"] = "failed"
            failures.append(
                f"Location restriction: {job_work_mode} role is in {effective_job_country.title()}, "
                f"and candidate lacks work authorization there."
            )
        elif (
            job_work_mode == "On-site"
            and pref_cities
            and job_loc_raw
            and job_loc_raw.lower() != "unavailable"
            and not any(city in job_loc_raw.lower() for city in pref_cities)
        ):
            if "On-site" not in cand_modes and "Hybrid" in cand_modes:
                checks["location_work_mode"] = "failed"
                failures.append(
                    f"Work mode mismatch: role is On-site in {job_loc_raw}, while candidate prefers Hybrid."
                )
            else:
                checks["location_work_mode"] = "review"
                warnings.append(
                    f"On-site location ({job_loc_raw}) is outside candidate's preferred cities."
                )
    elif job_work_mode == "Remote" and job_remote_scope in {"country_restricted", "region_restricted"}:
        restricted_country = effective_job_country
        if not restricted_country:
            for canon_c, pat in _WORK_AUTH_COUNTRY_PATTERNS:
                if pat.search(full_jd_text):
                    restricted_country = canon_c
                    break
        if restricted_country and auth_countries and restricted_country not in auth_countries:
            checks["location_work_mode"] = "failed"
            failures.append(
                f"Remote geographic restriction: role is remote within {restricted_country.title()} only, "
                f"which does not match candidate location/work authorizations."
            )
        elif restricted_country and not auth_countries:
            checks["location_work_mode"] = "review"
            warnings.append(
                f"Remote geographic restriction: role requires eligibility in {restricted_country.title()}; "
                f"candidate country/work authorization not specified."
            )
        elif remote_flex == "remote_anywhere" and job_remote_scope == "country_restricted":
            if restricted_country and restricted_country not in auth_countries:
                checks["location_work_mode"] = "failed"
                failures.append(
                    f"Remote geographic restriction: role is country-restricted ({restricted_country or 'specific country'})."
                )
    elif job_work_mode == "Unavailable" and wants_remote_only:
        checks["location_work_mode"] = "review"
        warnings.append("Job work mode is Unavailable; verify whether role supports remote work.")

    # 2. Work authorization / citizenship & Q15 Visa sponsorship
    req_auth_countries: set[str] = set()
    work_auth_field = (job.work_authorization_required or "").strip()
    if work_auth_field and work_auth_field.lower() != "unavailable":
        c = _canonical_country(work_auth_field)
        if c:
            req_auth_countries.add(c)
    nat_req = extract_nationality_requirement(full_jd_text)
    if "us citizen" in nat_req.lower():
        req_auth_countries.add("united states")
    elif "indian citizen" in nat_req.lower():
        req_auth_countries.add("india")
    for canon_c, pat in _WORK_AUTH_COUNTRY_PATTERNS:
        if pat.search(full_jd_text):
            req_auth_countries.add(canon_c)

    if req_auth_countries:
        if not auth_countries or not (req_auth_countries & auth_countries):
            checks["work_authorization"] = "failed"
            labels = ", ".join(sorted(c.title() for c in req_auth_countries))
            failures.append(
                f"Work authorization / citizenship requirement ({labels}) is not met by candidate profile."
            )

    if "Visa sponsorship" in flags and _NO_SPONSORSHIP_RE.search(full_jd_text):
        checks["work_authorization"] = "failed"
        failures.append(
            "Visa sponsorship conflict: candidate requires visa sponsorship, but the listing states no sponsorship."
        )

    # 3. Mandatory qualification / degree / academic year / CGPA cutoff
    edu_req = (job.education_requirement or "").strip()
    edu_combined = f"{edu_req}\n{job.description}"
    primary_edu = next(
        (e for e in education_rows if e.is_primary),
        education_rows[0] if education_rows else None,
    )

    # 3a. CGPA cutoff check
    cgpa_cutoff = job.cgpa_cutoff
    if cgpa_cutoff is None:
        cgpa_cutoff = extract_cgpa_cutoff(edu_combined)
    if cgpa_cutoff is not None and primary_edu and primary_edu.gpa_or_percentage is not None:
        cand_gpa_10 = _normalize_gpa_to_10(primary_edu.gpa_or_percentage, primary_edu.gpa_scale)
        # Detect if cutoff in text is on 4.0 scale (e.g., "3.5/4.0")
        is_four_scale_cutoff = bool(
            re.search(r"(?i)\b\d(?:\.\d+)?\s*/\s*4(?:\.0)?\b", edu_combined)
        )
        cutoff_10 = (
            round((cgpa_cutoff / 4.0) * 10.0, 2)
            if (is_four_scale_cutoff and cgpa_cutoff <= 4.0)
            else float(cgpa_cutoff)
        )
        if cand_gpa_10 is not None and cand_gpa_10 < cutoff_10:
            checks["education"] = "failed"
            failures.append(
                f"CGPA cutoff failure: role requires >= {cutoff_10:.1f}/10 equivalent, "
                f"candidate has {cand_gpa_10:.1f}/10 equivalent."
            )

    # 3b. Degree / qualification hierarchy check
    cand_degree_rank = max(
        [_degree_rank(f"{e.highest_qualification} {e.degree}") for e in education_rows] or [0]
    )
    if edu_req and edu_req.lower() != "unavailable" or job.description:
        if re.search(r"(?i)\b(ph\.?d|doctoral|doctorate)\s+(only|required|mandatory|degree\s+required)\b", edu_combined):
            if 0 < cand_degree_rank < 5:
                checks["education"] = "failed"
                failures.append("Qualification failure: role requires a PhD / Doctorate.")
        elif re.search(r"(?i)\b(master'?s|m\.?tech|m\.?s\.?)\s+(only|required|mandatory)\b", edu_combined):
            if 0 < cand_degree_rank < 4:
                checks["education"] = "failed"
                failures.append("Qualification failure: role requires a Master's degree.")
        elif re.search(r"(?i)\bbachelor'?s\s+(?:degree\s+)?(?:is\s+)?required\b", edu_combined):
            if 0 < cand_degree_rank < 3:
                checks["education"] = "failed"
                failures.append("Qualification failure: role requires a Bachelor's degree.")

    # 3c. Academic year / graduation year check
    yr_req = extract_academic_year_requirement(edu_combined)
    if yr_req != "Not specified" and primary_edu is not None:
        cand_yr = (primary_edu.current_academic_year or "").lower()
        cand_status = (profile.current_status if profile else "").lower()
        if "masters/phd only" in yr_req.lower() and 0 < cand_degree_rank < 4:
            checks["education"] = "failed"
            failures.append(f"Academic level restriction: role targets '{yr_req}'.")
        elif "final year / 2026 graduates only" in yr_req.lower():
            if any(tok in cand_yr for tok in ("1st", "first", "2nd", "second", "3rd", "third", "pre-final")):
                checks["education"] = "failed"
                failures.append(
                    f"Academic year restriction: role requires '{yr_req}', candidate is '{primary_edu.current_academic_year}'."
                )
            elif "2026" in yr_req and primary_edu.graduation_year and primary_edu.graduation_year > 2026 and "student" in cand_status:
                checks["education"] = "failed"
                failures.append(
                    f"Graduation year restriction: role targets 2026 graduates, candidate graduates in {primary_edu.graduation_year}."
                )

    # 4. Mandatory minimum experience exceeding candidate's actual experience by a hard margin
    actual_years = 0.0
    if profile is not None:
        actual_years = float(profile.experience_years) + (float(profile.experience_months) / 12.0)

    req_years = _extract_required_experience_years(job)
    if req_years is not None and actual_years < req_years:
        gap = req_years - actual_years
        if (actual_years == 0.0 and req_years >= 2.0) or gap >= 1.5:
            checks["experience"] = "failed"
            failures.append(
                f"Experience requirement failure: role requires >= {req_years:.1f} years experience, "
                f"candidate has {actual_years:.1f} years."
            )
        else:
            checks["experience"] = "review"
            warnings.append(
                f"Experience stretch: role asks for {req_years:.1f} years vs candidate's {actual_years:.1f} years."
            )
    elif req_years is None and job.experience_level in {"Senior", "Lead/Principal"} and actual_years < 2.0:
        checks["experience"] = "failed"
        failures.append(
            f"Seniority mismatch: {job.experience_level} role requires substantial industry experience "
            f"(candidate has {actual_years:.1f} years)."
        )

    # 5. Q15 soft preference checks -> warnings only (never hard eligibility failures)
    comp_low = (job.compensation_text or "").lower()
    if "Paid only" in flags and re.search(r"\b(unpaid|no\s+stipend|without\s+stipend|voluntary)\b", comp_low):
        warnings.append("Compensation concern: listing appears unpaid while candidate prefers 'Paid only'.")
    if "Fresher-friendly" in flags and job.experience_level in {"Mid-level", "Senior", "Lead/Principal"}:
        warnings.append(f"Role seniority ({job.experience_level}) may not be explicitly fresher-friendly.")
    if "No formal experience required" in flags and req_years is not None and req_years > 0:
        warnings.append(f"Listing mentions {req_years:.1f}+ years experience while candidate prefers no formal experience required.")

    if failures:
        status = "Ineligible"
        passed = False
    elif any(v == "review" for v in checks.values()):
        status = "Needs Review"
        passed = True
    else:
        status = "Eligible"
        passed = True

    return {
        "passed": passed,
        "status": status,
        "failures": failures,
        "warnings": warnings,
        "checks": checks,
    }
