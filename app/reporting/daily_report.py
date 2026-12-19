"""Daily report generator calculating all 13 required summary metrics and top 10 listings."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from zoneinfo import ZoneInfo

from app.storage.models import JobRecord, ListingStatus, MatchClassification


@dataclass
class DailyReportData:
    report_date_str: str
    total_discovered: int
    newly_discovered: int
    verified_open: int
    strong_matches: int
    stretch_opportunities: int
    research_and_gov: int
    paid_count: int
    unpaid_count: int
    urgent_deadlines: int
    top_10: list[JobRecord] = field(default_factory=list)
    eligibility_warnings: list[str] = field(default_factory=list)
    sheets_url: str = ""
    drive_resumes_url: str = ""
    errors: list[str] = field(default_factory=list)


def build_daily_report(
    all_jobs: list[JobRecord],
    total_discovered_today: int,
    newly_discovered_today: int,
    sheets_url: str = "",
    drive_resumes_url: str = "",
    errors: list[str] | None = None,
    timezone_name: str = "Asia/Kolkata",
) -> DailyReportData:
    """Compile daily summary statistics and top 10 opportunities."""
    now_ist = datetime.now(ZoneInfo(timezone_name))
    date_str = now_ist.strftime("%d %B %Y")

    active = sorted(
        [j for j in all_jobs if j.listing_status == ListingStatus.ACTIVE.value],
        key=lambda x: x.overall_score,
        reverse=True,
    )
    strong = [j for j in active if j.match_classification == MatchClassification.STRONG_MATCH.value]
    stretch = [j for j in active if j.match_classification == MatchClassification.STRETCH_OPPORTUNITY.value]
    research_gov = [
        j for j in active
        if j.organization_category.lower() in {"government", "academic"}
        or "research" in j.opportunity_type.lower()
        or "fellow" in j.opportunity_type.lower()
    ]
    paid = [
        j for j in active
        if j.stipend and j.stipend.lower() not in {"unpaid", "stipend not disclosed"}
    ]
    unpaid = [j for j in active if j.stipend.lower() == "unpaid"]
    urgent = [j for j in active if "urgent" in (j.deadline_urgency or "").lower()]

    warnings: list[str] = []
    for j in active[:20]:
        if j.my_cgpa_eligibility == "Not eligible" or j.nationality_eligibility == "Not eligible":
            warnings.append(
                f"{j.organization} - {j.internship_title}: CGPA={j.my_cgpa_eligibility}, Nationality={j.nationality_eligibility}"
            )
        elif j.additional_notes and ("warning" in j.additional_notes.lower() or "lor" in j.additional_notes.lower()):
            warnings.append(f"{j.organization} - {j.internship_title}: {j.additional_notes}")

    return DailyReportData(
        report_date_str=date_str,
        total_discovered=total_discovered_today,
        newly_discovered=newly_discovered_today,
        verified_open=len(active),
        strong_matches=len(strong),
        stretch_opportunities=len(stretch),
        research_and_gov=len(research_gov),
        paid_count=len(paid),
        unpaid_count=len(unpaid),
        urgent_deadlines=len(urgent),
        top_10=active[:10],
        eligibility_warnings=warnings[:15],
        sheets_url=sheets_url,
        drive_resumes_url=drive_resumes_url,
        errors=errors or [],
    )
