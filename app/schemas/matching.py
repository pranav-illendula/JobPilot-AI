"""Pydantic schemas for hybrid AI matching and eligibility assessment (R5)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class EligibilityAssessmentOut(BaseModel):
    passed: bool
    status: str  # "Eligible" | "Ineligible" | "Needs Review"
    failures: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    checks: dict[str, Any] = Field(default_factory=dict)


class ComponentScoresOut(BaseModel):
    technical_skills: float
    domain_relevance: float
    experience_eligibility: float
    location_work_mode: float
    compensation: float
    education: float
    availability_duration: float
    organization_preferences: float
    semantic_similarity: float


class MatchResultOut(BaseModel):
    id: str
    job_id: str
    external_job_id: str
    job_title: str
    company_name: str
    overall_score: float
    match_band: str
    component_scores: ComponentScoresOut
    hard_eligibility_passed: bool
    eligibility_status: str
    eligibility_assessment: EligibilityAssessmentOut
    match_explanation: str
    matching_skills: list[str] = Field(default_factory=list)
    missing_skills: list[str] = Field(default_factory=list)
    missing_required_skills: list[str] = Field(default_factory=list)
    missing_preferred_skills: list[str] = Field(default_factory=list)
    fresher_suitability: str
    potential_concerns: list[str] = Field(default_factory=list)
    recommended_preparation: list[str] = Field(default_factory=list)
    is_dismissed: bool = False
    computed_at: datetime


class RecomputeMatchesResponse(BaseModel):
    recomputed_count: int
    eligible_count: int
    ineligible_count: int
    matches: list[MatchResultOut] = Field(default_factory=list)
