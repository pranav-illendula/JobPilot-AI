"""Pydantic schemas for notifications, notification preferences, and scheduler runs."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class NotificationOut(BaseModel):
    id: str
    user_id: str
    category: str
    title: str
    message: str
    job_id: str | None = None
    dedup_key: str
    is_read: bool
    email_sent: bool
    created_at: datetime


class NotificationListResponse(BaseModel):
    notifications: list[NotificationOut] = Field(default_factory=list)
    unread_count: int = 0


class MarkAllReadResponse(BaseModel):
    marked_count: int


class NotificationPreferenceOut(BaseModel):
    daily_discovery_freq: str
    weekly_summary_freq: str
    high_match_freq: str
    deadline_reminder_freq: str
    application_followup_freq: str
    email_enabled: bool
    high_match_min_score: float
    updated_at: datetime


class NotificationPreferenceUpdate(BaseModel):
    daily_discovery_freq: Literal["daily", "weekly", "off"] | None = None
    weekly_summary_freq: Literal["weekly", "off"] | None = None
    high_match_freq: Literal["realtime", "daily", "weekly", "off"] | None = None
    deadline_reminder_freq: Literal["daily", "off"] | None = None
    application_followup_freq: Literal["daily", "weekly", "off"] | None = None
    email_enabled: bool | None = None
    high_match_min_score: float | None = Field(default=None, ge=0.0, le=100.0)


class SchedulerCycleResult(BaseModel):
    pruned_tokens: int = 0
    discovered_new: int = 0
    users_matched: int = 0
    notifications_created: int = 0
    emails_sent: int = 0
