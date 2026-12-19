"""Timezone-aware scheduling utilities for 10:00 AM IST (Asia/Kolkata)."""

from __future__ import annotations

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
UTC = ZoneInfo("UTC")


def next_scheduled_run_ist(
    target_hour: int = 10,
    target_minute: int = 0,
    now: datetime | None = None,
) -> datetime:
    """Compute the next 10:00 AM Asia/Kolkata run timestamp."""
    current = now.astimezone(IST) if now else datetime.now(IST)
    candidate = datetime.combine(current.date(), time(target_hour, target_minute), tzinfo=IST)
    if candidate <= current:
        candidate += timedelta(days=1)
    return candidate


def ist_to_utc_cron(hour_ist: int = 10, minute_ist: int = 0) -> str:
    """Convert a daily IST time (UTC+5:30, no DST) into a standard 5-field UTC cron expression."""
    total_minutes_ist = hour_ist * 60 + minute_ist
    total_minutes_utc = (total_minutes_ist - 330) % (24 * 60)
    utc_hour, utc_min = divmod(total_minutes_utc, 60)
    return f"{utc_min} {utc_hour} * * *"
