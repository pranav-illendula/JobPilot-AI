"""Persistent candidate profile read and update endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.v1.deps import get_current_user
from app.core.rate_limit import rate_limit_api
from app.db.models import User
from app.db.session import get_db
from app.schemas.profile import ProfileResponse, ProfileUpdateRequest
from app.services.profile_service import get_profile, update_profile

router = APIRouter(prefix="/profile", tags=["profile"], dependencies=[Depends(rate_limit_api)])


@router.get("", response_model=ProfileResponse)
def read_profile(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProfileResponse:
    return get_profile(db, current_user)


@router.put("", response_model=ProfileResponse)
def edit_profile(
    req: ProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProfileResponse:
    return update_profile(db, current_user, req)
