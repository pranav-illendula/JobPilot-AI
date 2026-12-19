"""In-app notifications, preference management, deduplicated dispatch, and optional SMTP hook."""

from __future__ import annotations

import smtplib
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

from fastapi import HTTPException, status
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.core.config import get_web_settings
from app.core.logging import get_logger
from app.db.base import utc_now
from app.db.models import (
    Application,
    JobListing,
    MatchResult,
    Notification,
    NotificationPreference,
    SavedJob,
    User,
)
from app.schemas.notifications import (
    MarkAllReadResponse,
    NotificationListResponse,
    NotificationOut,
    NotificationPreferenceOut,
    NotificationPreferenceUpdate,
)

logger = get_logger("services.notifications")

EmailSender = Callable[[str, str, str], bool]


def _to_notification_out(row: Notification) -> NotificationOut:
    return NotificationOut(
        id=row.id,
        user_id=row.user_id,
        category=row.category,
        title=row.title,
        message=row.message,
        job_id=row.job_id,
        dedup_key=row.dedup_key,
        is_read=row.is_read,
        email_sent=row.email_sent,
        created_at=row.created_at,
    )


def _to_pref_out(row: NotificationPreference) -> NotificationPreferenceOut:
    return NotificationPreferenceOut(
        daily_discovery_freq=row.daily_discovery_freq,
        weekly_summary_freq=row.weekly_summary_freq,
        high_match_freq=row.high_match_freq,
        deadline_reminder_freq=row.deadline_reminder_freq,
        application_followup_freq=row.application_followup_freq,
        email_enabled=row.email_enabled,
        high_match_min_score=row.high_match_min_score,
        updated_at=row.updated_at,
    )


def get_or_create_preferences(db: Session, user_id: str) -> NotificationPreference:
    pref = db.scalar(
        select(NotificationPreference).where(NotificationPreference.user_id == user_id)
    )
    if pref is not None:
        return pref
    try:
        with db.begin_nested():
            pref = NotificationPreference(user_id=user_id)
            db.add(pref)
            db.flush()
            return pref
    except IntegrityError:
        pref = db.scalar(
            select(NotificationPreference).where(NotificationPreference.user_id == user_id)
        )
        assert pref is not None
        return pref


def get_preferences(db: Session, user: User) -> NotificationPreferenceOut:
    pref = get_or_create_preferences(db, user.id)
    db.commit()
    db.refresh(pref)
    return _to_pref_out(pref)


def update_preferences(
    db: Session, user: User, req: NotificationPreferenceUpdate
) -> NotificationPreferenceOut:
    pref = get_or_create_preferences(db, user.id)
    if req.daily_discovery_freq is not None:
        pref.daily_discovery_freq = req.daily_discovery_freq
    if req.weekly_summary_freq is not None:
        pref.weekly_summary_freq = req.weekly_summary_freq
    if req.high_match_freq is not None:
        pref.high_match_freq = req.high_match_freq
    if req.deadline_reminder_freq is not None:
        pref.deadline_reminder_freq = req.deadline_reminder_freq
    if req.application_followup_freq is not None:
        pref.application_followup_freq = req.application_followup_freq
    if req.email_enabled is not None:
        pref.email_enabled = req.email_enabled
    if req.high_match_min_score is not None:
        pref.high_match_min_score = float(req.high_match_min_score)

    db.commit()
    db.refresh(pref)
    return _to_pref_out(pref)


def list_notifications(
    db: Session, user: User, *, unread_only: bool = False
) -> NotificationListResponse:
    stmt = select(Notification).where(Notification.user_id == user.id)
    if unread_only:
        stmt = stmt.where(Notification.is_read.is_(False))
    stmt = stmt.order_by(Notification.created_at.desc())

    rows = list(db.scalars(stmt).all())
    unread_count = db.scalar(
        select(func.count(Notification.id)).where(
            Notification.user_id == user.id,
            Notification.is_read.is_(False),
        )
    )
    return NotificationListResponse(
        notifications=[_to_notification_out(r) for r in rows],
        unread_count=int(unread_count or 0),
    )


def mark_notification_read(db: Session, user: User, notification_id: str) -> NotificationOut:
    row = db.scalar(
        select(Notification).where(
            Notification.id == notification_id,
            Notification.user_id == user.id,
        )
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "NOTIFICATION_NOT_FOUND", "message": "Notification not found."},
        )
    if not row.is_read:
        row.is_read = True
        db.commit()
        db.refresh(row)
    return _to_notification_out(row)


def mark_all_read(db: Session, user: User) -> MarkAllReadResponse:
    result = db.execute(
        update(Notification)
        .where(Notification.user_id == user.id, Notification.is_read.is_(False))
        .values(is_read=True)
    )
    db.commit()
    return MarkAllReadResponse(marked_count=int(result.rowcount or 0))


def default_smtp_sender(to_email: str, subject: str, body: str) -> bool:
    """Send an email notification if SMTP_HOST is configured; returns True when sent."""
    settings = get_web_settings()
    if not settings.smtp_host.strip():
        return False

    from_addr = settings.smtp_from_email.strip() or settings.smtp_user.strip() or "noreply@aicareermatch.local"
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = from_addr
    msg["To"] = to_email
    msg.set_content(body)

    try:
        with smtplib.SMTP(settings.smtp_host.strip(), settings.smtp_port, timeout=10) as server:
            if settings.smtp_use_tls:
                server.starttls()
            if settings.smtp_user.strip() and settings.smtp_password:
                server.login(settings.smtp_user.strip(), settings.smtp_password)
            server.send_message(msg)
        return True
    except Exception as exc:
        logger.warning("SMTP dispatch failed (%s): %s", type(exc).__name__, exc)
        return False


def _create_notification_if_new(
    db: Session,
    *,
    user: User,
    pref: NotificationPreference,
    category: str,
    title: str,
    message: str,
    dedup_key: str,
    job_id: str | None = None,
    created_at: datetime | None = None,
    email_sender: EmailSender | None = None,
) -> tuple[Notification | None, bool]:
    """Insert notification idempotently by `(user_id, dedup_key)` and optionally send email."""
    existing = db.scalar(
        select(Notification).where(
            Notification.user_id == user.id,
            Notification.dedup_key == dedup_key,
        )
    )
    if existing is not None:
        return None, False

    row = Notification(
        user_id=user.id,
        category=category,
        title=title[:255],
        message=message,
        job_id=job_id,
        dedup_key=dedup_key[:128],
        is_read=False,
        email_sent=False,
        created_at=created_at or utc_now(),
    )
    try:
        with db.begin_nested():
            db.add(row)
            db.flush()
    except IntegrityError:
        return None, False

    sent = False
    if pref.email_enabled:
        sender = email_sender or default_smtp_sender
        try:
            sent = bool(sender(user.email, title, message))
            if sent:
                row.email_sent = True
        except Exception as exc:
            logger.warning("Email sender failed (%s)", type(exc).__name__)

    return row, sent


def _iso_week_start(now: datetime) -> datetime:
    utc_dt = now.astimezone(timezone.utc) if now.tzinfo else now.replace(tzinfo=timezone.utc)
    start_day = utc_dt - timedelta(days=utc_dt.weekday())
    return start_day.replace(hour=0, minute=0, second=0, microsecond=0)


def dispatch_notifications_for_user(
    db: Session,
    user: User,
    *,
    discovered_new: int = 0,
    email_sender: EmailSender | None = None,
    now: datetime | None = None,
) -> tuple[int, int]:
    """Evaluate all 5 notification categories for `user` honoring preferences and dedup keys.

    Returns `(notifications_created, emails_sent)`.
    """
    current_now = now or utc_now()
    if current_now.tzinfo is None:
        current_now = current_now.replace(tzinfo=timezone.utc)
    else:
        current_now = current_now.astimezone(timezone.utc)

    pref = get_or_create_preferences(db, user.id)
    today_str = current_now.strftime("%Y-%m-%d")
    iso_year, iso_week, _ = current_now.isocalendar()
    week_str = f"{iso_year}-W{iso_week:02d}"
    week_start = _iso_week_start(current_now)

    created_count = 0
    emails_sent = 0

    def _record(
        category: str,
        title: str,
        message: str,
        dedup_key: str,
        job_id: str | None = None,
    ) -> None:
        nonlocal created_count, emails_sent
        row, sent = _create_notification_if_new(
            db,
            user=user,
            pref=pref,
            category=category,
            title=title,
            message=message,
            dedup_key=dedup_key,
            job_id=job_id,
            created_at=current_now,
            email_sender=email_sender,
        )
        if row is not None:
            created_count += 1
        if sent:
            emails_sent += 1

    # Preload user's active non-dismissed matches
    active_matches = list(
        db.scalars(
            select(MatchResult)
            .options(joinedload(MatchResult.job))
            .join(JobListing, MatchResult.job_id == JobListing.id)
            .where(
                MatchResult.user_id == user.id,
                MatchResult.is_dismissed.is_(False),
                JobListing.listing_status == "Active",
            )
            .order_by(MatchResult.overall_score.desc())
        ).all()
    )

    # 1. Daily Discovery
    if pref.daily_discovery_freq != "off":
        should_send_discovery = True
        if pref.daily_discovery_freq == "weekly":
            existing_week_disc = db.scalar(
                select(Notification.id).where(
                    Notification.user_id == user.id,
                    Notification.category == "daily_discovery",
                    Notification.created_at >= week_start,
                )
            )
            should_send_discovery = existing_week_disc is None

        if should_send_discovery and (discovered_new > 0 or len(active_matches) > 0):
            top_titles = ", ".join(m.job.title for m in active_matches[:3] if m.job)
            msg = (
                f"Discovery update: {discovered_new} new listing(s) ingested and "
                f"{len(active_matches)} active opportunity match(es) available."
            )
            if top_titles:
                msg += f" Top roles: {top_titles}."
            _record(
                "daily_discovery",
                "Daily Job Discovery Update",
                msg,
                f"daily_discovery:{today_str}",
            )

    # 2. Weekly Summary
    if pref.weekly_summary_freq == "weekly":
        excellent = sum(1 for m in active_matches if m.match_band == "Excellent")
        strong = sum(1 for m in active_matches if m.match_band == "Strong")
        stretch = sum(1 for m in active_matches if m.match_band == "Stretch")
        if active_matches:
            _record(
                "weekly_summary",
                f"Weekly Career Match Summary ({week_str})",
                (
                    f"You have {len(active_matches)} active matches: "
                    f"{excellent} Excellent, {strong} Strong, {stretch} Stretch."
                ),
                f"weekly_summary:{week_str}",
            )

    # 3. High-Match Alerts
    if pref.high_match_freq != "off":
        high_matches = [
            m
            for m in active_matches
            if m.overall_score >= pref.high_match_min_score and m.hard_eligibility_passed
        ]
        if pref.high_match_freq == "realtime":
            for m in high_matches:
                job_title = m.job.title if m.job else "Matched Opportunity"
                company = m.job.company_name if m.job else ""
                _record(
                    "high_match",
                    f"High Match ({m.overall_score:.0f}%): {job_title}",
                    f"{job_title} at {company} scored {m.overall_score:.1f}% ({m.match_band}).",
                    f"high_match:{m.job_id}",
                    job_id=m.job_id,
                )
        elif high_matches:
            digest_key = (
                f"high_match:daily:{today_str}"
                if pref.high_match_freq == "daily"
                else f"high_match:weekly:{week_str}"
            )
            top = high_matches[0]
            _record(
                "high_match",
                f"High-Match Digest ({len(high_matches)} opportunities)",
                (
                    f"{len(high_matches)} eligible role(s) scored >= {pref.high_match_min_score:.0f}%. "
                    f"Top match: {top.job.title if top.job else top.job_id} ({top.overall_score:.1f}%)."
                ),
                digest_key,
                job_id=top.job_id,
            )

    # 4. Deadline Reminders (within 3 days)
    if pref.deadline_reminder_freq == "daily":
        deadline_cutoff = current_now + timedelta(days=3)
        relevant_job_ids: set[str] = {m.job_id for m in active_matches}
        saved_ids = db.scalars(select(SavedJob.job_id).where(SavedJob.user_id == user.id)).all()
        relevant_job_ids.update(saved_ids)
        app_rows = list(
            db.scalars(select(Application).where(Application.user_id == user.id)).all()
        )
        for app_row in app_rows:
            if app_row.status not in {"Rejected", "Withdrawn"}:
                relevant_job_ids.add(app_row.job_id)

        if relevant_job_ids:
            closing_jobs = list(
                db.scalars(
                    select(JobListing).where(
                        JobListing.id.in_(relevant_job_ids),
                        JobListing.listing_status == "Active",
                        JobListing.application_deadline.is_not(None),
                        JobListing.application_deadline >= current_now,
                        JobListing.application_deadline <= deadline_cutoff,
                    )
                ).all()
            )
            for job in closing_jobs:
                assert job.application_deadline is not None
                dl_date = job.application_deadline.date().isoformat()
                _record(
                    "deadline_reminder",
                    f"Deadline Approaching: {job.title}",
                    (
                        f"Application deadline for {job.title} at {job.company_name} "
                        f"is on {dl_date}."
                    ),
                    f"deadline_reminder:{job.id}:{today_str}",
                    job_id=job.id,
                )

    # 5. Application Follow-Up Reminders (Applied/Assessment/Interview unchanged > 7 days)
    if pref.application_followup_freq != "off":
        stale_cutoff = current_now - timedelta(days=7)
        stale_apps = list(
            db.scalars(
                select(Application)
                .options(joinedload(Application.job))
                .where(
                    Application.user_id == user.id,
                    Application.status.in_(("Applied", "Assessment", "Interview")),
                    Application.updated_at < stale_cutoff,
                )
            ).all()
        )
        for app_row in stale_apps:
            job_title = app_row.job.title if app_row.job else "your application"
            company = app_row.job.company_name if app_row.job else ""
            _record(
                "application_followup",
                f"Follow-Up Reminder: {job_title}",
                (
                    f"Your application for {job_title}"
                    f"{f' at {company}' if company else ''} has been in '{app_row.status}' "
                    f"status for over 7 days. Consider following up or updating its status."
                ),
                f"application_followup:{app_row.id}:{week_str}",
                job_id=app_row.job_id,
            )

    db.commit()
    return created_count, emails_sent
