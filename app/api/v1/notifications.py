"""In-app notification center and notification frequency preference endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.v1.deps import get_current_user
from app.core.rate_limit import rate_limit_api
from app.db.models import User
from app.db.session import get_db
from app.schemas.notifications import (
    MarkAllReadResponse,
    NotificationListResponse,
    NotificationOut,
    NotificationPreferenceOut,
    NotificationPreferenceUpdate,
)
from app.services.notification_service import (
    get_preferences,
    list_notifications,
    mark_all_read,
    mark_notification_read,
    update_preferences,
)

router = APIRouter(
    prefix="/notifications",
    tags=["notifications"],
    dependencies=[Depends(rate_limit_api)],
)


@router.get("", response_model=NotificationListResponse)
def get_my_notifications(
    unread_only: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> NotificationListResponse:
    return list_notifications(db, current_user, unread_only=unread_only)


@router.post("/read-all", response_model=MarkAllReadResponse)
def read_all_my_notifications(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MarkAllReadResponse:
    return mark_all_read(db, current_user)


@router.get("/preferences", response_model=NotificationPreferenceOut)
def get_my_notification_preferences(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> NotificationPreferenceOut:
    return get_preferences(db, current_user)


@router.put("/preferences", response_model=NotificationPreferenceOut)
def update_my_notification_preferences(
    req: NotificationPreferenceUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> NotificationPreferenceOut:
    return update_preferences(db, current_user, req)


@router.patch("/{notification_id}/read", response_model=NotificationOut)
def read_my_notification(
    notification_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> NotificationOut:
    return mark_notification_read(db, current_user, notification_id)
