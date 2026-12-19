"""Pydantic schemas for candidate job application tracking (R6)."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from app.core.constants import APPLICATION_STATUSES


def _validate_application_status(value: str) -> str:
    cleaned = (value or "").strip()
    for allowed in APPLICATION_STATUSES:
        if cleaned.lower() == allowed.lower():
            return allowed
    raise ValueError(f"Invalid application status '{value}'. Allowed: {', '.join(APPLICATION_STATUSES)}")


class ApplicationCreateRequest(BaseModel):
    """Create or upsert an application record for a job listing."""

    job_id: str = Field(min_length=1)
    status: str = Field(default="Interested")
    notes: str = Field(default="", max_length=5000)
    tailored_resume_id: str | None = Field(default=None)
    next_follow_up_at: datetime | None = Field(default=None)

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: str) -> str:
        return _validate_application_status(value)


class ApplicationUpdateRequest(BaseModel):
    """Update status, notes, tailored resume attachment, or follow-up date."""

    status: str | None = Field(default=None)
    notes: str | None = Field(default=None, max_length=5000)
    tailored_resume_id: str | None = Field(default=None)
    next_follow_up_at: datetime | None = Field(default=None)

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _validate_application_status(value)


class ApplicationOut(BaseModel):
    """Serialized application tracking record enriched with job and match summary."""

    id: str
    user_id: str
    job_id: str
    external_job_id: str
    job_title: str
    company_name: str
    location: str
    work_mode: str
    opportunity_type: str
    original_application_url: str
    status: str
    notes: str
    tailored_resume_id: str | None = None
    applied_at: datetime | None = None
    next_follow_up_at: datetime | None = None
    overall_score: float | None = None
    match_band: str | None = None
    updated_at: datetime
    created_at: datetime


class ApplicationListResponse(BaseModel):
    """Paginated/filtered list of candidate applications."""

    items: list[ApplicationOut] = Field(default_factory=list)
    total: int
