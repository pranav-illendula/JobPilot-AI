"""Application tracking CRUD endpoints (R6, human-in-the-loop)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.v1.deps import require_onboarded
from app.core.rate_limit import rate_limit_api
from app.db.models import User
from app.db.session import get_db
from app.schemas.applications import (
    ApplicationCreateRequest,
    ApplicationListResponse,
    ApplicationOut,
    ApplicationUpdateRequest,
)
from app.services.application_service import (
    create_or_upsert_application,
    delete_application,
    list_applications,
    update_application,
)

router = APIRouter(
    prefix="/applications",
    tags=["applications"],
    dependencies=[Depends(rate_limit_api)],
)


@router.get("", response_model=ApplicationListResponse)
def get_applications(
    status_filter: str | None = Query(default=None, alias="status"),
    current_user: User = Depends(require_onboarded),
    db: Session = Depends(get_db),
) -> ApplicationListResponse:
    """List applications owned by the current candidate, optionally filtered by status."""
    return list_applications(db, current_user.id, status_filter=status_filter)


@router.post("", response_model=ApplicationOut, status_code=status.HTTP_201_CREATED)
def create_application(
    req: ApplicationCreateRequest,
    current_user: User = Depends(require_onboarded),
    db: Session = Depends(get_db),
) -> ApplicationOut:
    """Create or update an application record (never auto-submits externally)."""
    return create_or_upsert_application(db, current_user.id, req)


@router.patch("/{application_id}", response_model=ApplicationOut)
def patch_application(
    application_id: str,
    req: ApplicationUpdateRequest,
    current_user: User = Depends(require_onboarded),
    db: Session = Depends(get_db),
) -> ApplicationOut:
    """Update status, notes, follow-up date, or approved tailored resume attachment."""
    return update_application(db, current_user.id, application_id, req)


@router.delete("/{application_id}")
def remove_application(
    application_id: str,
    current_user: User = Depends(require_onboarded),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Delete an application belonging to the current candidate."""
    delete_application(db, current_user.id, application_id)
    return {"deleted": True, "id": application_id}
