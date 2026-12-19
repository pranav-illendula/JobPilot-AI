"""Pydantic schemas for dashboard summary, job feed, job detail, and save/dismiss actions (R6)."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.applications import ApplicationOut
from app.schemas.matching import MatchResultOut


class DashboardSummaryOut(BaseModel):
    """Dashboard overview counts scoped to the authenticated onboarded candidate."""

    total_relevant: int
    excellent: int
    strong: int
    stretch: int
    ineligible_count: int
    newly_discovered: int
    upcoming_deadlines: int
    saved_count: int
    applied_count: int
    unread_notifications: int


class JobSkillOut(BaseModel):
    """Skill requirement extracted for a job listing."""

    name: str
    requirement_type: str


class JobCardOut(BaseModel):
    """Job listing feed card combined with candidate-scoped match, save, and application state."""

    id: str
    external_job_id: str
    title: str
    company_name: str
    company_website: str
    company_type: str
    technical_domain: str
    opportunity_type: str
    employment_arrangement: str
    experience_level: str
    experience_requirement: str
    location: str
    country: str
    work_mode: str
    remote_scope: str
    compensation_text: str
    compensation_min_normalized: float | None = None
    compensation_max_normalized: float | None = None
    currency: str
    internship_duration: str
    duration_months: float | None = None
    application_deadline: datetime | None = None
    deadline_text: str
    posting_date: datetime | None = None
    posting_date_text: str
    source_platform: str
    original_application_url: str
    is_verified: bool
    listing_status: str
    overall_score: float
    match_band: str
    hard_eligibility_passed: bool
    eligibility_status: str
    is_saved: bool
    is_dismissed: bool
    application_status: str | None = None
    created_at: datetime


class JobFeedResponse(BaseModel):
    """Paginated job feed response."""

    items: list[JobCardOut] = Field(default_factory=list)
    total: int
    page: int
    page_size: int


class JobDetailOut(BaseModel):
    """Full job listing details with 8-part match breakdown and candidate tracking state."""

    id: str
    external_job_id: str
    title: str
    company_name: str
    company_website: str
    company_type: str
    description: str
    technical_domain: str
    opportunity_type: str
    employment_arrangement: str
    experience_level: str
    experience_requirement: str
    min_experience_years: float | None = None
    education_requirement: str
    location: str
    country: str
    work_mode: str
    remote_scope: str
    work_authorization_required: str
    cgpa_cutoff: float | None = None
    compensation_text: str
    compensation_min_normalized: float | None = None
    compensation_max_normalized: float | None = None
    currency: str
    internship_duration: str
    duration_months: float | None = None
    application_deadline: datetime | None = None
    deadline_text: str
    posting_date: datetime | None = None
    posting_date_text: str
    source_platform: str
    original_application_url: str
    canonical_url: str
    alternative_urls: list[str] = Field(default_factory=list)
    is_verified: bool
    verification_notes: str
    last_verified_at: datetime
    listing_status: str
    skills: list[JobSkillOut] = Field(default_factory=list)
    match_breakdown: MatchResultOut
    is_saved: bool
    is_dismissed: bool
    application: ApplicationOut | None = None
    created_at: datetime
    updated_at: datetime


class JobActionResponse(BaseModel):
    """Response returned by save, unsave, dismiss, and undismiss job actions."""

    job_id: str
    is_saved: bool
    is_dismissed: bool
    application_status: str | None = None
