"""Pydantic schemas for resume upload, comparison, tailoring, export, and user API keys."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


class UploadedResumeOut(BaseModel):
    id: str
    user_id: str
    original_filename: str
    file_type: str
    file_size_bytes: int
    sha256_hash: str
    consent_accepted: bool
    consent_accepted_at: datetime
    raw_text: str
    extracted_data: dict[str, Any] = Field(default_factory=dict)
    is_primary: bool
    created_at: datetime


class ResumeListResponse(BaseModel):
    resumes: list[UploadedResumeOut] = Field(default_factory=list)


class ResumeDeleteResponse(BaseModel):
    deleted: bool
    resume_id: str


class ResumeComparisonOut(BaseModel):
    resume_id: str
    matched_skills: list[str] = Field(default_factory=list)
    resume_only_skills: list[str] = Field(default_factory=list)
    profile_only_skills: list[str] = Field(default_factory=list)
    education_diff: dict[str, Any] = Field(default_factory=dict)
    experience_diff: dict[str, Any] = Field(default_factory=dict)


class TailorResumeRequest(BaseModel):
    job_id: str = Field(min_length=1, max_length=64)
    mode: Literal["local", "external_llm"] = "local"
    provider: Literal["gemini", "openai", "anthropic"] | None = None


class TailorReviewRequest(BaseModel):
    action: Literal["approve", "reject"]


class TailoredResumeOut(BaseModel):
    id: str
    user_id: str
    uploaded_resume_id: str
    job_id: str
    generation_mode: str
    recommendations: list[Any] = Field(default_factory=list)
    tailored_content: dict[str, Any] = Field(default_factory=dict)
    diff_summary: list[Any] = Field(default_factory=list)
    truthfulness_verified: bool
    review_status: str
    approved_at: datetime | None = None
    has_pdf: bool = False
    has_docx: bool = False
    created_at: datetime


class ApiKeyUpsertRequest(BaseModel):
    provider: Literal["gemini", "openai", "anthropic"]
    api_key: str = Field(min_length=8, max_length=512)
    use_for_tailoring: bool = True

    @field_validator("api_key")
    @classmethod
    def _validate_api_key(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 8:
            raise ValueError("API key must be at least 8 characters long.")
        return cleaned


class ApiKeyOut(BaseModel):
    id: str
    provider: str
    key_hint: str
    use_for_tailoring: bool
    created_at: datetime
    updated_at: datetime


class ApiKeyListResponse(BaseModel):
    keys: list[ApiKeyOut] = Field(default_factory=list)


class ApiKeyDeleteResponse(BaseModel):
    deleted: bool
    provider: str
