"""Tests for Phase 1 15-question onboarding, conditional fields, profile editing, and UTCDateTime."""

from __future__ import annotations

from datetime import timezone
from pathlib import Path

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.v1 import auth as auth_router
from app.api.v1 import onboarding as onboarding_router
from app.api.v1 import profile as profile_router
from app.api.v1.deps import require_onboarded
from app.core.config import clear_settings_cache
from app.core.constants import CANONICAL_TECH_DOMAINS, Q14_JOB_SOURCES
from app.core.rate_limit import reset_rate_limiter
from app.db.models import User
from app.db.session import SessionLocal, configure_database, init_db


@pytest.fixture()
def onboarding_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "test_m1_onboarding.db"
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file.as_posix()}")
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "false")
    clear_settings_cache()
    reset_rate_limiter()

    eng = configure_database(f"sqlite:///{db_file.as_posix()}")
    init_db(eng)

    app = FastAPI()
    app.include_router(auth_router.router, prefix="/api/v1")
    app.include_router(onboarding_router.router, prefix="/api/v1")
    app.include_router(profile_router.router, prefix="/api/v1")

    @app.get("/api/v1/gated-jobs")
    def gated_jobs(user: User = Depends(require_onboarded)):
        return {"unlocked": True, "user_id": user.id}

    with TestClient(app) as client:
        yield client

    eng.dispose()
    reset_rate_limiter()
    clear_settings_cache()


def _register_and_token(client: TestClient, email: str, password: str = "Pass12345!") -> tuple[str, dict]:
    resp = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "full_name": "Candidate One"},
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return data["access_token"], data["user"]


def test_onboarding_gate_partial_draft_and_conditional_validation(onboarding_client: TestClient):
    token, _ = _register_and_token(onboarding_client, "fresher@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    # Gated route blocks un-onboarded user with 403 ONBOARDING_REQUIRED
    gated = onboarding_client.get("/api/v1/gated-jobs", headers=headers)
    assert gated.status_code == 403
    assert gated.json()["detail"]["code"] == "ONBOARDING_REQUIRED"

    # Partial save (complete=false) stores draft without unlocking onboarding_completed
    draft = onboarding_client.put(
        "/api/v1/onboarding",
        headers=headers,
        json={
            "complete": False,
            "current_step": 4,
            "opportunity_types": ["Internship"],
            "current_status": "Student",
            "employment_preference": "Part-time",
            "work_modes": ["Remote"],
            "remote_flexibility": "remote_anywhere",
        },
    )
    assert draft.status_code == 200
    assert draft.json()["is_completed"] is False
    assert draft.json()["current_step"] == 4

    gated_still = onboarding_client.get("/api/v1/gated-jobs", headers=headers)
    assert gated_still.status_code == 403

    # Conditional Q12 check: Internship selected without internship_durations fails complete=true
    missing_q12 = onboarding_client.put(
        "/api/v1/onboarding",
        headers=headers,
        json={
            "complete": True,
            "current_step": 15,
            "domains": ["AI/ML", "GenAI/LLM/AI Agents", "Backend"],
            "skills": [{"name": "Python", "proficiency": "Advanced", "category": "language"}],
            "preferred_opportunity_level": "Fresher",
            "availability": "Immediately",
        },
    )
    assert missing_q12.status_code == 422
    assert any("Q12" in e for e in missing_q12.json()["detail"]["errors"])

    # Conditional Q2 check: Working professional without experience_years/months fails complete=true
    exp_token, _ = _register_and_token(onboarding_client, "experienced@example.com")
    missing_q2_exp = onboarding_client.put(
        "/api/v1/onboarding",
        headers={"Authorization": f"Bearer {exp_token}"},
        json={
            "complete": True,
            "current_step": 15,
            "opportunity_types": ["Full-time"],
            "current_status": "Working professional",
            "employment_preference": "Full-time",
            "work_modes": ["Remote", "Hybrid"],
            "primary_domains": ["Backend", "Cloud/DevOps/SRE"],
            "skills": [{"name": "Go", "proficiency": "Expert", "category": "language"}],
            "preferred_opportunity_level": "Senior",
            "availability": "Within 30 days",
        },
    )
    assert missing_q2_exp.status_code == 422
    assert any("Q2" in e for e in missing_q2_exp.json()["detail"]["errors"])


def test_india_location_options_and_working_professional_only_experience(onboarding_client: TestClient):
    token, _ = _register_and_token(onboarding_client, "india-defaults@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    locations = onboarding_client.get(
        "/api/v1/onboarding/options/locations?country=India&query=beng",
        headers=headers,
    )
    assert locations.status_code == 200
    assert "India" in locations.json()["countries"]
    assert locations.json()["cities"] == ["Bengaluru"]

    working = onboarding_client.put(
        "/api/v1/onboarding",
        headers=headers,
        json={"current_status": "Working professional", "experience_years": 4, "experience_months": 6},
    )
    assert working.status_code == 200

    student = onboarding_client.put(
        "/api/v1/onboarding",
        headers=headers,
        json={"current_status": "Student"},
    )
    assert student.status_code == 200
    answers = onboarding_client.get("/api/v1/onboarding", headers=headers).json()["answers"]
    assert "experience_years" not in answers
    assert "experience_months" not in answers
    profile = onboarding_client.get("/api/v1/profile", headers=headers).json()["profile"]
    assert profile["experience_years"] == 0
    assert profile["experience_months"] == 0
    assert profile["country"] == "India"
    preferences = onboarding_client.get("/api/v1/profile", headers=headers).json()["preferences"]
    assert preferences["compensation_currency"] == "INR"

    invalid_status = onboarding_client.put(
        "/api/v1/onboarding",
        headers=headers,
        json={"current_status": "Unemployed/Job seeker"},
    )
    assert invalid_status.status_code == 422


def test_complete_15q_onboarding_fresher_non_reprompt_and_profile_editing(onboarding_client: TestClient):
    # Verify canonical domain & Q14 source coverage
    assert len(CANONICAL_TECH_DOMAINS) == 17  # 16 domains + Other
    assert "Glassdoor" in Q14_JOB_SOURCES

    token, _ = _register_and_token(onboarding_client, "grad2026@example.com", "GradPass123!")
    headers = {"Authorization": f"Bearer {token}"}

    payload = {
        "complete": True,
        "current_step": 15,
        "headline": "B.Tech CS Student targeting AI/ML & Backend Internships",
        "opportunity_types": ["Internship", "Full-time"],
        "current_status": "Student",
        "employment_preference": "Both",
        "work_modes": ["Remote", "Hybrid"],
        "remote_flexibility": "remote_country_only",
        "preferred_countries": ["India", "Remote Global"],
        "preferred_cities": ["Hyderabad", "Bengaluru"],
        "preferred_regions": ["APAC"],
        "country": "India",
        "city": "Hyderabad",
        "work_authorizations": ["India"],
        "compensation": {
            "currency": "INR",
            "min_amount": 20000,
            "preferred_amount": 35000,
            "unit": "monthly_stipend",
            "negotiable": True,
            "by_type": {
                "Internship": {
                    "currency": "INR",
                    "min_amount": 20000,
                    "preferred_amount": 35000,
                    "unit": "monthly_stipend",
                    "negotiable": True,
                },
                "Full-time": {
                    "currency": "INR",
                    "min_amount": 1000000,
                    "preferred_amount": 1500000,
                    "unit": "annual",
                    "negotiable": True,
                },
            },
        },
        # Flat domains list tests auto primary/secondary split (first 2 primary, rest secondary)
        "domains": ["AI/ML", "GenAI/LLM/AI Agents", "Backend"],
        "custom_domains": ["Multi-Agent Systems"],
        "skills": [
            {"name": "Python", "proficiency": "Advanced", "category": "language"},
            {"name": "FastAPI", "proficiency": "Intermediate", "category": "framework"},
            {"name": "PyTorch", "proficiency": "Intermediate", "category": "library"},
        ],
        "education": [
            {
                "highest_qualification": "Bachelor's",
                "degree": "B.Tech",
                "specialization": "Computer Science & Engineering",
                "institution": "Example Institute of Technology",
                "graduation_year": 2027,
                "current_academic_year": "3rd Year",
                "gpa_or_percentage": 8.4,
                "gpa_scale": 10.0,
                "is_primary": True,
            }
        ],
        # Optional Q9 empty practical_experience permitted for freshers
        "practical_experience": [],
        "github_url": "https://github.com/example-student",
        "linkedin_url": "",
        "portfolio_url": "",
        "website_url": "",
        "preferred_opportunity_level": "Fresher",
        "availability": "Immediately",
        "internship_durations": ["2–3 months", "4–6 months"],
        "organization_preferences": ["Startups", "Research labs"],
        "preferred_sources": ["Official company career pages", "Glassdoor", "Wellfound"],
        "additional_flags": ["Fresher-friendly", "Paid only", "Mentorship opportunities"],
        "custom_preferences": ["Open to AI research mentorship"],
    }

    res = onboarding_client.put("/api/v1/onboarding", headers=headers, json=payload)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["is_completed"] is True
    summary = body["profile_summary"]
    assert summary["primary_domains"] == ["AI/ML", "GenAI/LLM/AI Agents"]
    assert summary["secondary_domains"] == ["Backend"]
    assert summary["custom_domains"] == ["Multi-Agent Systems"]
    assert "Python" in summary["searchable_representation"]
    assert summary["search_configuration"]["preferred_sources"] == [
        "Official company career pages",
        "Glassdoor",
        "Wellfound",
    ]
    assert summary["eligibility_constraints"]["paid_only"] is True
    assert summary["eligibility_constraints"]["actual_experience_months"] == 0

    # Gated endpoint now succeeds
    gated = onboarding_client.get("/api/v1/gated-jobs", headers=headers)
    assert gated.status_code == 200
    assert gated.json()["unlocked"] is True

    # Subsequent login must NOT re-prompt onboarding
    login_resp = onboarding_client.post(
        "/api/v1/auth/login",
        json={"email": "grad2026@example.com", "password": "GradPass123!"},
    )
    assert login_resp.status_code == 200
    assert login_resp.json()["user"]["onboarding_completed"] is True

    # Read & edit persistent profile without re-triggering onboarding
    prof_get = onboarding_client.get("/api/v1/profile", headers=headers)
    assert prof_get.status_code == 200
    prof_data = prof_get.json()
    assert prof_data["onboarding_completed"] is True
    assert len(prof_data["skills"]) == 3
    assert prof_data["preferences"]["compensation_by_type"]["Internship"]["unit"] == "monthly_stipend"

    prof_upd = onboarding_client.put(
        "/api/v1/profile",
        headers=headers,
        json={
            "profile": {
                "headline": "Updated AI Engineer Profile",
                "city": "Bengaluru",
            },
            "skills": [
                {"name": "Python", "proficiency": "Expert", "category": "language"},
                {"name": "Docker", "proficiency": "Intermediate", "category": "tool"},
            ],
            "experience": [
                {
                    "entry_type": "academic_project",
                    "title": "RAG Document Assistant",
                    "organization": "University Lab",
                    "tech_stack": ["Python", "FastAPI"],
                    "description": "Built a local RAG pipeline.",
                }
            ],
        },
    )
    assert prof_upd.status_code == 200, prof_upd.text
    updated = prof_upd.json()
    assert updated["onboarding_completed"] is True
    assert updated["profile"]["headline"] == "Updated AI Engineer Profile"
    assert updated["profile"]["city"] == "Bengaluru"
    assert {s["name"] for s in updated["skills"]} == {"Python", "Docker"}
    assert "Docker" in updated["profile"]["searchable_representation"]
    assert len(updated["experience"]) == 1
    assert updated["experience"][0]["title"] == "RAG Document Assistant"

    # Verify UTCDateTime returns timezone-aware UTC datetimes on SQLite
    with SessionLocal() as db:
        u = db.scalar(select(User).where(User.email == "grad2026@example.com"))
        assert u is not None
        assert u.created_at.tzinfo == timezone.utc
        assert u.updated_at.tzinfo == timezone.utc
