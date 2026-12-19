"""Dashboard summary, multi-facet job feed filtering/sorting, and save/dismiss services (R6)."""

from __future__ import annotations

from datetime import timedelta
from typing import Literal

from fastapi import HTTPException, status
from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.db.base import utc_now
from app.db.models import (
    Application,
    Company,
    JobListing,
    JobSkill,
    MatchResult,
    Notification,
    SavedJob,
)
from app.schemas.jobs import (
    DashboardSummaryOut,
    JobActionResponse,
    JobCardOut,
    JobDetailOut,
    JobFeedResponse,
    JobSkillOut,
)
from app.services.application_service import application_to_out
from app.services.matching_service import (
    ensure_matches_for_user,
    match_result_to_schema,
    score_job_for_user,
)

SortByType = Literal[
    "highest_match",
    "latest_posted",
    "closest_deadline",
    "highest_compensation",
]


def get_dashboard_summary(db: Session, user_id: str) -> DashboardSummaryOut:
    """Compute dashboard summary counts after lazy-ensuring matches for active jobs."""
    ensure_matches_for_user(db, user_id)

    active_matches = list(
        db.scalars(
            select(MatchResult)
            .join(JobListing, MatchResult.job_id == JobListing.id)
            .where(
                MatchResult.user_id == user_id,
                JobListing.listing_status == "Active",
                MatchResult.is_dismissed.is_(False),
            )
        ).all()
    )

    total_relevant = len(active_matches)
    excellent = sum(1 for m in active_matches if m.overall_score >= 85.0)
    strong = sum(1 for m in active_matches if 75.0 <= m.overall_score < 85.0)
    stretch = sum(1 for m in active_matches if 55.0 <= m.overall_score < 75.0)
    ineligible_count = sum(1 for m in active_matches if not m.hard_eligibility_passed)

    now = utc_now()
    recent_cutoff = now - timedelta(days=7)
    deadline_cutoff = now + timedelta(days=7)

    newly_discovered = int(
        db.scalar(
            select(func.count(JobListing.id))
            .join(
                MatchResult,
                and_(
                    MatchResult.job_id == JobListing.id,
                    MatchResult.user_id == user_id,
                ),
            )
            .where(
                JobListing.listing_status == "Active",
                MatchResult.is_dismissed.is_(False),
                or_(
                    JobListing.created_at >= recent_cutoff,
                    JobListing.updated_at >= recent_cutoff,
                ),
            )
        )
        or 0
    )

    upcoming_deadlines = int(
        db.scalar(
            select(func.count(JobListing.id))
            .join(
                MatchResult,
                and_(
                    MatchResult.job_id == JobListing.id,
                    MatchResult.user_id == user_id,
                ),
            )
            .where(
                JobListing.listing_status == "Active",
                MatchResult.is_dismissed.is_(False),
                JobListing.application_deadline.is_not(None),
                JobListing.application_deadline >= now,
                JobListing.application_deadline <= deadline_cutoff,
            )
        )
        or 0
    )

    saved_count = int(
        db.scalar(select(func.count(SavedJob.id)).where(SavedJob.user_id == user_id)) or 0
    )
    applied_count = int(
        db.scalar(
            select(func.count(Application.id)).where(
                Application.user_id == user_id,
                Application.status != "Saved",
            )
        )
        or 0
    )
    unread_notifications = int(
        db.scalar(
            select(func.count(Notification.id)).where(
                Notification.user_id == user_id,
                Notification.is_read.is_(False),
            )
        )
        or 0
    )

    return DashboardSummaryOut(
        total_relevant=total_relevant,
        excellent=excellent,
        strong=strong,
        stretch=stretch,
        ineligible_count=ineligible_count,
        newly_discovered=newly_discovered,
        upcoming_deadlines=upcoming_deadlines,
        saved_count=saved_count,
        applied_count=applied_count,
        unread_notifications=unread_notifications,
    )


def list_job_feed(
    db: Session,
    user_id: str,
    *,
    opportunity_type: str | None = None,
    domain: str | None = None,
    location: str | None = None,
    work_mode: str | None = None,
    compensation_min: float | None = None,
    experience_level: str | None = None,
    match_score_min: float | None = None,
    band: str | None = None,
    company_type: str | None = None,
    verified_only: bool = False,
    eligible_only: bool = False,
    include_dismissed: bool = False,
    search: str | None = None,
    sort_by: SortByType = "highest_match",
    page: int = 1,
    page_size: int = 20,
) -> JobFeedResponse:
    """Query candidate-scored job feed with multi-facet filters and portable NULLS LAST sorting."""
    ensure_matches_for_user(db, user_id)

    stmt = (
        select(JobListing, Company, MatchResult, SavedJob, Application)
        .join(Company, JobListing.company_id == Company.id)
        .join(
            MatchResult,
            and_(
                MatchResult.job_id == JobListing.id,
                MatchResult.user_id == user_id,
            ),
        )
        .outerjoin(
            SavedJob,
            and_(
                SavedJob.job_id == JobListing.id,
                SavedJob.user_id == user_id,
            ),
        )
        .outerjoin(
            Application,
            and_(
                Application.job_id == JobListing.id,
                Application.user_id == user_id,
            ),
        )
        .where(JobListing.listing_status == "Active")
    )

    if not include_dismissed:
        stmt = stmt.where(MatchResult.is_dismissed.is_(False))
    if eligible_only:
        stmt = stmt.where(MatchResult.hard_eligibility_passed.is_(True))
    if verified_only:
        stmt = stmt.where(JobListing.is_verified.is_(True))

    if opportunity_type and opportunity_type.strip():
        stmt = stmt.where(
            func.lower(JobListing.opportunity_type) == opportunity_type.strip().lower()
        )
    if domain and domain.strip():
        stmt = stmt.where(func.lower(JobListing.technical_domain) == domain.strip().lower())
    if location and location.strip():
        loc_pat = f"%{location.strip()}%"
        stmt = stmt.where(
            or_(
                JobListing.location.ilike(loc_pat),
                JobListing.country.ilike(loc_pat),
            )
        )
    if work_mode and work_mode.strip():
        stmt = stmt.where(func.lower(JobListing.work_mode) == work_mode.strip().lower())
    if compensation_min is not None and compensation_min > 0:
        stmt = stmt.where(
            JobListing.compensation_min_normalized.is_not(None),
            JobListing.compensation_min_normalized >= compensation_min,
        )
    if experience_level and experience_level.strip():
        stmt = stmt.where(
            func.lower(JobListing.experience_level) == experience_level.strip().lower()
        )
    if match_score_min is not None:
        stmt = stmt.where(MatchResult.overall_score >= match_score_min)
    if band and band.strip():
        stmt = stmt.where(func.lower(MatchResult.match_band) == band.strip().lower())
    if company_type and company_type.strip():
        ct_low = company_type.strip().lower()
        ct_base = ct_low.rstrip("s")
        variants = {ct_low, ct_base, f"{ct_base}s"}
        stmt = stmt.where(func.lower(Company.organization_type).in_(variants))
    if search and search.strip():
        q = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                JobListing.title.ilike(q),
                JobListing.company_name.ilike(q),
                JobListing.description.ilike(q),
            )
        )

    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)

    if sort_by == "latest_posted":
        stmt = stmt.order_by(
            case((JobListing.posting_date.is_(None), 1), else_=0).asc(),
            JobListing.posting_date.desc(),
            JobListing.created_at.desc(),
            JobListing.id.asc(),
        )
    elif sort_by == "closest_deadline":
        stmt = stmt.order_by(
            case((JobListing.application_deadline.is_(None), 1), else_=0).asc(),
            JobListing.application_deadline.asc(),
            MatchResult.overall_score.desc(),
            JobListing.id.asc(),
        )
    elif sort_by == "highest_compensation":
        stmt = stmt.order_by(
            case((JobListing.compensation_min_normalized.is_(None), 1), else_=0).asc(),
            JobListing.compensation_min_normalized.desc(),
            MatchResult.overall_score.desc(),
            JobListing.id.asc(),
        )
    else:
        stmt = stmt.order_by(
            MatchResult.overall_score.desc(),
            JobListing.created_at.desc(),
            JobListing.id.asc(),
        )

    stmt = stmt.offset((page - 1) * page_size).limit(page_size)
    rows = db.execute(stmt).all()

    items = [
        JobCardOut(
            id=job.id,
            external_job_id=job.external_job_id,
            title=job.title,
            company_name=job.company_name,
            company_website=job.company_website,
            company_type=company.organization_type,
            technical_domain=job.technical_domain,
            opportunity_type=job.opportunity_type,
            employment_arrangement=job.employment_arrangement,
            experience_level=job.experience_level,
            experience_requirement=job.experience_requirement,
            location=job.location,
            country=job.country,
            work_mode=job.work_mode,
            remote_scope=job.remote_scope,
            compensation_text=job.compensation_text,
            compensation_min_normalized=job.compensation_min_normalized,
            compensation_max_normalized=job.compensation_max_normalized,
            currency=job.currency,
            internship_duration=job.internship_duration,
            duration_months=job.duration_months,
            application_deadline=job.application_deadline,
            deadline_text=job.deadline_text,
            posting_date=job.posting_date,
            posting_date_text=job.posting_date_text,
            source_platform=job.source_platform,
            original_application_url=job.original_application_url,
            is_verified=job.is_verified,
            listing_status=job.listing_status,
            overall_score=mr.overall_score,
            match_band=mr.match_band,
            hard_eligibility_passed=mr.hard_eligibility_passed,
            eligibility_status=mr.eligibility_status,
            is_saved=saved is not None,
            is_dismissed=mr.is_dismissed,
            application_status=app.status if app is not None else None,
            created_at=job.created_at,
        )
        for job, company, mr, saved, app in rows
    ]

    return JobFeedResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
    )


def get_job_detail(db: Session, user_id: str, job_id: str) -> JobDetailOut:
    """Return full job listing details, 8-part match breakdown, and user tracking state."""
    job = db.scalar(
        select(JobListing)
        .options(
            joinedload(JobListing.company),
            joinedload(JobListing.job_skills).joinedload(JobSkill.skill),
        )
        .where(JobListing.id == job_id)
    )
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "JOB_NOT_FOUND", "message": f"Job '{job_id}' not found."},
        )

    mr = db.scalar(
        select(MatchResult).where(
            MatchResult.user_id == user_id,
            MatchResult.job_id == job.id,
        )
    )
    if mr is None:
        mr = score_job_for_user(db, user_id, job)

    saved = db.scalar(
        select(SavedJob).where(
            SavedJob.user_id == user_id,
            SavedJob.job_id == job.id,
        )
    )
    app = db.scalar(
        select(Application).where(
            Application.user_id == user_id,
            Application.job_id == job.id,
        )
    )

    skills = [
        JobSkillOut(name=js.skill.name, requirement_type=js.requirement_type)
        for js in job.job_skills
        if js.skill is not None
    ]
    company_type = job.company.organization_type if job.company is not None else "Unavailable"

    return JobDetailOut(
        id=job.id,
        external_job_id=job.external_job_id,
        title=job.title,
        company_name=job.company_name,
        company_website=job.company_website,
        company_type=company_type,
        description=job.description,
        technical_domain=job.technical_domain,
        opportunity_type=job.opportunity_type,
        employment_arrangement=job.employment_arrangement,
        experience_level=job.experience_level,
        experience_requirement=job.experience_requirement,
        min_experience_years=job.min_experience_years,
        education_requirement=job.education_requirement,
        location=job.location,
        country=job.country,
        work_mode=job.work_mode,
        remote_scope=job.remote_scope,
        work_authorization_required=job.work_authorization_required,
        cgpa_cutoff=job.cgpa_cutoff,
        compensation_text=job.compensation_text,
        compensation_min_normalized=job.compensation_min_normalized,
        compensation_max_normalized=job.compensation_max_normalized,
        currency=job.currency,
        internship_duration=job.internship_duration,
        duration_months=job.duration_months,
        application_deadline=job.application_deadline,
        deadline_text=job.deadline_text,
        posting_date=job.posting_date,
        posting_date_text=job.posting_date_text,
        source_platform=job.source_platform,
        original_application_url=job.original_application_url,
        canonical_url=job.canonical_url,
        alternative_urls=list(job.alternative_urls_json or []),
        is_verified=job.is_verified,
        verification_notes=job.verification_notes,
        last_verified_at=job.last_verified_at,
        listing_status=job.listing_status,
        skills=skills,
        match_breakdown=match_result_to_schema(mr, job),
        is_saved=saved is not None,
        is_dismissed=mr.is_dismissed,
        application=application_to_out(app, job, mr) if app is not None else None,
        created_at=job.created_at,
        updated_at=job.updated_at,
    )


def save_job(db: Session, user_id: str, job_id: str) -> JobActionResponse:
    """Save a job and idempotently create Application(status='Saved') if none exists."""
    job = db.scalar(select(JobListing).where(JobListing.id == job_id))
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "JOB_NOT_FOUND", "message": f"Job '{job_id}' not found."},
        )

    existing_saved = db.scalar(
        select(SavedJob).where(SavedJob.user_id == user_id, SavedJob.job_id == job.id)
    )
    if existing_saved is None:
        db.add(SavedJob(user_id=user_id, job_id=job.id))

    app = db.scalar(
        select(Application).where(Application.user_id == user_id, Application.job_id == job.id)
    )
    if app is None:
        app = Application(user_id=user_id, job_id=job.id, status="Saved")
        db.add(app)

    db.commit()

    mr = db.scalar(
        select(MatchResult).where(MatchResult.user_id == user_id, MatchResult.job_id == job.id)
    )
    return JobActionResponse(
        job_id=job.id,
        is_saved=True,
        is_dismissed=mr.is_dismissed if mr is not None else False,
        application_status=app.status,
    )


def unsave_job(db: Session, user_id: str, job_id: str) -> JobActionResponse:
    """Remove from saved_jobs and delete the Application row ONLY if status is still 'Saved'."""
    job = db.scalar(select(JobListing).where(JobListing.id == job_id))
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "JOB_NOT_FOUND", "message": f"Job '{job_id}' not found."},
        )

    existing_saved = db.scalar(
        select(SavedJob).where(SavedJob.user_id == user_id, SavedJob.job_id == job.id)
    )
    if existing_saved is not None:
        db.delete(existing_saved)

    app = db.scalar(
        select(Application).where(Application.user_id == user_id, Application.job_id == job.id)
    )
    remaining_status: str | None = None
    if app is not None:
        if app.status == "Saved":
            db.delete(app)
        else:
            remaining_status = app.status

    db.commit()

    mr = db.scalar(
        select(MatchResult).where(MatchResult.user_id == user_id, MatchResult.job_id == job.id)
    )
    return JobActionResponse(
        job_id=job.id,
        is_saved=False,
        is_dismissed=mr.is_dismissed if mr is not None else False,
        application_status=remaining_status,
    )


def set_job_dismissed(
    db: Session, user_id: str, job_id: str, dismissed: bool
) -> JobActionResponse:
    """Set `match_results.is_dismissed` for `(user_id, job_id)`."""
    job = db.scalar(select(JobListing).where(JobListing.id == job_id))
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "JOB_NOT_FOUND", "message": f"Job '{job_id}' not found."},
        )

    mr = db.scalar(
        select(MatchResult).where(MatchResult.user_id == user_id, MatchResult.job_id == job.id)
    )
    if mr is None:
        mr = score_job_for_user(db, user_id, job)

    mr.is_dismissed = dismissed
    db.commit()
    db.refresh(mr)

    saved = db.scalar(
        select(SavedJob).where(SavedJob.user_id == user_id, SavedJob.job_id == job.id)
    )
    app = db.scalar(
        select(Application).where(Application.user_id == user_id, Application.job_id == job.id)
    )
    return JobActionResponse(
        job_id=job.id,
        is_saved=saved is not None,
        is_dismissed=mr.is_dismissed,
        application_status=app.status if app is not None else None,
    )
