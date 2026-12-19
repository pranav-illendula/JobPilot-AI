"""Pydantic schemas for persistent candidate profile reading and editing."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.schemas.onboarding import (
    CompensationInput,
    EducationItemInput,
    ExperienceItemInput,
    SkillItemInput,
)


class ProfileCoreOut(BaseModel):
    id: str
    user_id: str
    headline: str
    current_status: str
    experience_years: int
    experience_months: int
    preferred_opportunity_level: str
    country: str
    city: str
    work_authorizations: list[str]
    primary_domains: list[str]
    secondary_domains: list[str]
    custom_domains: list[str]
    searchable_representation: str
    search_configuration: dict[str, Any]
    eligibility_constraints: dict[str, Any]
    github_url: str
    linkedin_url: str
    portfolio_url: str
    website_url: str
    availability: str
    availability_custom_date: str | None = None
    updated_at: datetime


class SkillOut(BaseModel):
    id: str
    skill_id: int
    name: str
    category: str
    proficiency: str
    source: str


class EducationOut(BaseModel):
    id: str
    highest_qualification: str
    degree: str
    specialization: str
    institution: str
    graduation_year: int | None = None
    current_academic_year: str | None = None
    gpa_or_percentage: float | None = None
    gpa_scale: float | None = None
    is_primary: bool


class ExperienceOut(BaseModel):
    id: str
    entry_type: str
    title: str
    organization: str
    start_date: str
    end_date: str
    is_current: bool
    description: str
    tech_stack: list[str]
    url: str


class PreferenceOut(BaseModel):
    opportunity_types: list[str]
    employment_preference: str
    work_modes: list[str]
    remote_flexibility: str
    preferred_countries: list[str]
    preferred_cities: list[str]
    preferred_regions: list[str]
    compensation_currency: str
    compensation_min: float | None = None
    compensation_preferred: float | None = None
    compensation_unit: str
    compensation_by_type: dict[str, Any]
    compensation_negotiable: bool
    internship_durations: list[str]
    organization_preferences: list[str]
    preferred_sources: list[str]
    additional_flags: list[str]
    custom_preferences: list[str]


class ProfileResponse(BaseModel):
    user_id: str
    email: str
    full_name: str
    onboarding_completed: bool
    profile: ProfileCoreOut
    skills: list[SkillOut]
    education: list[EducationOut]
    experience: list[ExperienceOut]
    preferences: PreferenceOut


class ProfileCoreUpdate(BaseModel):
    full_name: str | None = Field(default=None, max_length=255)
    headline: str | None = Field(default=None, max_length=255)
    current_status: str | None = Field(default=None, max_length=64)
    experience_years: int | None = Field(default=None, ge=0, le=60)
    experience_months: int | None = Field(default=None, ge=0, le=11)
    preferred_opportunity_level: str | None = Field(default=None, max_length=64)
    country: str | None = Field(default=None, max_length=120)
    city: str | None = Field(default=None, max_length=120)
    work_authorizations: list[str] | None = None
    primary_domains: list[str] | None = None
    secondary_domains: list[str] | None = None
    custom_domains: list[str] | None = None
    github_url: str | None = Field(default=None, max_length=512)
    linkedin_url: str | None = Field(default=None, max_length=512)
    portfolio_url: str | None = Field(default=None, max_length=512)
    website_url: str | None = Field(default=None, max_length=512)
    availability: str | None = Field(default=None, max_length=64)
    availability_custom_date: str | None = Field(default=None, max_length=32)


class PreferencesUpdate(BaseModel):
    opportunity_types: list[str] | None = None
    employment_preference: str | None = None
    work_modes: list[str] | None = None
    remote_flexibility: str | None = None
    preferred_countries: list[str] | None = None
    preferred_cities: list[str] | None = None
    preferred_regions: list[str] | None = None
    compensation: CompensationInput | None = None
    internship_durations: list[str] | None = None
    organization_preferences: list[str] | None = None
    preferred_sources: list[str] | None = None
    additional_flags: list[str] | None = None
    custom_preferences: list[str] | None = None


class ProfileUpdateRequest(BaseModel):
    profile: ProfileCoreUpdate | None = None
    skills: list[SkillItemInput] | None = None
    education: list[EducationItemInput] | None = None
    experience: list[ExperienceItemInput] | None = None
    preferences: PreferencesUpdate | None = None
