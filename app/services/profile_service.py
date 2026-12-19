"""Persistent candidate profile read and update services."""

from __future__ import annotations

from collections.abc import Callable

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.db.models import (
    CandidateProfile,
    CandidateSkill,
    Education,
    Experience,
    Preference,
    User,
)
from app.schemas.profile import (
    EducationOut,
    ExperienceOut,
    PreferenceOut,
    ProfileCoreOut,
    ProfileResponse,
    ProfileUpdateRequest,
    SkillOut,
)
from app.services.auth_service import ensure_user_bootstrap_rows
from app.services.onboarding_service import build_materialized_representations, get_or_create_skill


def get_profile(db: Session, user: User) -> ProfileResponse:
    ensure_user_bootstrap_rows(db, user)
    db.commit()

    profile = db.scalar(select(CandidateProfile).where(CandidateProfile.user_id == user.id))
    pref = db.scalar(select(Preference).where(Preference.user_id == user.id))
    assert profile is not None and pref is not None

    c_skills = list(
        db.scalars(select(CandidateSkill).where(CandidateSkill.user_id == user.id)).all()
    )
    edu_rows = list(db.scalars(select(Education).where(Education.user_id == user.id)).all())
    exp_rows = list(db.scalars(select(Experience).where(Experience.user_id == user.id)).all())

    return ProfileResponse(
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        onboarding_completed=user.onboarding_completed,
        profile=ProfileCoreOut(
            id=profile.id,
            user_id=profile.user_id,
            headline=profile.headline,
            current_status=profile.current_status,
            experience_years=profile.experience_years,
            experience_months=profile.experience_months,
            preferred_opportunity_level=profile.preferred_opportunity_level,
            country=profile.country,
            city=profile.city,
            work_authorizations=list(profile.work_authorizations_json or []),
            primary_domains=list(profile.primary_domains_json or []),
            secondary_domains=list(profile.secondary_domains_json or []),
            custom_domains=list(profile.custom_domains_json or []),
            searchable_representation=profile.searchable_representation,
            search_configuration=dict(profile.search_configuration_json or {}),
            eligibility_constraints=dict(profile.eligibility_constraints_json or {}),
            github_url=profile.github_url,
            linkedin_url=profile.linkedin_url,
            portfolio_url=profile.portfolio_url,
            website_url=profile.website_url,
            availability=profile.availability,
            availability_custom_date=profile.availability_custom_date,
            updated_at=profile.updated_at,
        ),
        skills=[
            SkillOut(
                id=cs.id,
                skill_id=cs.skill_id,
                name=cs.skill.name,
                category=cs.skill.category,
                proficiency=cs.proficiency,
                source=cs.source,
            )
            for cs in c_skills
        ],
        education=[
            EducationOut(
                id=e.id,
                highest_qualification=e.highest_qualification,
                degree=e.degree,
                specialization=e.specialization,
                institution=e.institution,
                graduation_year=e.graduation_year,
                current_academic_year=e.current_academic_year,
                gpa_or_percentage=e.gpa_or_percentage,
                gpa_scale=e.gpa_scale,
                is_primary=e.is_primary,
            )
            for e in edu_rows
        ],
        experience=[
            ExperienceOut(
                id=ex.id,
                entry_type=ex.entry_type,
                title=ex.title,
                organization=ex.organization,
                start_date=ex.start_date,
                end_date=ex.end_date,
                is_current=ex.is_current,
                description=ex.description,
                tech_stack=list(ex.tech_stack_json or []),
                url=ex.url,
            )
            for ex in exp_rows
        ],
        preferences=PreferenceOut(
            opportunity_types=list(pref.opportunity_types_json or []),
            employment_preference=pref.employment_preference,
            work_modes=list(pref.work_modes_json or []),
            remote_flexibility=pref.remote_flexibility,
            preferred_countries=list(pref.preferred_countries_json or []),
            preferred_cities=list(pref.preferred_cities_json or []),
            preferred_regions=list(pref.preferred_regions_json or []),
            compensation_currency=pref.compensation_currency,
            compensation_min=pref.compensation_min,
            compensation_preferred=pref.compensation_preferred,
            compensation_unit=pref.compensation_unit,
            compensation_by_type=dict(pref.compensation_by_type_json or {}),
            compensation_negotiable=pref.compensation_negotiable,
            internship_durations=list(pref.internship_durations_json or []),
            organization_preferences=list(pref.organization_preferences_json or []),
            preferred_sources=list(pref.preferred_sources_json or []),
            additional_flags=list(pref.additional_flags_json or []),
            custom_preferences=list(pref.custom_preferences_json or []),
        ),
    )


def update_profile(
    db: Session,
    user: User,
    req: ProfileUpdateRequest,
    on_profile_updated: Callable[[Session, User], None] | None = None,
) -> ProfileResponse:
    ensure_user_bootstrap_rows(db, user)
    profile = db.scalar(select(CandidateProfile).where(CandidateProfile.user_id == user.id))
    pref = db.scalar(select(Preference).where(Preference.user_id == user.id))
    assert profile is not None and pref is not None

    if req.profile is not None:
        p_in = req.profile
        if p_in.full_name is not None:
            user.full_name = p_in.full_name.strip()
        if p_in.headline is not None:
            profile.headline = p_in.headline
        if p_in.current_status is not None:
            profile.current_status = p_in.current_status
        if p_in.experience_years is not None:
            profile.experience_years = p_in.experience_years
        if p_in.experience_months is not None:
            profile.experience_months = p_in.experience_months
        if p_in.preferred_opportunity_level is not None:
            profile.preferred_opportunity_level = p_in.preferred_opportunity_level
        if p_in.country is not None:
            profile.country = p_in.country
        if p_in.city is not None:
            profile.city = p_in.city
        if p_in.work_authorizations is not None:
            profile.work_authorizations_json = p_in.work_authorizations
        if p_in.primary_domains is not None:
            profile.primary_domains_json = p_in.primary_domains
        if p_in.secondary_domains is not None:
            profile.secondary_domains_json = p_in.secondary_domains
        if p_in.custom_domains is not None:
            profile.custom_domains_json = p_in.custom_domains
        if p_in.github_url is not None:
            profile.github_url = p_in.github_url
        if p_in.linkedin_url is not None:
            profile.linkedin_url = p_in.linkedin_url
        if p_in.portfolio_url is not None:
            profile.portfolio_url = p_in.portfolio_url
        if p_in.website_url is not None:
            profile.website_url = p_in.website_url
        if p_in.availability is not None:
            profile.availability = p_in.availability
        if p_in.availability_custom_date is not None:
            profile.availability_custom_date = p_in.availability_custom_date

    if req.skills is not None:
        db.execute(delete(CandidateSkill).where(CandidateSkill.user_id == user.id))
        seen_ids: set[int] = set()
        for item in req.skills:
            skill_obj = get_or_create_skill(db, item.name, item.category)
            if skill_obj.id in seen_ids:
                continue
            seen_ids.add(skill_obj.id)
            db.add(
                CandidateSkill(
                    user_id=user.id,
                    skill_id=skill_obj.id,
                    proficiency=item.proficiency,
                    source=item.source or "profile",
                )
            )
        db.flush()

    if req.education is not None:
        db.execute(delete(Education).where(Education.user_id == user.id))
        for edu_item in req.education:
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

    if req.experience is not None:
        db.execute(delete(Experience).where(Experience.user_id == user.id))
        for exp_item in req.experience:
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

    if req.preferences is not None:
        p_upd = req.preferences
        if p_upd.opportunity_types is not None:
            pref.opportunity_types_json = p_upd.opportunity_types
        if p_upd.employment_preference is not None:
            pref.employment_preference = p_upd.employment_preference
        if p_upd.work_modes is not None:
            pref.work_modes_json = p_upd.work_modes
        if p_upd.remote_flexibility is not None:
            pref.remote_flexibility = p_upd.remote_flexibility
        if p_upd.preferred_countries is not None:
            pref.preferred_countries_json = p_upd.preferred_countries
        if p_upd.preferred_cities is not None:
            pref.preferred_cities_json = p_upd.preferred_cities
        if p_upd.preferred_regions is not None:
            pref.preferred_regions_json = p_upd.preferred_regions
        if p_upd.compensation is not None:
            comp = p_upd.compensation
            pref.compensation_currency = comp.currency
            pref.compensation_min = comp.min_amount
            pref.compensation_preferred = comp.preferred_amount
            pref.compensation_unit = comp.unit
            pref.compensation_negotiable = comp.negotiable
            pref.compensation_by_type_json = {
                k: v.model_dump() for k, v in comp.by_type.items()
            }
        if p_upd.internship_durations is not None:
            pref.internship_durations_json = p_upd.internship_durations
        if p_upd.organization_preferences is not None:
            pref.organization_preferences_json = p_upd.organization_preferences
        if p_upd.preferred_sources is not None:
            pref.preferred_sources_json = p_upd.preferred_sources
        if p_upd.additional_flags is not None:
            pref.additional_flags_json = p_upd.additional_flags
        if p_upd.custom_preferences is not None:
            pref.custom_preferences_json = p_upd.custom_preferences

    # Refresh derived representations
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

    db.commit()

    if on_profile_updated is not None:
        on_profile_updated(db, user)
    else:
        _trigger_matching_if_available(db, user.id)

    return get_profile(db, user)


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
