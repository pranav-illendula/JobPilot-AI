"""Pydantic schemas for the 15-question onboarding flow (R3)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field, field_validator, model_validator

from app.core.constants import (
    EXPERIENCE_ENTRY_TYPES,
    Q1_OPPORTUNITY_TYPES,
    Q2_PROFESSIONAL_STATUSES,
    Q3_EMPLOYMENT_PREFERENCES,
    Q4_REMOTE_FLEXIBILITIES,
    Q4_WORK_MODES,
    Q5_COMPENSATION_UNITS,
    Q10_OPPORTUNITY_LEVELS,
    Q11_AVAILABILITY_OPTIONS,
    Q12_INTERNSHIP_DURATIONS,
    SKILL_CATEGORIES,
    SKILL_PROFICIENCY_LEVELS,
)


class CompensationTierInput(BaseModel):
    currency: str = Field(default="INR", max_length=12)
    min_amount: float | None = Field(default=None, ge=0)
    preferred_amount: float | None = Field(default=None, ge=0)
    unit: str = Field(default="annual", max_length=32)
    negotiable: bool = True

    @field_validator("unit")
    @classmethod
    def _validate_unit(cls, value: str) -> str:
        if value not in Q5_COMPENSATION_UNITS:
            raise ValueError(f"Invalid compensation unit: {value}")
        return value

    @model_validator(mode="after")
    def _check_min_le_preferred(self) -> "CompensationTierInput":
        if (
            self.min_amount is not None
            and self.preferred_amount is not None
            and self.min_amount > self.preferred_amount
        ):
            raise ValueError("min_amount cannot exceed preferred_amount")
        return self


class CompensationInput(CompensationTierInput):
    by_type: dict[str, CompensationTierInput] = Field(default_factory=dict)


class SkillItemInput(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    proficiency: str = Field(default="Intermediate", max_length=32)
    category: str = Field(default="other", max_length=64)
    source: str = Field(default="onboarding", max_length=32)

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Skill name cannot be empty")
        return cleaned

    @field_validator("proficiency")
    @classmethod
    def _validate_proficiency(cls, value: str) -> str:
        if value not in SKILL_PROFICIENCY_LEVELS:
            raise ValueError(f"proficiency must be one of {SKILL_PROFICIENCY_LEVELS}")
        return value

    @field_validator("category")
    @classmethod
    def _validate_category(cls, value: str) -> str:
        low = value.strip().lower()
        if low not in SKILL_CATEGORIES:
            return "other"
        return low


class EducationItemInput(BaseModel):
    highest_qualification: str = Field(default="", max_length=120)
    degree: str = Field(default="", max_length=150)
    specialization: str = Field(default="", max_length=150)
    institution: str = Field(default="", max_length=255)
    graduation_year: int | None = Field(default=None, ge=1960, le=2040)
    current_academic_year: str | None = Field(default=None, max_length=64)
    gpa_or_percentage: float | None = Field(default=None, ge=0, le=100)
    gpa_scale: float | None = Field(default=None, gt=0, le=100)
    is_primary: bool = True


class ExperienceItemInput(BaseModel):
    entry_type: str = Field(default="personal_project", max_length=48)
    title: str = Field(min_length=1, max_length=255)
    organization: str = Field(default="", max_length=255)
    start_date: str = Field(default="", max_length=32)
    end_date: str = Field(default="", max_length=32)
    is_current: bool = False
    description: str = Field(default="", max_length=5000)
    tech_stack: list[str] = Field(default_factory=list)
    url: str = Field(default="", max_length=512)

    @field_validator("entry_type")
    @classmethod
    def _validate_entry_type(cls, value: str) -> str:
        if value not in EXPERIENCE_ENTRY_TYPES:
            raise ValueError(f"entry_type must be one of {EXPERIENCE_ENTRY_TYPES}")
        return value


class OnboardingPayload(BaseModel):
    """Unified payload for partial (complete=false) or full (complete=true) onboarding saves."""

    complete: bool = False
    current_step: int = Field(default=1, ge=1, le=15)
    headline: str | None = Field(default=None, max_length=255)

    # Q1: Opportunity Type
    opportunity_types: list[str] | None = None

    # Q2: Current Professional Status (+ conditional experience)
    current_status: str | None = None
    has_experience: bool | None = None
    experience_years: int | None = Field(default=None, ge=0, le=60)
    experience_months: int | None = Field(default=None, ge=0, le=11)

    # Q3: Employment Preference
    employment_preference: str | None = None

    # Q4: Location & Work Mode Preference
    work_modes: list[str] | None = None
    remote_flexibility: str | None = None
    preferred_countries: list[str] | None = None
    preferred_cities: list[str] | None = None
    preferred_regions: list[str] | None = None
    country: str | None = Field(default=None, max_length=120)
    city: str | None = Field(default=None, max_length=120)
    work_authorizations: list[str] | None = None

    # Q5: Compensation Expectations (optional + conditional by opportunity type)
    compensation: CompensationInput | None = None

    # Q6: Technical Domains (primary/secondary split or flat domains + custom_domains)
    primary_domains: list[str] | None = None
    secondary_domains: list[str] | None = None
    domains: list[str] | None = None
    custom_domains: list[str] | None = None

    # Q7: Technical Skills with proficiency
    skills: list[SkillItemInput] | None = None

    # Q8: Education
    education: list[EducationItemInput] | None = None

    # Q9: Practical Experience & Links (optional/empty permitted for freshers)
    practical_experience: list[ExperienceItemInput] | None = None
    github_url: str | None = Field(default=None, max_length=512)
    linkedin_url: str | None = Field(default=None, max_length=512)
    portfolio_url: str | None = Field(default=None, max_length=512)
    website_url: str | None = Field(default=None, max_length=512)

    # Q10: Preferred Opportunity Level (distinct from actual experience)
    preferred_opportunity_level: str | None = None

    # Q11: Availability
    availability: str | None = None
    availability_custom_date: str | None = Field(default=None, max_length=32)

    # Q12: Preferred Internship Duration (conditional if Internship/Apprenticeship selected)
    internship_durations: list[str] | None = None

    # Q13: Organization Preferences
    organization_preferences: list[str] | None = None

    # Q14: Preferred Job Sources
    preferred_sources: list[str] | None = None

    # Q15: Additional Preferences
    additional_flags: list[str] | None = None
    custom_preferences: list[str] | None = None

    @field_validator("opportunity_types")
    @classmethod
    def _validate_q1(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        for item in value:
            if item not in Q1_OPPORTUNITY_TYPES:
                raise ValueError(f"Invalid opportunity_type '{item}'")
        return value

    @field_validator("current_status")
    @classmethod
    def _validate_q2(cls, value: str | None) -> str | None:
        if value is not None and value not in Q2_PROFESSIONAL_STATUSES:
            raise ValueError(f"Invalid current_status '{value}'")
        return value

    @field_validator("employment_preference")
    @classmethod
    def _validate_q3(cls, value: str | None) -> str | None:
        if value is not None and value not in Q3_EMPLOYMENT_PREFERENCES:
            raise ValueError(f"Invalid employment_preference '{value}'")
        return value

    @field_validator("work_modes")
    @classmethod
    def _validate_q4_modes(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        for item in value:
            if item not in Q4_WORK_MODES:
                raise ValueError(f"Invalid work_mode '{item}'")
        return value

    @field_validator("remote_flexibility")
    @classmethod
    def _validate_q4_flex(cls, value: str | None) -> str | None:
        if value is not None and value not in Q4_REMOTE_FLEXIBILITIES:
            raise ValueError(f"Invalid remote_flexibility '{value}'")
        return value

    @field_validator("preferred_opportunity_level")
    @classmethod
    def _validate_q10(cls, value: str | None) -> str | None:
        if value is not None and value not in Q10_OPPORTUNITY_LEVELS:
            raise ValueError(f"Invalid preferred_opportunity_level '{value}'")
        return value

    @field_validator("availability")
    @classmethod
    def _validate_q11(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.replace("2-3", "2–3")
        if normalized not in Q11_AVAILABILITY_OPTIONS:
            raise ValueError(f"Invalid availability '{value}'")
        return normalized

    @field_validator("internship_durations")
    @classmethod
    def _validate_q12(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        normalized_list: list[str] = []
        for item in value:
            norm = item.replace("2-3", "2–3").replace("4-6", "4–6").replace("6-12", "6–12")
            if norm not in Q12_INTERNSHIP_DURATIONS:
                raise ValueError(f"Invalid internship_duration '{item}'")
            normalized_list.append(norm)
        return normalized_list


class OnboardingStateResponse(BaseModel):
    is_completed: bool
    current_step: int
    answers: dict[str, Any]
    profile_summary: dict[str, Any] | None = None
