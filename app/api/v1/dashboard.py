"""Dashboard overview endpoint (R6)."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.v1.deps import require_onboarded
from app.core.rate_limit import rate_limit_api
from app.db.models import User
from app.db.session import get_db
from app.schemas.jobs import DashboardSummaryOut
from app.services.job_feed_service import get_dashboard_summary

router = APIRouter(
    prefix="/dashboard",
    tags=["dashboard"],
    dependencies=[Depends(rate_limit_api)],
)


@router.get("/summary", response_model=DashboardSummaryOut)
def read_dashboard_summary(
    current_user: User = Depends(require_onboarded),
    db: Session = Depends(get_db),
) -> DashboardSummaryOut:
    """Return personalized dashboard counts after lazy-ensuring active job matches."""
    return get_dashboard_summary(db, current_user.id)
