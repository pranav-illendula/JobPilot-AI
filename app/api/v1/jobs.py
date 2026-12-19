"""Job feed, job detail, save/unsave, and dismiss/undismiss endpoints (R6)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.v1.deps import require_onboarded
from app.core.rate_limit import rate_limit_api
from app.db.models import User
from app.db.session import get_db
from app.schemas.jobs import JobActionResponse, JobDetailOut, JobFeedResponse
from app.services.job_feed_service import (
    SortByType,
    get_job_detail,
    list_job_feed,
    save_job,
    set_job_dismissed,
    unsave_job,
)

router = APIRouter(
    prefix="/jobs",
    tags=["jobs"],
    dependencies=[Depends(rate_limit_api)],
)


@router.get("", response_model=JobFeedResponse)
def get_jobs_feed(
    opportunity_type: str | None = Query(default=None),
    domain: str | None = Query(default=None),
    location: str | None = Query(default=None),
    work_mode: str | None = Query(default=None),
    compensation_min: float | None = Query(default=None, ge=0.0),
    experience_level: str | None = Query(default=None),
    match_score_min: float | None = Query(default=None, ge=0.0, le=100.0),
    band: str | None = Query(default=None),
    company_type: str | None = Query(default=None),
    verified_only: bool = Query(default=False),
    eligible_only: bool = Query(default=False),
    include_dismissed: bool = Query(default=False),
    search: str | None = Query(default=None),
    sort_by: SortByType = Query(default="highest_match"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(require_onboarded),
    db: Session = Depends(get_db),
) -> JobFeedResponse:
    """Return personalized, filterable, and portably sorted active job listings."""
    return list_job_feed(
        db,
        current_user.id,
        opportunity_type=opportunity_type,
        domain=domain,
        location=location,
        work_mode=work_mode,
        compensation_min=compensation_min,
        experience_level=experience_level,
        match_score_min=match_score_min,
        band=band,
        company_type=company_type,
        verified_only=verified_only,
        eligible_only=eligible_only,
        include_dismissed=include_dismissed,
        search=search,
        sort_by=sort_by,
        page=page,
        page_size=page_size,
    )


@router.get("/{job_id}", response_model=JobDetailOut)
def read_job_detail(
    job_id: str,
    current_user: User = Depends(require_onboarded),
    db: Session = Depends(get_db),
) -> JobDetailOut:
    """Return full job listing details, 8-part match breakdown, and user tracking state."""
    return get_job_detail(db, current_user.id, job_id)


@router.post("/{job_id}/save", response_model=JobActionResponse)
def save_job_endpoint(
    job_id: str,
    current_user: User = Depends(require_onboarded),
    db: Session = Depends(get_db),
) -> JobActionResponse:
    """Save a job and idempotently create an Application(status='Saved') if none exists."""
    return save_job(db, current_user.id, job_id)


@router.delete("/{job_id}/save", response_model=JobActionResponse)
def unsave_job_endpoint(
    job_id: str,
    current_user: User = Depends(require_onboarded),
    db: Session = Depends(get_db),
) -> JobActionResponse:
    """Unsave a job and remove Application ONLY if its status is still 'Saved'."""
    return unsave_job(db, current_user.id, job_id)


@router.post("/{job_id}/dismiss", response_model=JobActionResponse)
def dismiss_job_endpoint(
    job_id: str,
    current_user: User = Depends(require_onboarded),
    db: Session = Depends(get_db),
) -> JobActionResponse:
    """Mark a job listing as dismissed for the current candidate."""
    return set_job_dismissed(db, current_user.id, job_id, True)


@router.delete("/{job_id}/dismiss", response_model=JobActionResponse)
def undismiss_job_endpoint(
    job_id: str,
    current_user: User = Depends(require_onboarded),
    db: Session = Depends(get_db),
) -> JobActionResponse:
    """Restore a previously dismissed job listing for the current candidate."""
    return set_job_dismissed(db, current_user.id, job_id, False)
