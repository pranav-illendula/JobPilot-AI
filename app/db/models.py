"""SQLAlchemy 2.x ORM models for all 21 AI CAREER MATCH tables."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, UTCDateTime, utc_now


def _uuid_str() -> str:
    return str(uuid.uuid4())


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True, index=True)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    onboarding_completed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    oauth_provider: Mapped[str | None] = mapped_column(String(50), nullable=True)
    oauth_subject: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=utc_now, onupdate=utc_now
    )

    revoked_tokens: Mapped[list["RevokedToken"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    onboarding_response: Mapped["OnboardingResponse | None"] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan", passive_deletes=True
    )
    candidate_profile: Mapped["CandidateProfile | None"] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan", passive_deletes=True
    )
    candidate_skills: Mapped[list["CandidateSkill"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    education_entries: Mapped[list["Education"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    experience_entries: Mapped[list["Experience"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    preference: Mapped["Preference | None"] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan", passive_deletes=True
    )
    match_results: Mapped[list["MatchResult"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    saved_jobs: Mapped[list["SavedJob"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    applications: Mapped[list["Application"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    uploaded_resumes: Mapped[list["UploadedResume"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    tailored_resumes: Mapped[list["TailoredResume"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    api_keys: Mapped[list["UserApiKey"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    notifications: Mapped[list["Notification"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    notification_preference: Mapped["NotificationPreference | None"] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan", passive_deletes=True
    )


class RevokedToken(Base):
    __tablename__ = "revoked_tokens"

    jti: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, index=True)

    user: Mapped["User"] = relationship(back_populates="revoked_tokens")


class OnboardingResponse(Base):
    __tablename__ = "onboarding_responses"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    answers_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    current_step: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    is_completed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=utc_now, onupdate=utc_now
    )

    user: Mapped["User"] = relationship(back_populates="onboarding_response")


class CandidateProfile(Base):
    __tablename__ = "candidate_profiles"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    headline: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    current_status: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    experience_years: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    experience_months: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    preferred_opportunity_level: Mapped[str] = mapped_column(
        String(64), nullable=False, default="No preference"
    )
    country: Mapped[str] = mapped_column(String(120), nullable=False, default="India")
    city: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    work_authorizations_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    primary_domains_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    secondary_domains_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    custom_domains_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    searchable_representation: Mapped[str] = mapped_column(Text, nullable=False, default="")
    search_configuration_json: Mapped[dict[str, Any]] = mapped_column(
        JSON, nullable=False, default=dict
    )
    eligibility_constraints_json: Mapped[dict[str, Any]] = mapped_column(
        JSON, nullable=False, default=dict
    )
    github_url: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    linkedin_url: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    portfolio_url: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    website_url: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    availability: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    availability_custom_date: Mapped[str | None] = mapped_column(String(32), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=utc_now, onupdate=utc_now
    )

    user: Mapped["User"] = relationship(back_populates="candidate_profile")


class Skill(Base):
    __tablename__ = "skills"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    normalized_name: Mapped[str] = mapped_column(
        String(120), nullable=False, unique=True, index=True
    )
    category: Mapped[str] = mapped_column(String(64), nullable=False, default="other")


class CandidateSkill(Base):
    __tablename__ = "candidate_skills"
    __table_args__ = (UniqueConstraint("user_id", "skill_id", name="uq_candidate_skills_user_skill"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    skill_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("skills.id", ondelete="CASCADE"), nullable=False
    )
    proficiency: Mapped[str] = mapped_column(String(32), nullable=False, default="Intermediate")
    source: Mapped[str] = mapped_column(String(32), nullable=False, default="onboarding")

    user: Mapped["User"] = relationship(back_populates="candidate_skills")
    skill: Mapped["Skill"] = relationship()


class Education(Base):
    __tablename__ = "education"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    highest_qualification: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    degree: Mapped[str] = mapped_column(String(150), nullable=False, default="")
    specialization: Mapped[str] = mapped_column(String(150), nullable=False, default="")
    institution: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    graduation_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    current_academic_year: Mapped[str | None] = mapped_column(String(64), nullable=True)
    gpa_or_percentage: Mapped[float | None] = mapped_column(Float, nullable=True)
    gpa_scale: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    user: Mapped["User"] = relationship(back_populates="education_entries")


class Experience(Base):
    __tablename__ = "experience"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    entry_type: Mapped[str] = mapped_column(String(48), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    organization: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    start_date: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    end_date: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    tech_stack_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    url: Mapped[str] = mapped_column(String(512), nullable=False, default="")

    user: Mapped["User"] = relationship(back_populates="experience_entries")


class Preference(Base):
    __tablename__ = "preferences"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    opportunity_types_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    employment_preference: Mapped[str] = mapped_column(String(32), nullable=False, default="Flexible")
    work_modes_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    remote_flexibility: Mapped[str] = mapped_column(String(64), nullable=False, default="any")
    preferred_countries_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    preferred_cities_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    preferred_regions_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    compensation_currency: Mapped[str] = mapped_column(String(12), nullable=False, default="INR")
    compensation_min: Mapped[float | None] = mapped_column(Float, nullable=True)
    compensation_preferred: Mapped[float | None] = mapped_column(Float, nullable=True)
    compensation_unit: Mapped[str] = mapped_column(String(32), nullable=False, default="annual")
    compensation_by_type_json: Mapped[dict[str, Any]] = mapped_column(
        JSON, nullable=False, default=dict
    )
    compensation_negotiable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    internship_durations_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    organization_preferences_json: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=list
    )
    preferred_sources_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    additional_flags_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    custom_preferences_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)

    user: Mapped["User"] = relationship(back_populates="preference")


class Company(Base):
    __tablename__ = "companies"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    normalized_name: Mapped[str] = mapped_column(
        String(255), nullable=False, unique=True, index=True
    )
    website: Mapped[str] = mapped_column(String(512), nullable=False, default="Unavailable")
    organization_type: Mapped[str] = mapped_column(String(64), nullable=False, default="Unavailable")


class JobSource(Base):
    __tablename__ = "job_sources"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    source_key: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    display_name: Mapped[str] = mapped_column(String(128), nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    requires_api_key: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    last_run_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_status: Mapped[str] = mapped_column(String(32), nullable=False, default="never")
    last_error: Mapped[str] = mapped_column(Text, nullable=False, default="")


class JobListing(Base):
    __tablename__ = "job_listings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    external_job_id: Mapped[str] = mapped_column(
        String(64), nullable=False, unique=True, index=True
    )
    company_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    source_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("job_sources.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    company_name: Mapped[str] = mapped_column(String(255), nullable=False)
    company_website: Mapped[str] = mapped_column(String(512), nullable=False, default="Unavailable")
    description: Mapped[str] = mapped_column(Text, nullable=False)
    description_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    technical_domain: Mapped[str] = mapped_column(
        String(120), nullable=False, default="Unavailable", index=True
    )
    opportunity_type: Mapped[str] = mapped_column(
        String(64), nullable=False, default="Unavailable", index=True
    )
    employment_arrangement: Mapped[str] = mapped_column(
        String(64), nullable=False, default="Unavailable"
    )
    experience_level: Mapped[str] = mapped_column(
        String(48), nullable=False, default="Unavailable", index=True
    )
    experience_requirement: Mapped[str] = mapped_column(
        String(120), nullable=False, default="Unavailable"
    )
    min_experience_years: Mapped[float | None] = mapped_column(Float, nullable=True)
    education_requirement: Mapped[str] = mapped_column(
        String(255), nullable=False, default="Unavailable"
    )
    location: Mapped[str] = mapped_column(String(255), nullable=False, default="Unavailable")
    country: Mapped[str] = mapped_column(String(120), nullable=False, default="Unavailable")
    work_mode: Mapped[str] = mapped_column(String(32), nullable=False, default="Unavailable")
    remote_scope: Mapped[str] = mapped_column(String(48), nullable=False, default="Unavailable")
    work_authorization_required: Mapped[str] = mapped_column(
        String(255), nullable=False, default="Unavailable"
    )
    cgpa_cutoff: Mapped[float | None] = mapped_column(Float, nullable=True)
    compensation_text: Mapped[str] = mapped_column(
        String(120), nullable=False, default="Unavailable"
    )
    compensation_min_normalized: Mapped[float | None] = mapped_column(Float, nullable=True)
    compensation_max_normalized: Mapped[float | None] = mapped_column(Float, nullable=True)
    currency: Mapped[str] = mapped_column(String(16), nullable=False, default="Unavailable")
    internship_duration: Mapped[str] = mapped_column(
        String(64), nullable=False, default="Unavailable"
    )
    duration_months: Mapped[float | None] = mapped_column(Float, nullable=True)
    application_deadline: Mapped[datetime | None] = mapped_column(
        UTCDateTime, nullable=True, index=True
    )
    deadline_text: Mapped[str] = mapped_column(String(64), nullable=False, default="Unavailable")
    posting_date: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True, index=True)
    posting_date_text: Mapped[str] = mapped_column(
        String(64), nullable=False, default="Unavailable"
    )
    source_platform: Mapped[str] = mapped_column(String(64), nullable=False)
    original_application_url: Mapped[str] = mapped_column(String(1024), nullable=False)
    canonical_url: Mapped[str] = mapped_column(String(1024), nullable=False, index=True)
    alternative_urls_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    is_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    verification_notes: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    last_verified_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utc_now)
    listing_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="Active", index=True
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=utc_now, onupdate=utc_now
    )

    company: Mapped["Company"] = relationship()
    source: Mapped["JobSource"] = relationship()
    job_skills: Mapped[list["JobSkill"]] = relationship(
        back_populates="job", cascade="all, delete-orphan", passive_deletes=True
    )


class JobSkill(Base):
    __tablename__ = "job_skills"
    __table_args__ = (
        UniqueConstraint(
            "job_id", "skill_id", "requirement_type", name="uq_job_skills_job_skill_req"
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    job_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("job_listings.id", ondelete="CASCADE"), nullable=False, index=True
    )
    skill_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("skills.id", ondelete="CASCADE"), nullable=False
    )
    requirement_type: Mapped[str] = mapped_column(String(16), nullable=False)

    job: Mapped["JobListing"] = relationship(back_populates="job_skills")
    skill: Mapped["Skill"] = relationship()


class MatchResult(Base):
    __tablename__ = "match_results"
    __table_args__ = (UniqueConstraint("user_id", "job_id", name="uq_match_results_user_job"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    job_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("job_listings.id", ondelete="CASCADE"), nullable=False, index=True
    )
    overall_score: Mapped[float] = mapped_column(Float, nullable=False, index=True)
    match_band: Mapped[str] = mapped_column(String(32), nullable=False)
    skills_score: Mapped[float] = mapped_column(Float, nullable=False)
    domain_score: Mapped[float] = mapped_column(Float, nullable=False)
    experience_eligibility_score: Mapped[float] = mapped_column(Float, nullable=False)
    location_work_mode_score: Mapped[float] = mapped_column(Float, nullable=False)
    compensation_score: Mapped[float] = mapped_column(Float, nullable=False)
    education_score: Mapped[float] = mapped_column(Float, nullable=False)
    availability_duration_score: Mapped[float] = mapped_column(Float, nullable=False)
    organization_score: Mapped[float] = mapped_column(Float, nullable=False)
    semantic_similarity_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    hard_eligibility_passed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    eligibility_status: Mapped[str] = mapped_column(String(32), nullable=False, default="Eligible")
    eligibility_assessment_json: Mapped[dict[str, Any]] = mapped_column(
        JSON, nullable=False, default=dict
    )
    match_explanation: Mapped[str] = mapped_column(Text, nullable=False, default="")
    matching_skills_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    missing_required_skills_json: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=list
    )
    missing_preferred_skills_json: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=list
    )
    fresher_suitability: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    potential_concerns_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    recommended_preparation_json: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=list
    )
    is_dismissed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    computed_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utc_now)

    user: Mapped["User"] = relationship(back_populates="match_results")
    job: Mapped["JobListing"] = relationship()


class SavedJob(Base):
    __tablename__ = "saved_jobs"
    __table_args__ = (UniqueConstraint("user_id", "job_id", name="uq_saved_jobs_user_job"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    job_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("job_listings.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utc_now)

    user: Mapped["User"] = relationship(back_populates="saved_jobs")
    job: Mapped["JobListing"] = relationship()


class Application(Base):
    __tablename__ = "applications"
    __table_args__ = (UniqueConstraint("user_id", "job_id", name="uq_applications_user_job"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    job_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("job_listings.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="Saved")
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    tailored_resume_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("tailored_resumes.id", ondelete="SET NULL"), nullable=True
    )
    applied_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    next_follow_up_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=utc_now, onupdate=utc_now
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utc_now)

    user: Mapped["User"] = relationship(back_populates="applications")
    job: Mapped["JobListing"] = relationship()
    tailored_resume: Mapped["TailoredResume | None"] = relationship()


class UploadedResume(Base):
    __tablename__ = "uploaded_resumes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_type: Mapped[str] = mapped_column(String(16), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    storage_path: Mapped[str] = mapped_column(String(512), nullable=False)
    sha256_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    consent_accepted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    consent_accepted_at: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=utc_now
    )
    raw_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    extracted_data_json: Mapped[dict[str, Any]] = mapped_column(
        JSON, nullable=False, default=dict
    )
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utc_now)

    user: Mapped["User"] = relationship(back_populates="uploaded_resumes")
    tailored_versions: Mapped[list["TailoredResume"]] = relationship(
        back_populates="uploaded_resume", cascade="all, delete-orphan", passive_deletes=True
    )


class TailoredResume(Base):
    __tablename__ = "tailored_resumes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    uploaded_resume_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("uploaded_resumes.id", ondelete="CASCADE"), nullable=False
    )
    job_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("job_listings.id", ondelete="CASCADE"), nullable=False
    )
    generation_mode: Mapped[str] = mapped_column(String(32), nullable=False)
    recommendations_json: Mapped[list[Any]] = mapped_column(JSON, nullable=False, default=list)
    tailored_content_json: Mapped[dict[str, Any]] = mapped_column(
        JSON, nullable=False, default=dict
    )
    diff_summary_json: Mapped[list[Any]] = mapped_column(JSON, nullable=False, default=list)
    truthfulness_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    review_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="pending_review"
    )
    approved_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    pdf_path: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    docx_path: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utc_now)

    user: Mapped["User"] = relationship(back_populates="tailored_resumes")
    uploaded_resume: Mapped["UploadedResume"] = relationship(back_populates="tailored_versions")
    job: Mapped["JobListing"] = relationship()


class UserApiKey(Base):
    __tablename__ = "user_api_keys"
    __table_args__ = (UniqueConstraint("user_id", "provider", name="uq_user_api_keys_user_provider"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    encrypted_key: Mapped[str] = mapped_column(Text, nullable=False)
    key_hint: Mapped[str] = mapped_column(String(16), nullable=False)
    use_for_tailoring: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=utc_now, onupdate=utc_now
    )

    user: Mapped["User"] = relationship(back_populates="api_keys")


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (UniqueConstraint("user_id", "dedup_key", name="uq_notifications_user_dedup"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    job_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("job_listings.id", ondelete="SET NULL"), nullable=True
    )
    dedup_key: Mapped[str] = mapped_column(String(128), nullable=False)
    is_read: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    email_sent: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utc_now)

    user: Mapped["User"] = relationship(back_populates="notifications")
    job: Mapped["JobListing | None"] = relationship()


class NotificationPreference(Base):
    __tablename__ = "notification_preferences"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    daily_discovery_freq: Mapped[str] = mapped_column(String(16), nullable=False, default="daily")
    weekly_summary_freq: Mapped[str] = mapped_column(String(16), nullable=False, default="weekly")
    high_match_freq: Mapped[str] = mapped_column(String(16), nullable=False, default="realtime")
    deadline_reminder_freq: Mapped[str] = mapped_column(
        String(16), nullable=False, default="daily"
    )
    application_followup_freq: Mapped[str] = mapped_column(
        String(16), nullable=False, default="daily"
    )
    email_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    high_match_min_score: Mapped[float] = mapped_column(Float, nullable=False, default=85.0)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=utc_now, onupdate=utc_now
    )

    user: Mapped["User"] = relationship(back_populates="notification_preference")
