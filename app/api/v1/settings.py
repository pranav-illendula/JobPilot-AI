"""User settings endpoints for optional Fernet-encrypted BYOK LLM API keys."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.v1.deps import get_current_user
from app.core.rate_limit import rate_limit_api
from app.db.models import User
from app.db.session import get_db
from app.schemas.resumes import (
    ApiKeyDeleteResponse,
    ApiKeyListResponse,
    ApiKeyOut,
    ApiKeyUpsertRequest,
)
from app.services.api_key_service import delete_api_key, list_api_keys, upsert_api_key

router = APIRouter(prefix="/settings", tags=["settings"], dependencies=[Depends(rate_limit_api)])


@router.get("/api-keys", response_model=ApiKeyListResponse)
def get_my_api_keys(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ApiKeyListResponse:
    return list_api_keys(db, current_user)


@router.put("/api-keys", response_model=ApiKeyOut)
def save_my_api_key(
    req: ApiKeyUpsertRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ApiKeyOut:
    return upsert_api_key(db, current_user, req)


@router.delete("/api-keys/{provider}", response_model=ApiKeyDeleteResponse)
def remove_my_api_key(
    provider: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ApiKeyDeleteResponse:
    return delete_api_key(db, current_user, provider)
