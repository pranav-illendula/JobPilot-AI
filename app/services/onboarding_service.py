"""15-question onboarding persistence, conditional validation, and profile materialization."""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.constants import CANONICAL_TECH_DOMAINS, EXPERIENCED_STATUSES
from app.db.base import utc_now
from app.db.models import (
    CandidateProfile,
    CandidateSkill,
    Education,
    Experience,
    OnboardingResponse,
    Preference,
    Skill,
    User,
)
from app.schemas.onboarding import (
    OnboardingPayload,
    OnboardingStateResponse,
    SkillItemInput,
)
from app.services.auth_service import ensure_user_bootstrap_rows


def get_or_create_skill(db: Session, name: str, category: str = "other") -> Skill:
    """Concurrency-safe lookup/insert into the canonical skills catalog."""
    cleaned = name.strip()
    norm = cleaned.lower()
    existing = db.scalar(select(Skill).where(Skill.normalized_name == norm))
    if existing is not None:
        return existing
    try:
        with db.begin_nested():
            skill = Skill(name=cleaned, normalized_name=norm, category=category or "other")
            db.add(skill)
            db.flush()
            return skill
    except IntegrityError:
        existing = db.scalar(select(Skill).where(Skill.normalized_name == norm))
        if existing is not None:
            return existing
        raise


def split_domains(
    primary_domains: list[str] | None,
    secondary_domains: list[str] | None,
    domains: list[str] | None,
    custom_domains: list[str] | None,
) -> tuple[list[str], list[str], list[str]]:
    """Resolve primary, secondary, and custom domains from onboarding/profile input."""
    canonical_set = set(CANONICAL_TECH_DOMAINS)
    customs = [d.strip() for d in (custom_domains or []) if d and d.strip()]

    if primary_domains is not None or secondary_domains is not None:
        prim = [d.strip() for d in (primary_domains or []) if d and d.strip()]
        sec = [d.strip() for d in (secondary_domains or []) if d and d.strip() and d.strip() not in prim]
        return prim, sec, customs

    flat = [d.strip() for d in (domains or []) if d and d.strip()]
    canon_items: list[str] = []
    for item in flat:
        if item in canonical_set:
            if item not in canon_items:
                canon_items.append(item)
        elif item not in customs:
            customs.append(item)

    prim = canon_items[:2]
    sec = canon_items[2:]
    return prim, sec, customs


def build_materialized_representations(
    profile: CandidateProfile,
    preference: Preference,
    skills: list[tuple[str, str]],
    education_rows: list[Education],
    experience_rows: list[Experience],
) -> tuple[str, dict[str, Any], dict[str, Any]]:
    """Build searchable text representation, search configuration, and eligibility constraints."""
    skill_names = [s_name for s_name, _ in skills]
    all_domains = (
        list(profile.primary_domains_json or [])
        + list(profile.secondary_domains_json or [])
        + list(profile.custom_domains_json or [])
    )
    edu_tokens = [
        f"{e.highest_qualification} {e.degree} {e.specialization}".strip()
        for e in education_rows
        if e.highest_qualification or e.degree or e.specialization
    ]
    exp_tokens = [
        f"{ex.title} {' '.join(ex.tech_stack_json or [])}".strip()
        for ex in experience_rows
        if ex.title
    ]
    parts = [
        profile.headline,
        profile.current_status,
        profile.preferred_opportunity_level,
        " ".join(all_domains),
        " ".join(skill_names),
        " ".join(edu_tokens),
        " ".join(exp_tokens),
        " ".join(preference.opportunity_types_json or []),
        " ".join(preference.work_modes_json or []),
        " ".join(preference.preferred_countries_json or []),
    ]
    searchable = " | ".join(p.strip() for p in parts if p and p.strip())

    # Search queries combine primary domains and top skills
    queries: list[str] = []
    for dom in (profile.primary_domains_json or [])[:3]:
        if dom != "Other":
            queries.append(dom)
    for sk in skill_names[:5]:
        if sk not in queries:
            queries.append(sk)

    search_config = {
        "queries": queries,
        "opportunity_types": list(preference.opportunity_types_json or []),
        "primary_domains": list(profile.primary_domains_json or []),
        "secondary_domains": list(profile.secondary_domains_json or []),
        "custom_domains": list(profile.custom_domains_json or []),
        "work_modes": list(preference.work_modes_json or []),
        "remote_flexibility": preference.remote_flexibility,
        "preferred_countries": list(preference.preferred_countries_json or []),
        "preferred_sources": list(preference.preferred_sources_json or []),
    }

    primary_edu = next((e for e in education_rows if e.is_primary), education_rows[0] if education_rows else None)
    flags = set(preference.additional_flags_json or [])
    eligibility_constraints = {
        "current_status": profile.current_status,
        "actual_experience_months": (profile.experience_years * 12) + profile.experience_months,
        "preferred_opportunity_level": profile.preferred_opportunity_level,
        "work_authorizations": list(profile.work_authorizations_json or []),
        "preferred_countries": list(preference.preferred_countries_json or []),
        "work_modes": list(preference.work_modes_json or []),
        "remote_flexibility": preference.remote_flexibility,
        "highest_qualification": primary_edu.highest_qualification if primary_edu else "",
        "degree": primary_edu.degree if primary_edu else "",
        "graduation_year": primary_edu.graduation_year if primary_edu else None,
        "current_academic_year": primary_edu.current_academic_year if primary_edu else None,
        "gpa_or_percentage": primary_edu.gpa_or_percentage if primary_edu else None,
        "gpa_scale": primary_edu.gpa_scale if primary_edu else None,
        "requires_visa_sponsorship": "Visa sponsorship" in flags,
        "paid_only": "Paid only" in flags,
        "unpaid_acceptable": "Unpaid acceptable" in flags,
    }
    return searchable, search_config, eligibility_constraints


def _validate_complete_answers(merged: dict[str, Any]) -> None:
    errors: list[str] = []

    opp_types = merged.get("opportunity_types") or []
    if len(opp_types) < 1:
        errors.append("Q1 opportunity_types requires at least 1 selection.")

    current_status = (merged.get("current_status") or "").strip()
    if not current_status:
        errors.append("Q2 current_status is required.")
    elif current_status in EXPERIENCED_STATUSES:
        if merged.get("experience_years") is None and merged.get("experience_months") is None:
            errors.append(
                "Q2 experience_years or experience_months is required for experienced candidates."
            )

    if not (merged.get("employment_preference") or "").strip():
        errors.append("Q3 employment_preference is required.")

    work_modes = merged.get("work_modes") or []
    if len(work_modes) < 1:
        errors.append("Q4 work_modes requires at least 1 selection.")

    prim_domains = merged.get("primary_domains") or []
    flat_domains = merged.get("domains") or []
    custom_domains = merged.get("custom_domains") or []
    if len(prim_domains) + len(flat_domains) + len(custom_domains) < 1:
        errors.append("Q6 requires at least 1 technical domain or custom domain.")

    skills = merged.get("skills") or []
    if len(skills) < 1:
        errors.append("Q7 skills requires at least 1 technical skill.")

    if not (merged.get("preferred_opportunity_level") or "").strip():
        errors.append("Q10 preferred_opportunity_level is required.")

    availability = (merged.get("availability") or "").strip()
    if not availability:
        errors.append("Q11 availability is required.")
    elif availability == "Custom date" and not (merged.get("availability_custom_date") or "").strip():
        errors.append("Q11 availability_custom_date is required when availability is 'Custom date'.")

    if any(t in {"Internship", "Apprenticeship"} for t in opp_types):
        durations = merged.get("internship_durations") or []
        if len(durations) < 1:
            errors.append(
                "Q12 internship_durations requires at least 1 selection for Internship/Apprenticeship."
            )

    if errors:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"code": "ONBOARDING_VALIDATION_FAILED", "errors": errors},
        )


def get_onboarding_state(db: Session, user: User) -> OnboardingStateResponse:
    ensure_user_bootstrap_rows(db, user)
    db.commit()
    resp = db.scalar(select(OnboardingResponse).where(OnboardingResponse.user_id == user.id))
    assert resp is not None
    profile = db.scalar(select(CandidateProfile).where(CandidateProfile.user_id == user.id))
    summary = None
    if profile is not None and resp.is_completed:
        summary = {
            "primary_domains": profile.primary_domains_json,
            "secondary_domains": profile.secondary_domains_json,
            "custom_domains": profile.custom_domains_json,
            "searchable_representation": profile.searchable_representation,
            "search_configuration": profile.search_configuration_json,
            "eligibility_constraints": profile.eligibility_constraints_json,
        }
    return OnboardingStateResponse(
        is_completed=resp.is_completed,
        current_step=resp.current_step,
        answers=resp.answers_json or {},
        profile_summary=summary,
    )


def save_onboarding(
    db: Session,
    user: User,
    payload: OnboardingPayload,
) -> OnboardingStateResponse:
    ensure_user_bootstrap_rows(db, user)
    resp = db.scalar(select(OnboardingResponse).where(OnboardingResponse.user_id == user.id))
    profile = db.scalar(select(CandidateProfile).where(CandidateProfile.user_id == user.id))
    pref = db.scalar(select(Preference).where(Preference.user_id == user.id))
    assert resp is not None and profile is not None and pref is not None

    incoming = payload.model_dump(exclude_none=True, exclude={"complete", "current_step"})
    merged = dict(resp.answers_json or {})
    merged.update(incoming)
    if (
        "current_status" in incoming
        and incoming["current_status"] not in EXPERIENCED_STATUSES
    ):
        merged.pop("experience_years", None)
        merged.pop("experience_months", None)
        merged.pop("has_experience", None)

    if payload.complete:
        _validate_complete_answers(merged)

    resp.answers_json = merged
    resp.current_step = payload.current_step

    # Materialize CandidateProfile
    if "headline" in merged:
        profile.headline = merged["headline"] or ""
    if "current_status" in merged:
        profile.current_status = merged["current_status"] or ""
    if "experience_years" in merged and merged["experience_years"] is not None:
        profile.experience_years = int(merged["experience_years"])
    elif "current_status" in incoming and incoming["current_status"] not in EXPERIENCED_STATUSES:
        profile.experience_years = 0
    if "experience_months" in merged and merged["experience_months"] is not None:
        profile.experience_months = int(merged["experience_months"])
    elif "current_status" in incoming and incoming["current_status"] not in EXPERIENCED_STATUSES:
        profile.experience_months = 0
    if "preferred_opportunity_level" in merged:
        profile.preferred_opportunity_level = merged["preferred_opportunity_level"] or "No preference"
    if "country" in merged:
        profile.country = merged["country"] or ""
    if "city" in merged:
        profile.city = merged["city"] or ""
    if "work_authorizations" in merged:
        profile.work_authorizations_json = list(merged["work_authorizations"] or [])

    if any(k in merged for k in ("primary_domains", "secondary_domains", "domains", "custom_domains")):
        prim, sec, customs = split_domains(
            merged.get("primary_domains"),
            merged.get("secondary_domains"),
            merged.get("domains"),
            merged.get("custom_domains"),
        )
        profile.primary_domains_json = prim
        profile.secondary_domains_json = sec
        profile.custom_domains_json = customs

    if "github_url" in merged:
        profile.github_url = merged["github_url"] or ""
    if "linkedin_url" in merged:
        profile.linkedin_url = merged["linkedin_url"] or ""
    if "portfolio_url" in merged:
        profile.portfolio_url = merged["portfolio_url"] or ""
    if "website_url" in merged:
        profile.website_url = merged["website_url"] or ""
    if "availability" in merged:
        profile.availability = merged["availability"] or ""
    if "availability_custom_date" in merged:
        profile.availability_custom_date = merged["availability_custom_date"]

    # Materialize Preferences
    if "opportunity_types" in merged:
        pref.opportunity_types_json = list(merged["opportunity_types"] or [])
    if "employment_preference" in merged:
        pref.employment_preference = merged["employment_preference"] or "Flexible"
    if "work_modes" in merged:
        pref.work_modes_json = list(merged["work_modes"] or [])
    if "remote_flexibility" in merged:
        pref.remote_flexibility = merged["remote_flexibility"] or "any"
    if "preferred_countries" in merged:
        pref.preferred_countries_json = list(merged["preferred_countries"] or [])
    if "preferred_cities" in merged:
        pref.preferred_cities_json = list(merged["preferred_cities"] or [])
    if "preferred_regions" in merged:
        pref.preferred_regions_json = list(merged["preferred_regions"] or [])

    if "compensation" in merged and isinstance(merged["compensation"], dict):
        comp = merged["compensation"]
        pref.compensation_currency = comp.get("currency") or "INR"
        pref.compensation_min = comp.get("min_amount")
        pref.compensation_preferred = comp.get("preferred_amount")
        pref.compensation_unit = comp.get("unit") or "annual"
        pref.compensation_negotiable = bool(comp.get("negotiable", True))
        pref.compensation_by_type_json = comp.get("by_type") or {}

    if "internship_durations" in merged:
        pref.internship_durations_json = list(merged["internship_durations"] or [])
    if "organization_preferences" in merged:
        pref.organization_preferences_json = list(merged["organization_preferences"] or [])
    if "preferred_sources" in merged:
        pref.preferred_sources_json = list(merged["preferred_sources"] or [])
    if "additional_flags" in merged:
        pref.additional_flags_json = list(merged["additional_flags"] or [])
    if "custom_preferences" in merged:
        pref.custom_preferences_json = list(merged["custom_preferences"] or [])

    # Materialize Skills (if present in payload)
    if payload.skills is not None:
        db.execute(delete(CandidateSkill).where(CandidateSkill.user_id == user.id))
        seen_skill_ids: set[int] = set()
        for item in payload.skills:
            skill_obj = get_or_create_skill(db, item.name, item.category)
            if skill_obj.id in seen_skill_ids:
                continue
            seen_skill_ids.add(skill_obj.id)
            db.add(
                CandidateSkill(
                    user_id=user.id,
                    skill_id=skill_obj.id,
                    proficiency=item.proficiency,
                    source=item.source,
                )
            )
        db.flush()

    # Materialize Education (if present in payload)
    if payload.education is not None:
        db.execute(delete(Education).where(Education.user_id == user.id))
        for edu_item in payload.education:
            db.add(
                Education(
                    user_id=user.id,
                    highest_qualification=edu_item.highest_qualification,
                    degree=edu_item.degree,
                    specialization=edu_item.specialization,
                    institution=edu_item.institution,
                    graduation_year=edu_item.graduation_year,
                    current_academic_year=edu_item.current_academic_year,
                    gpa_or_percentage=edu_item.gpa_or_percentage,
                    gpa_scale=edu_item.gpa_scale,
                    is_primary=edu_item.is_primary,
                )
            )
        db.flush()

    # Materialize Practical Experience (if present in payload)
    if payload.practical_experience is not None:
        db.execute(delete(Experience).where(Experience.user_id == user.id))
        for exp_item in payload.practical_experience:
            db.add(
                Experience(
                    user_id=user.id,
                    entry_type=exp_item.entry_type,
                    title=exp_item.title,
                    organization=exp_item.organization,
                    start_date=exp_item.start_date,
                    end_date=exp_item.end_date,
                    is_current=exp_item.is_current,
                    description=exp_item.description,
                    tech_stack_json=exp_item.tech_stack,
                    url=exp_item.url,
                )
            )
        db.flush()

    # Rebuild derived representations
    current_skills = [
        (cs.skill.name, cs.proficiency)
        for cs in db.scalars(select(CandidateSkill).where(CandidateSkill.user_id == user.id)).all()
    ]
    current_edu = list(db.scalars(select(Education).where(Education.user_id == user.id)).all())
    current_exp = list(db.scalars(select(Experience).where(Experience.user_id == user.id)).all())
    searchable, search_cfg, elig_constraints = build_materialized_representations(
        profile, pref, current_skills, current_edu, current_exp
    )
    profile.searchable_representation = searchable
    profile.search_configuration_json = search_cfg
    profile.eligibility_constraints_json = elig_constraints

    if payload.complete:
        resp.is_completed = True
        if resp.completed_at is None:
            resp.completed_at = utc_now()
        user.onboarding_completed = True

    db.commit()
    db.refresh(resp)
    db.refresh(profile)

    if payload.complete:
        _trigger_matching_if_available(db, user.id)

    summary = None
    if resp.is_completed:
        summary = {
            "primary_domains": profile.primary_domains_json,
            "secondary_domains": profile.secondary_domains_json,
            "custom_domains": profile.custom_domains_json,
            "searchable_representation": profile.searchable_representation,
            "search_configuration": profile.search_configuration_json,
            "eligibility_constraints": profile.eligibility_constraints_json,
        }
    return OnboardingStateResponse(
        is_completed=resp.is_completed,
        current_step=resp.current_step,
        answers=resp.answers_json or {},
        profile_summary=summary,
    )


def _trigger_matching_if_available(db: Session, user_id: str) -> None:
    """Invoke M3 match recomputation when matching_service exists (decoupled)."""
    try:
        import app.services.matching_service as matching_service  # type: ignore[import-not-found]
    except ModuleNotFoundError as exc:
        if exc.name == "app.services.matching_service":
            return
        raise
    fn = getattr(matching_service, "recompute_matches_for_user", None)
    if callable(fn):
        fn(db, user_id)
