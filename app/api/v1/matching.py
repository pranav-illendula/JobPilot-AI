"""API routes for hybrid AI matching recomputation and per-job match breakdowns (R5)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.deps import require_onboarded
from app.db.models import JobListing, MatchResult, User
from app.db.session import get_db
from app.schemas.matching import MatchResultOut, RecomputeMatchesResponse
from app.services.matching_service import (
    match_result_to_schema,
    recompute_matches_for_user,
    score_job_for_user,
)

router = APIRouter(prefix="/matching", tags=["matching"])


@router.post("/recompute", response_model=RecomputeMatchesResponse)
def recompute_matches(
    current_user: User = Depends(require_onboarded),
    db: Session = Depends(get_db),
) -> RecomputeMatchesResponse:
    """Recompute hybrid AI match scores across all active jobs for the current user."""
    results = recompute_matches_for_user(db, current_user.id)
    job_ids = [mr.job_id for mr in results]
    jobs_by_id: dict[str, JobListing] = {}
    if job_ids:
        jobs = db.scalars(select(JobListing).where(JobListing.id.in_(job_ids))).all()
        jobs_by_id = {j.id: j for j in jobs}

    out_items = [
        match_result_to_schema(mr, jobs_by_id[mr.job_id])
        for mr in sorted(results, key=lambda item: item.overall_score, reverse=True)
        if mr.job_id in jobs_by_id
    ]
    eligible_count = sum(1 for item in out_items if item.hard_eligibility_passed)
    ineligible_count = len(out_items) - eligible_count
    return RecomputeMatchesResponse(
        recomputed_count=len(out_items),
        eligible_count=eligible_count,
        ineligible_count=ineligible_count,
        matches=out_items,
    )


@router.get("/{job_id}", response_model=MatchResultOut)
def get_job_match_breakdown(
    job_id: str,
    current_user: User = Depends(require_onboarded),
    db: Session = Depends(get_db),
) -> MatchResultOut:
    """Return the full 8-field match breakdown for `(current_user.id, job_id)`."""
    job = db.scalar(select(JobListing).where(JobListing.id == job_id))
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "JOB_NOT_FOUND", "message": f"Job '{job_id}' not found."},
        )

    mr = db.scalar(
        select(MatchResult).where(
            MatchResult.user_id == current_user.id,
            MatchResult.job_id == job.id,
        )
    )
    if mr is None:
        mr = score_job_for_user(db, current_user.id, job)

    return match_result_to_schema(mr, job)
