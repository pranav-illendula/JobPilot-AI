"""Tests for Phase 5 Notifications, Cadence Gating, Deduplication, SMTP Hook, and Scheduler."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.ai.embeddings import clear_embedding_provider_cache
from app.api.v1 import auth as auth_router
from app.api.v1 import notifications as notifications_router
from app.api.v1 import onboarding as onboarding_router
from app.core.config import clear_settings_cache
from app.core.rate_limit import reset_rate_limiter
from app.db.models import (
    Application,
    Company,
    JobListing,
    JobSkill,
    JobSource,
    Notification,
    RevokedToken,
    Skill,
    User,
)
from app.db.session import SessionLocal, configure_database, init_db
from app.services.matching_service import recompute_matches_for_user
from app.services.notification_service import dispatch_notifications_for_user
from app.services.onboarding_service import get_or_create_skill
from app.services.scheduler_service import (
    prune_expired_revoked_tokens,
    register_scheduler,
    run_scheduled_cycle,
    shutdown_scheduler,
)


@pytest.fixture()
def notif_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "test_m5_notifications.db"
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file.as_posix()}")
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "false")
    monkeypatch.setenv("EMBEDDING_BACKEND", "tfidf")
    monkeypatch.setenv("SCHEDULER_ENABLED", "false")
    clear_settings_cache()
    clear_embedding_provider_cache()
    reset_rate_limiter()

    eng = configure_database(f"sqlite:///{db_file.as_posix()}")
    init_db(eng)

    app = FastAPI()
    app.include_router(auth_router.router, prefix="/api/v1")
    app.include_router(onboarding_router.router, prefix="/api/v1")
    app.include_router(notifications_router.router, prefix="/api/v1")

    with TestClient(app) as client:
        yield client, app

    shutdown_scheduler()
    eng.dispose()
    reset_rate_limiter()
    clear_embedding_provider_cache()
    clear_settings_cache()


def _register_and_onboard(client: TestClient, email: str) -> tuple[str, dict]:
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Notif Candidate"},
    )
    assert reg.status_code == 201, reg.text
    token = reg.json()["access_token"]
    user = reg.json()["user"]

    payload = {
        "complete": True,
        "current_step": 15,
        "headline": "AI/ML & Backend Developer",
        "opportunity_types": ["Internship", "Full-time"],
        "current_status": "Student",
        "experience_years": 0,
        "experience_months": 0,
        "employment_preference": "Both",
        "work_modes": ["Remote"],
        "remote_flexibility": "remote_anywhere",
        "preferred_countries": ["India"],
        "preferred_cities": ["Hyderabad"],
        "country": "India",
        "city": "Hyderabad",
        "work_authorizations": ["India"],
        "primary_domains": ["AI/ML"],
        "secondary_domains": ["Backend"],
        "skills": [
            {"name": "Python", "proficiency": "Expert", "category": "language"},
            {"name": "FastAPI", "proficiency": "Advanced", "category": "framework"},
            {"name": "PyTorch", "proficiency": "Advanced", "category": "library"},
        ],
        "education": [
            {
                "highest_qualification": "Bachelor's",
                "degree": "B.Tech",
                "specialization": "Computer Science",
                "institution": "Tech University",
                "graduation_year": 2027,
                "gpa_or_percentage": 8.5,
                "gpa_scale": 10.0,
                "is_primary": True,
            }
        ],
        "preferred_opportunity_level": "Fresher",
        "availability": "Immediately",
        "internship_durations": ["2–3 months", "4–6 months"],
        "organization_preferences": ["Startups"],
    }
    onb = client.put(
        "/api/v1/onboarding",
        headers={"Authorization": f"Bearer {token}"},
        json=payload,
    )
    assert onb.status_code == 200, onb.text
    return token, user


def _seed_closing_high_match_job(db, now: datetime) -> JobListing:
    company = Company(
        name="FastShip AI",
        normalized_name="fastship ai",
        website="https://fastship.example.com",
        organization_type="Startups",
    )
    source = JobSource(
        source_key="greenhouse",
        display_name="Greenhouse",
        source_type="ats_feed",
    )
    db.add_all([company, source])
    db.flush()

    job = JobListing(
        external_job_id="JOB-NOTIF-1",
        company_id=company.id,
        source_id=source.id,
        title="AI/ML Intern",
        company_name="FastShip AI",
        company_website="https://fastship.example.com",
        description="Build Python, FastAPI, and PyTorch ML services.",
        description_hash="hash-notif-1",
        technical_domain="AI/ML",
        opportunity_type="Internship",
        employment_arrangement="Internship",
        experience_level="Entry-level/Fresher",
        experience_requirement="0-1 years",
        min_experience_years=0.0,
        education_requirement="Bachelor's",
        location="Remote Worldwide",
        country="Worldwide",
        work_mode="Remote",
        remote_scope="anywhere",
        work_authorization_required="Unavailable",
        compensation_text="Stipend",
        compensation_min_normalized=25000.0,
        compensation_max_normalized=25000.0,
        currency="INR",
        internship_duration="3 months",
        duration_months=3.0,
        application_deadline=now + timedelta(days=2),
        deadline_text="In 2 days",
        posting_date=now - timedelta(days=1),
        posting_date_text="Yesterday",
        source_platform="greenhouse",
        original_application_url="https://boards.greenhouse.io/fastship/jobs/1",
        canonical_url="https://boards.greenhouse.io/fastship/jobs/1",
        is_verified=True,
        listing_status="Active",
    )
    db.add(job)
    db.flush()
    for sk_name in ("Python", "FastAPI", "PyTorch"):
        sk: Skill = get_or_create_skill(db, sk_name)
        db.add(JobSkill(job_id=job.id, skill_id=sk.id, requirement_type="required"))
    db.commit()
    db.refresh(job)
    return job


def test_notification_categories_dedup_preferences_and_isolation(notif_env):
    client, _app = notif_env
    token_a, user_a = _register_and_onboard(client, "usera@example.com")
    token_b, _user_b = _register_and_onboard(client, "userb@example.com")
    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    # Preferences CRUD
    pref_get = client.get("/api/v1/notifications/preferences", headers=headers_a)
    assert pref_get.status_code == 200
    assert pref_get.json()["high_match_freq"] == "realtime"
    assert pref_get.json()["high_match_min_score"] == 85.0

    pref_put = client.put(
        "/api/v1/notifications/preferences",
        headers=headers_a,
        json={"high_match_min_score": 80.0, "email_enabled": True},
    )
    assert pref_put.status_code == 200
    assert pref_put.json()["high_match_min_score"] == 80.0
    assert pref_put.json()["email_enabled"] is True

    fixed_now = datetime(2026, 12, 16, 10, 0, tzinfo=timezone.utc)  # 2026-W51

    with SessionLocal() as db:
        job = _seed_closing_high_match_job(db, fixed_now)
        u_a = db.scalar(select(User).where(User.id == user_a["id"]))
        assert u_a is not None
        matches = recompute_matches_for_user(db, u_a.id)
        assert matches and matches[0].overall_score >= 85.0

        # Seed a stale application (> 7 days unchanged) for application_followup
        stale_app = Application(
            user_id=u_a.id,
            job_id=job.id,
            status="Applied",
            notes="Submitted via Greenhouse",
            created_at=fixed_now - timedelta(days=10),
            updated_at=fixed_now - timedelta(days=8),
        )
        db.add(stale_app)
        db.commit()
        db.refresh(stale_app)

        sent_emails: list[tuple[str, str, str]] = []

        def fake_smtp(to_email: str, subject: str, body: str) -> bool:
            sent_emails.append((to_email, subject, body))
            return True

        created_1, emails_1 = dispatch_notifications_for_user(
            db,
            u_a,
            discovered_new=1,
            email_sender=fake_smtp,
            now=fixed_now,
        )
        assert created_1 == 5
        assert emails_1 == 5
        assert len(sent_emails) == 5

        # Running again on the same day/week MUST NOT create duplicates
        created_2, emails_2 = dispatch_notifications_for_user(
            db,
            u_a,
            discovered_new=1,
            email_sender=fake_smtp,
            now=fixed_now,
        )
        assert created_2 == 0
        assert emails_2 == 0

        rows = list(db.scalars(select(Notification).where(Notification.user_id == u_a.id)).all())
        categories = {r.category for r in rows}
        assert categories == {
            "daily_discovery",
            "weekly_summary",
            "high_match",
            "deadline_reminder",
            "application_followup",
        }
        dedup_keys = {r.category: r.dedup_key for r in rows}
        assert dedup_keys["daily_discovery"] == "daily_discovery:2026-12-16"
        assert dedup_keys["weekly_summary"] == "weekly_summary:2026-W51"
        assert dedup_keys["high_match"] == f"high_match:{job.id}"
        assert dedup_keys["deadline_reminder"] == f"deadline_reminder:{job.id}:2026-12-16"
        assert dedup_keys["application_followup"] == f"application_followup:{stale_app.id}:2026-W51"
        assert all(r.email_sent is True for r in rows)

    # API read / unread filtering / mark-read / read-all + cross-user isolation
    list_res = client.get("/api/v1/notifications?unread_only=true", headers=headers_a)
    assert list_res.status_code == 200
    assert list_res.json()["unread_count"] == 5
    first_notif_id = list_res.json()["notifications"][0]["id"]

    # User B cannot see or mark User A's notification
    assert client.get("/api/v1/notifications", headers=headers_b).json()["notifications"] == []
    assert client.patch(f"/api/v1/notifications/{first_notif_id}/read", headers=headers_b).status_code == 404

    mark_one = client.patch(f"/api/v1/notifications/{first_notif_id}/read", headers=headers_a)
    assert mark_one.status_code == 200
    assert mark_one.json()["is_read"] is True

    unread_after_one = client.get("/api/v1/notifications?unread_only=true", headers=headers_a)
    assert unread_after_one.json()["unread_count"] == 4

    mark_all = client.post("/api/v1/notifications/read-all", headers=headers_a)
    assert mark_all.status_code == 200
    assert mark_all.json()["marked_count"] == 4
    assert client.get("/api/v1/notifications?unread_only=true", headers=headers_a).json()["unread_count"] == 0


def test_frequency_off_suppression_token_pruning_and_scheduler_lifecycle(
    notif_env, monkeypatch: pytest.MonkeyPatch
):
    client, app = notif_env
    token_a, user_a = _register_and_onboard(client, "sched@example.com")
    headers_a = {"Authorization": f"Bearer {token_a}"}

    # Turn ALL notification frequencies off
    off_res = client.put(
        "/api/v1/notifications/preferences",
        headers=headers_a,
        json={
            "daily_discovery_freq": "off",
            "weekly_summary_freq": "off",
            "high_match_freq": "off",
            "deadline_reminder_freq": "off",
            "application_followup_freq": "off",
            "email_enabled": False,
        },
    )
    assert off_res.status_code == 200

    fixed_now = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)
    with SessionLocal() as db:
        _seed_closing_high_match_job(db, fixed_now)

        # Insert 1 expired and 1 active revoked token
        db.add_all(
            [
                RevokedToken(
                    jti="expired-jti",
                    user_id=user_a["id"],
                    expires_at=fixed_now - timedelta(hours=2),
                ),
                RevokedToken(
                    jti="active-jti",
                    user_id=user_a["id"],
                    expires_at=fixed_now + timedelta(hours=2),
                ),
            ]
        )
        db.commit()

        pruned = prune_expired_revoked_tokens(db, now=fixed_now)
        assert pruned == 1
        remaining_jtis = {r.jti for r in db.scalars(select(RevokedToken)).all()}
        assert remaining_jtis == {"active-jti"}

        # Run scheduled cycle with discovery disabled for offline determinism
        cycle_res = run_scheduled_cycle(db, run_job_discovery=False, now=fixed_now)
        assert cycle_res.users_matched == 1
        assert cycle_res.notifications_created == 0  # All turned off!
        assert cycle_res.emails_sent == 0

    # Scheduler lifecycle gated by SCHEDULER_ENABLED
    assert register_scheduler(app) is None

    monkeypatch.setenv("SCHEDULER_ENABLED", "true")
    clear_settings_cache()
    sched = register_scheduler(app, job_fn=lambda: None)
    assert sched is not None
    assert sched.running is True
    assert app.state.scheduler is sched
    shutdown_scheduler()
    assert sched.running is False
