"""Application tracking service with user isolation and approved-resume gate (R6)."""

from __future__ import annotations

from fastapi import HTTPException, status
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.core.constants import APPLICATION_STATUSES
from app.db.base import utc_now
from app.db.models import Application, JobListing, MatchResult, TailoredResume
from app.schemas.applications import (
    ApplicationCreateRequest,
    ApplicationListResponse,
    ApplicationOut,
    ApplicationUpdateRequest,
)


def normalize_application_status(value: str) -> str:
    """Validate and canonicalize an application status against APPLICATION_STATUSES."""
    cleaned = (value or "").strip()
    for allowed in APPLICATION_STATUSES:
        if cleaned.lower() == allowed.lower():
            return allowed
    raise HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        detail={
            "code": "INVALID_APPLICATION_STATUS",
            "message": f"Invalid application status '{value}'. Allowed: {', '.join(APPLICATION_STATUSES)}",
        },
    )


def _validate_tailored_resume_for_attachment(
    db: Session,
    user_id: str,
    tailored_resume_id: str,
) -> TailoredResume:
    """Ensure the tailored resume belongs to the user and has been explicitly approved."""
    tr = db.scalar(select(TailoredResume).where(TailoredResume.id == tailored_resume_id))
    if tr is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "TAILORED_RESUME_NOT_FOUND",
                "message": f"Tailored resume '{tailored_resume_id}' not found.",
            },
        )
    if tr.user_id != user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "FORBIDDEN",
                "message": "You do not have access to this tailored resume.",
            },
        )
    if tr.review_status != "approved":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "TAILORED_RESUME_NOT_APPROVED",
                "message": "Tailored resume must be reviewed and approved before attaching",
            },
        )
    return tr


def application_to_out(
    app: Application,
    job: JobListing,
    match_result: MatchResult | None = None,
) -> ApplicationOut:
    """Serialize an Application + JobListing + optional MatchResult into ApplicationOut."""
    return ApplicationOut(
        id=app.id,
        user_id=app.user_id,
        job_id=app.job_id,
        external_job_id=job.external_job_id,
        job_title=job.title,
        company_name=job.company_name,
        location=job.location,
        work_mode=job.work_mode,
        opportunity_type=job.opportunity_type,
        original_application_url=job.original_application_url,
        status=app.status,
        notes=app.notes,
        tailored_resume_id=app.tailored_resume_id,
        applied_at=app.applied_at,
        next_follow_up_at=app.next_follow_up_at,
        overall_score=match_result.overall_score if match_result is not None else None,
        match_band=match_result.match_band if match_result is not None else None,
        updated_at=app.updated_at,
        created_at=app.created_at,
    )


def list_applications(
    db: Session,
    user_id: str,
    status_filter: str | None = None,
) -> ApplicationListResponse:
    """List all applications belonging to `user_id`, optionally filtered by status."""
    stmt = (
        select(Application, JobListing, MatchResult)
        .join(JobListing, Application.job_id == JobListing.id)
        .outerjoin(
            MatchResult,
            and_(
                MatchResult.job_id == Application.job_id,
                MatchResult.user_id == Application.user_id,
            ),
        )
        .where(Application.user_id == user_id)
    )
    if status_filter is not None and status_filter.strip():
        canonical_status = normalize_application_status(status_filter)
        stmt = stmt.where(Application.status == canonical_status)

    stmt = stmt.order_by(Application.updated_at.desc(), Application.created_at.desc())
    rows = db.execute(stmt).all()
    items = [application_to_out(app, job, mr) for app, job, mr in rows]
    return ApplicationListResponse(items=items, total=len(items))


def create_or_upsert_application(
    db: Session,
    user_id: str,
    req: ApplicationCreateRequest,
) -> ApplicationOut:
    """Create or update an application record for `(user_id, req.job_id)` without auto-submission."""
    job = db.scalar(select(JobListing).where(JobListing.id == req.job_id))
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "JOB_NOT_FOUND", "message": f"Job '{req.job_id}' not found."},
        )

    canonical_status = normalize_application_status(req.status)
    if req.tailored_resume_id is not None:
        _validate_tailored_resume_for_attachment(db, user_id, req.tailored_resume_id)

    now = utc_now()
    existing = db.scalar(
        select(Application).where(
            Application.user_id == user_id,
            Application.job_id == job.id,
        )
    )
    if existing is None:
        app = Application(
            user_id=user_id,
            job_id=job.id,
            status=canonical_status,
            notes=req.notes,
            tailored_resume_id=req.tailored_resume_id,
            applied_at=now if canonical_status == "Applied" else None,
            next_follow_up_at=req.next_follow_up_at,
            created_at=now,
            updated_at=now,
        )
        db.add(app)
    else:
        app = existing
        app.status = canonical_status
        if "notes" in req.model_fields_set:
            app.notes = req.notes
        if "tailored_resume_id" in req.model_fields_set:
            app.tailored_resume_id = req.tailored_resume_id
        if "next_follow_up_at" in req.model_fields_set:
            app.next_follow_up_at = req.next_follow_up_at
        if canonical_status == "Applied" and app.applied_at is None:
            app.applied_at = now
        app.updated_at = now

    db.commit()
    db.refresh(app)

    mr = db.scalar(
        select(MatchResult).where(
            MatchResult.user_id == user_id,
            MatchResult.job_id == job.id,
        )
    )
    return application_to_out(app, job, mr)


def update_application(
    db: Session,
    user_id: str,
    application_id: str,
    req: ApplicationUpdateRequest,
) -> ApplicationOut:
    """Update a user-owned application's status, notes, follow-up date, or approved tailored resume."""
    app = db.scalar(select(Application).where(Application.id == application_id))
    if app is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "APPLICATION_NOT_FOUND",
                "message": f"Application '{application_id}' not found.",
            },
        )
    if app.user_id != user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "FORBIDDEN",
                "message": "You do not have access to this application.",
            },
        )

    now = utc_now()
    if "status" in req.model_fields_set and req.status is not None:
        canonical_status = normalize_application_status(req.status)
        app.status = canonical_status
        if canonical_status == "Applied" and app.applied_at is None:
            app.applied_at = now

    if "notes" in req.model_fields_set and req.notes is not None:
        app.notes = req.notes

    if "tailored_resume_id" in req.model_fields_set:
        if req.tailored_resume_id is None:
            app.tailored_resume_id = None
        else:
            _validate_tailored_resume_for_attachment(db, user_id, req.tailored_resume_id)
            app.tailored_resume_id = req.tailored_resume_id

    if "next_follow_up_at" in req.model_fields_set:
        app.next_follow_up_at = req.next_follow_up_at

    app.updated_at = now
    db.commit()
    db.refresh(app)

    job = db.scalar(select(JobListing).where(JobListing.id == app.job_id))
    assert job is not None
    mr = db.scalar(
        select(MatchResult).where(
            MatchResult.user_id == user_id,
            MatchResult.job_id == app.job_id,
        )
    )
    return application_to_out(app, job, mr)


def delete_application(db: Session, user_id: str, application_id: str) -> None:
    """Delete an application belonging strictly to `user_id`."""
    app = db.scalar(select(Application).where(Application.id == application_id))
    if app is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "APPLICATION_NOT_FOUND",
                "message": f"Application '{application_id}' not found.",
            },
        )
    if app.user_id != user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "FORBIDDEN",
                "message": "You do not have access to this application.",
            },
        )
    db.delete(app)
    db.commit()
