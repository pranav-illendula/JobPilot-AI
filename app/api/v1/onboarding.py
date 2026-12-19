"""15-question onboarding endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.v1.deps import get_current_user
from app.core.rate_limit import rate_limit_api
from app.db.models import User
from app.db.session import get_db
from app.schemas.onboarding import OnboardingPayload, OnboardingStateResponse
from app.services.onboarding_service import get_onboarding_state, save_onboarding

router = APIRouter(prefix="/onboarding", tags=["onboarding"], dependencies=[Depends(rate_limit_api)])


@router.get("", response_model=OnboardingStateResponse)
def read_onboarding(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OnboardingStateResponse:
    return get_onboarding_state(db, current_user)


@router.put("", response_model=OnboardingStateResponse)
def submit_onboarding(
    payload: OnboardingPayload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OnboardingStateResponse:
    return save_onboarding(db, current_user, payload)
