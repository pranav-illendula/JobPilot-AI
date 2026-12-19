"""Phase 6 security and live-website API journey tests."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from app.core.security import is_safe_http_url
from app.db.session import init_db
from app.web import app


def _register(client: TestClient, suffix: str) -> tuple[str, str]:
    email = f"phase6-{suffix}-{uuid.uuid4().hex[:8]}@example.com"
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPass123!", "full_name": "Phase Six Candidate"},
    )
    assert response.status_code == 201
    token = response.json()["access_token"]
    return token, email


def test_phase6_security_helpers_and_unconfigured_oauth() -> None:
    assert not is_safe_http_url("http://127.0.0.1/admin")
    assert not is_safe_http_url("file:///tmp/resume.pdf")
    assert not is_safe_http_url("https://10.0.0.1/private")

    client = TestClient(app)
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    oauth = client.get("/api/v1/auth/oauth/google/login")
    assert oauth.status_code in (200, 501)


def test_phase6_live_api_journey_and_cross_user_isolation() -> None:
    init_db()
    client = TestClient(app)

    token_a, email_a = _register(client, "a")
    token_b, email_b = _register(client, "b")
    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    me_a = client.get("/api/v1/auth/me", headers=headers_a)
    me_b = client.get("/api/v1/auth/me", headers=headers_b)
    assert me_a.status_code == 200
    assert me_b.status_code == 200
    assert me_a.json()["email"] == email_a
    assert me_b.json()["email"] == email_b

    onboarding = client.put(
        "/api/v1/onboarding",
        headers=headers_a,
        json={
            "complete": True,
            "current_step": 15,
            "opportunity_types": ["Full-time"],
            "current_status": "Fresher",
            "employment_preference": "Flexible",
            "work_modes": ["Remote", "Hybrid"],
            "country": "India",
            "city": "Hyderabad",
            "compensation": {"currency": "USD", "unit": "annual", "negotiable": True},
            "primary_domains": ["Software Development/SDE", "Backend"],
            "skills": [{"name": "Python", "proficiency": "Intermediate", "category": "language", "source": "onboarding"}],
            "education": [{"highest_qualification": "Bachelor's", "degree": "B.Tech", "institution": "Example University", "graduation_year": 2026, "is_primary": True}],
            "practical_experience": [],
            "preferred_opportunity_level": "Fresher",
            "availability": "Immediately",
            "additional_flags": ["Fresher-friendly"],
        },
    )
    assert onboarding.status_code == 200
    assert onboarding.json()["is_completed"] is True

    dashboard = client.get("/api/v1/dashboard/summary", headers=headers_a)
    assert dashboard.status_code == 200
    for key in (
        "total_relevant",
        "excellent",
        "strong",
        "stretch",
        "saved_count",
        "applied_count",
        "unread_notifications",
    ):
        assert key in dashboard.json()

    jobs_a = client.get("/api/v1/jobs?page=1&page_size=20", headers=headers_a)
    assert jobs_a.status_code == 200
    assert "items" in jobs_a.json()

    gated_b = client.get("/api/v1/dashboard/summary", headers=headers_b)
    assert gated_b.status_code == 403
    assert gated_b.json()["detail"]["code"] == "ONBOARDING_REQUIRED"


def test_phase6_resume_upload_requires_explicit_consent() -> None:
    init_db()
    client = TestClient(app)
    token, _ = _register(client, "consent")
    headers = {"Authorization": f"Bearer {token}"}

    response = client.post(
        "/api/v1/resumes/upload",
        headers=headers,
        data={"consent_accepted": "false"},
        files={"file": ("resume.pdf", b"%PDF-1.4", "application/pdf")},
    )
    assert response.status_code == 400
