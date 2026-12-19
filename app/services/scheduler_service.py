"""Background APScheduler lifecycle, token pruning, discovery/matching/notification cycle."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any

import httpx
from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import get_web_settings
from app.core.logging import get_logger
from app.db.base import utc_now
from app.db.models import RevokedToken, User
from app.db.session import SessionLocal
from app.schemas.notifications import SchedulerCycleResult
from app.services.discovery_service import run_discovery
from app.services.matching_service import ensure_matches_for_user, recompute_matches_for_user
from app.services.notification_service import EmailSender, dispatch_notifications_for_user

logger = get_logger("services.scheduler")

_scheduler: BackgroundScheduler | None = None


def prune_expired_revoked_tokens(db: Session, *, now: datetime | None = None) -> int:
    """Remove expired JWT jti rows from `revoked_tokens`."""
    current_now = now or utc_now()
    result = db.execute(delete(RevokedToken).where(RevokedToken.expires_at < current_now))
    db.commit()
    return int(result.rowcount or 0)


def run_scheduled_cycle(
    db: Session,
    *,
    run_job_discovery: bool = True,
    transport: httpx.BaseTransport | None = None,
    email_sender: EmailSender | None = None,
    now: datetime | None = None,
) -> SchedulerCycleResult:
    """Run one background cycle: prune tokens, discover jobs, score matches, dispatch notifications."""
    current_now = now or utc_now()
    pruned = prune_expired_revoked_tokens(db, now=current_now)

    discovered_new = 0
    if run_job_discovery:
        try:
            disc_res = run_discovery(db, transport=transport)
            discovered_new = disc_res.new_count
        except Exception as exc:
            logger.error("Scheduled discovery run failed: %s", exc)
            db.rollback()

    onboarded_users = list(
        db.scalars(
            select(User).where(
                User.is_active.is_(True),
                User.onboarding_completed.is_(True),
            )
        ).all()
    )

    users_matched = 0
    notifications_created = 0
    emails_sent = 0

    for user in onboarded_users:
        try:
            if discovered_new > 0:
                recompute_matches_for_user(db, user.id)
            else:
                ensure_matches_for_user(db, user.id)
            users_matched += 1
        except Exception as exc:
            logger.error("Scheduled matching failed for user_id=%s: %s", user.id, exc)
            db.rollback()

        try:
            created, sent = dispatch_notifications_for_user(
                db,
                user,
                discovered_new=discovered_new,
                email_sender=email_sender,
                now=current_now,
            )
            notifications_created += created
            emails_sent += sent
        except Exception as exc:
            logger.error("Scheduled notification dispatch failed for user_id=%s: %s", user.id, exc)
            db.rollback()

    return SchedulerCycleResult(
        pruned_tokens=pruned,
        discovered_new=discovered_new,
        users_matched=users_matched,
        notifications_created=notifications_created,
        emails_sent=emails_sent,
    )


def _scheduled_job_runner() -> None:
    with SessionLocal() as db:
        res = run_scheduled_cycle(db, run_job_discovery=True)
        logger.info(
            "Scheduler cycle completed: pruned=%s new_jobs=%s users=%s notifs=%s emails=%s",
            res.pruned_tokens,
            res.discovered_new,
            res.users_matched,
            res.notifications_created,
            res.emails_sent,
        )


def register_scheduler(
    app: Any = None,
    *,
    job_fn: Callable[[], None] | None = None,
) -> BackgroundScheduler | None:
    """Start APScheduler BackgroundScheduler when SCHEDULER_ENABLED=true."""
    global _scheduler
    settings = get_web_settings()
    if not settings.scheduler_enabled:
        logger.info("Background scheduler disabled (SCHEDULER_ENABLED=false).")
        return None

    if _scheduler is not None and _scheduler.running:
        return _scheduler

    scheduler = BackgroundScheduler(timezone="UTC")
    target = job_fn or _scheduled_job_runner
    scheduler.add_job(
        target,
        trigger="interval",
        hours=6,
        id="aicm_periodic_cycle",
        replace_existing=True,
        coalesce=True,
        max_instances=1,
    )
    scheduler.start()
    _scheduler = scheduler
    if app is not None and hasattr(app, "state"):
        app.state.scheduler = scheduler
    logger.info("Started APScheduler BackgroundScheduler.")
    return scheduler


def shutdown_scheduler() -> None:
    """Stop the running BackgroundScheduler cleanly if active."""
    global _scheduler
    if _scheduler is not None:
        try:
            if _scheduler.running:
                _scheduler.shutdown(wait=False)
        except Exception as exc:
            logger.warning("Error shutting down scheduler: %s", exc)
        finally:
            _scheduler = None
            logger.info("Stopped APScheduler BackgroundScheduler.")
