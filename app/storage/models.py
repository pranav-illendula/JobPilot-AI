"""Pydantic domain models for AI JobAgent."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class ApplicationStatus(str, Enum):
    NOT_REVIEWED = "Not Reviewed"
    INTERESTED = "Interested"
    APPLIED = "Applied"
    ASSESSMENT = "Assessment"
    INTERVIEW = "Interview"
    REJECTED = "Rejected"
    SELECTED = "Selected"
    NOT_INTERESTED = "Not Interested"


class ListingStatus(str, Enum):
    ACTIVE = "Active"
    NEEDS_VERIFICATION = "Needs Verification"
    EXPIRED = "Expired"
    CLOSED = "Closed"
    EXCLUDED = "Excluded"


class MatchClassification(str, Enum):
    STRONG_MATCH = "Strong Match"
    STRETCH_OPPORTUNITY = "Stretch Opportunity"
    LOW_MATCH = "Low Match"
    INELIGIBLE = "Ineligible"


class EligibilityStatus(str, Enum):
    ELIGIBLE = "Eligible"
    NOT_ELIGIBLE = "Not eligible"
    UNCLEAR = "Eligibility unclear"


class RemoteEligibility(str, Enum):
    VERIFIED_INDIA = "Verified Remote (India Eligible)"
    UNCLEAR = "Needs Confirmation"
    INELIGIBLE = "Not Remote / Location Restricted"


class StipendLabel(str, Enum):
    PAID = "Paid"
    UNPAID = "Unpaid"
    NOT_DISCLOSED = "Stipend not disclosed"


class RawJobListing(BaseModel):
    """Unprocessed listing returned by a discovery source adapter."""

    source_name: str
    organization: str
    title: str
    url: str
    apply_url: str = ""
    location_text: str = ""
    work_mode_text: str = ""
    stipend_text: str = ""
    duration_text: str = ""
    schedule_text: str = ""
    date_posted: str = ""
    deadline_text: str = ""
    description: str = ""
    organization_category: str = "Private"
    opportunity_type: str = "Internship"
    raw_metadata: dict[str, Any] = Field(default_factory=dict)


class ParsedJobDetails(BaseModel):
    """Structured fields extracted from a raw listing."""

    technical_domain: str = "Artificial Intelligence / Machine Learning"
    opportunity_type: str = "Internship"
    organization_category: str = "Private"
    country: str = "India"
    remote_eligibility: RemoteEligibility = RemoteEligibility.UNCLEAR
    remote_evidence: str = ""
    work_mode: str = "Unknown"
    stipend_label: StipendLabel = StipendLabel.NOT_DISCLOSED
    stipend_amount: str = ""
    duration: str = "Not specified"
    duration_months: float | None = None
    part_time_full_time: str = "Not specified"
    date_posted: str = ""
    application_deadline: str = ""
    deadline_urgency: str = "Normal"
    required_academic_year: str = "Not specified"
    required_degree_branch: str = "Not specified"
    cgpa_cutoff: float | None = None
    nationality_requirement: str = "Not specified"
    document_requirements: list[str] = Field(default_factory=list)
    essential_skills: list[str] = Field(default_factory=list)
    preferred_skills: list[str] = Field(default_factory=list)
    is_open: bool = True
    summary: str = ""


class ScoreBreakdown(BaseModel):
    """Explainable 0-100 scoring breakdown."""

    technical_match_score: float = 0.0
    eligibility_score: float = 0.0
    role_relevance_score: float = 0.0
    organization_score: float = 0.0
    stipend_score: float = 0.0
    deadline_score: float = 0.0
    overall_score: float = 0.0
    classification: MatchClassification = MatchClassification.LOW_MATCH
    matching_skills: list[str] = Field(default_factory=list)
    missing_essential_skills: list[str] = Field(default_factory=list)
    missing_preferred_skills: list[str] = Field(default_factory=list)
    relevant_projects: list[str] = Field(default_factory=list)
    cgpa_eligibility: EligibilityStatus = EligibilityStatus.ELIGIBLE
    academic_year_eligibility: EligibilityStatus = EligibilityStatus.ELIGIBLE
    nationality_eligibility: EligibilityStatus = EligibilityStatus.ELIGIBLE
    overall_eligibility: EligibilityStatus = EligibilityStatus.ELIGIBLE
    eligibility_warnings: list[str] = Field(default_factory=list)
    explanation: str = ""


class JobRecord(BaseModel):
    """Complete master tracker record persisted in SQLite & Google Sheets."""

    job_id: str
    organization: str
    internship_title: str
    opportunity_type: str = "Internship"
    technical_domain: str = "Artificial Intelligence / Machine Learning"
    organization_category: str = "Private"
    country: str = "India"
    remote_eligibility: str = RemoteEligibility.UNCLEAR.value
    work_mode: str = "Remote"
    stipend: str = "Stipend not disclosed"
    duration: str = "Not specified"
    part_time_full_time: str = "Not specified"
    date_posted: str = ""
    application_deadline: str = ""
    deadline_urgency: str = "Normal"
    application_status: str = ApplicationStatus.NOT_REVIEWED.value
    required_academic_year: str = "Not specified"
    required_degree_branch: str = "Not specified"
    cgpa_cutoff: str = "Not specified"
    my_cgpa_eligibility: str = EligibilityStatus.ELIGIBLE.value
    nationality_eligibility: str = EligibilityStatus.ELIGIBLE.value
    document_requirements: str = "None specified"
    essential_skills: str = ""
    preferred_skills: str = ""
    matching_skills: str = ""
    missing_skills: str = ""
    relevant_projects: str = ""
    technical_match_score: float = 0.0
    eligibility_score: float = 0.0
    role_relevance_score: float = 0.0
    organization_score: float = 0.0
    stipend_score: float = 0.0
    deadline_score: float = 0.0
    overall_score: float = 0.0
    match_classification: str = MatchClassification.LOW_MATCH.value
    match_explanation: str = ""
    direct_application_link: str = ""
    official_source_link: str = ""
    alternative_source_links: str = ""
    resume_pdf_link: str = ""
    resume_latex_source_link: str = ""
    date_discovered: str = Field(default_factory=utc_now_iso)
    last_verified_date: str = Field(default_factory=utc_now_iso)
    listing_status: str = ListingStatus.ACTIVE.value
    additional_notes: str = ""
    description_hash: str = ""
    raw_description: str = ""

    def to_sheet_row(self) -> list[Any]:
        """Serialize into the exact 45-column Google Sheets row order."""
        return [
            self.job_id,
            self.organization,
            self.internship_title,
            self.opportunity_type,
            self.technical_domain,
            self.organization_category,
            self.country,
            self.remote_eligibility,
            self.work_mode,
            self.stipend,
            self.duration,
            self.part_time_full_time,
            self.date_posted,
            self.application_deadline,
            self.deadline_urgency,
            self.application_status,
            self.required_academic_year,
            self.required_degree_branch,
            self.cgpa_cutoff,
            self.my_cgpa_eligibility,
            self.nationality_eligibility,
            self.document_requirements,
            self.essential_skills,
            self.preferred_skills,
            self.matching_skills,
            self.missing_skills,
            self.relevant_projects,
            round(self.technical_match_score, 2),
            round(self.eligibility_score, 2),
            round(self.role_relevance_score, 2),
            round(self.organization_score, 2),
            round(self.stipend_score, 2),
            round(self.deadline_score, 2),
            round(self.overall_score, 2),
            self.match_classification,
            self.match_explanation,
            self.direct_application_link,
            self.official_source_link,
            self.alternative_source_links,
            self.resume_pdf_link,
            self.resume_latex_source_link,
            self.date_discovered,
            self.last_verified_date,
            self.listing_status,
            self.additional_notes,
        ]


SHEET_HEADERS = [
    "Job ID",
    "Organization",
    "Internship title",
    "Opportunity type",
    "Technical domain",
    "Organization category",
    "Country",
    "Remote eligibility",
    "Work mode",
    "Stipend",
    "Duration",
    "Part-time/full-time",
    "Date posted",
    "Application deadline",
    "Deadline urgency",
    "Application status",
    "Required academic year",
    "Required degree/branch",
    "CGPA cutoff",
    "My CGPA eligibility",
    "Nationality eligibility",
    "Document requirements",
    "Essential skills",
    "Preferred skills",
    "Matching skills",
    "Missing skills",
    "Relevant projects",
    "Technical match score",
    "Eligibility score",
    "Role relevance score",
    "Organization score",
    "Stipend score",
    "Deadline score",
    "Overall score",
    "Match classification",
    "Match explanation",
    "Direct application link",
    "Official source link",
    "Alternative source links",
    "Resume PDF link",
    "Resume LaTeX source link",
    "Date discovered",
    "Last verified date",
    "Listing status",
    "Additional notes",
]
