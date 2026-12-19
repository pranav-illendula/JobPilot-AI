"""Tests for Phase 4 Dashboard, Job Feed Filtering/Sorting, Save/Dismiss, Applications & Web App."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import clear_settings_cache
from app.core.constants import APPLICATION_STATUSES
from app.core.rate_limit import reset_rate_limiter
from app.db.models import (
    Application,
    Company,
    JobListing,
    JobSkill,
    JobSource,
    Notification,
    SavedJob,
    Skill,
    TailoredResume,
    UploadedResume,
)
from app.db.session import SessionLocal, configure_database, init_db
from app.services.onboarding_service import get_or_create_skill
from app.web import create_app


@pytest.fixture()
def web_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "test_m4_web.db"
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file.as_posix()}")
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "false")
    monkeypatch.setenv("EMBEDDING_BACKEND", "tfidf")
    monkeypatch.setenv("SCHEDULER_ENABLED", "false")
    clear_settings_cache()
    reset_rate_limiter()

    eng = configure_database(f"sqlite:///{db_file.as_posix()}")
    init_db(eng)

    app = create_app()
    with TestClient(app) as client:
        yield client

    eng.dispose()
    reset_rate_limiter()
    clear_settings_cache()


def _register_and_onboard(
    client: TestClient,
    email: str,
    *,
    complete_onboarding: bool = True,
) -> tuple[str, dict]:
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Candidate M4"},
    )
    assert reg.status_code == 201, reg.text
    token = reg.json()["access_token"]
    user = reg.json()["user"]

    if not complete_onboarding:
        return token, user

    payload = {
        "complete": True,
        "current_step": 15,
        "headline": "AI/ML & Backend Engineer",
        "opportunity_types": ["Internship", "Full-time"],
        "current_status": "Student",
        "experience_years": 0,
        "experience_months": 0,
        "employment_preference": "Both",
        "work_modes": ["Remote"],
        "remote_flexibility": "remote_anywhere",
        "preferred_countries": ["India", "Remote Global"],
        "preferred_cities": ["Bengaluru"],
        "country": "India",
        "city": "Bengaluru",
        "work_authorizations": ["India"],
        "compensation": {
            "currency": "USD",
            "min_amount": 1000,
            "preferred_amount": 2000,
            "unit": "monthly_stipend",
            "negotiable": True,
            "by_type": {
                "Internship": {
                    "currency": "USD",
                    "min_amount": 500,
                    "preferred_amount": 1000,
                    "unit": "monthly_stipend",
                    "negotiable": True,
                },
                "Full-time": {
                    "currency": "USD",
                    "min_amount": 40000,
                    "preferred_amount": 60000,
                    "unit": "annual",
                    "negotiable": True,
                },
            },
        },
        "primary_domains": ["AI/ML", "Backend"],
        "secondary_domains": ["Full Stack"],
        "custom_domains": [],
        "skills": [
            {"name": "Python", "proficiency": "Expert", "category": "language"},
            {"name": "FastAPI", "proficiency": "Advanced", "category": "framework"},
            {"name": "PyTorch", "proficiency": "Advanced", "category": "library"},
            {"name": "PostgreSQL", "proficiency": "Intermediate", "category": "database"},
        ],
        "education": [
            {
                "highest_qualification": "Bachelor's",
                "degree": "B.Tech",
                "specialization": "Computer Science",
                "institution": "NIT Test",
                "graduation_year": 2027,
                "current_academic_year": "3rd Year",
                "gpa_or_percentage": 8.2,
                "gpa_scale": 10.0,
                "is_primary": True,
            }
        ],
        "practical_experience": [
            {
                "entry_type": "academic_project",
                "title": "FastAPI AI Matcher",
                "organization": "Lab",
                "description": "Python FastAPI PyTorch matching engine.",
                "tech_stack": ["Python", "FastAPI", "PyTorch"],
            }
        ],
        "preferred_opportunity_level": "Fresher",
        "availability": "Immediately",
        "internship_durations": ["2–3 months", "4–6 months"],
        "organization_preferences": ["Startups", "Product-based"],
        "preferred_sources": ["Official company career pages"],
        "additional_flags": ["Fresher-friendly"],
    }
    onb = client.put(
        "/api/v1/onboarding",
        headers={"Authorization": f"Bearer {token}"},
        json=payload,
    )
    assert onb.status_code == 200, onb.text
    return token, user


def _seed_job(
    db,
    *,
    external_id: str,
    title: str,
    company_name: str = "Acme AI",
    org_type: str = "Startup",
    technical_domain: str = "AI/ML",
    opportunity_type: str = "Internship",
    experience_level: str = "Entry-level/Fresher",
    min_experience_years: float | None = 0.0,
    location: str = "Remote Worldwide",
    country: str = "Global",
    work_mode: str = "Remote",
    remote_scope: str = "anywhere",
    work_authorization_required: str = "Unavailable",
    compensation_text: str = "$1,200 / month",
    compensation_min: float | None = 1200.0,
    compensation_max: float | None = 1500.0,
    currency: str = "USD",
    application_deadline: datetime | None = None,
    posting_date: datetime | None = None,
    created_at: datetime | None = None,
    description: str = "Build Python, FastAPI, and PyTorch AI pipelines.",
    required_skills: list[str] | None = None,
    preferred_skills: list[str] | None = None,
    is_verified: bool = True,
    listing_status: str = "Active",
) -> JobListing:
    company = db.scalar(select(Company).where(Company.normalized_name == company_name.lower()))
    if company is None:
        company = Company(
            name=company_name,
            normalized_name=company_name.lower(),
            website="https://acme.example.com",
            organization_type=org_type,
        )
        db.add(company)
        db.flush()

    source = db.scalar(select(JobSource).where(JobSource.source_key == "greenhouse"))
    if source is None:
        source = JobSource(
            source_key="greenhouse",
            display_name="Greenhouse",
            source_type="ats_feed",
        )
        db.add(source)
        db.flush()

    now = datetime.now(timezone.utc)
    job = JobListing(
        external_job_id=external_id,
        company_id=company.id,
        source_id=source.id,
        title=title,
        company_name=company_name,
        company_website="https://acme.example.com",
        description=description,
        description_hash=external_id,
        technical_domain=technical_domain,
        opportunity_type=opportunity_type,
        employment_arrangement=opportunity_type,
        experience_level=experience_level,
        experience_requirement="0-1 years",
        min_experience_years=min_experience_years,
        education_requirement="Bachelor's",
        location=location,
        country=country,
        work_mode=work_mode,
        remote_scope=remote_scope,
        work_authorization_required=work_authorization_required,
        compensation_text=compensation_text,
        compensation_min_normalized=compensation_min,
        compensation_max_normalized=compensation_max,
        currency=currency,
        internship_duration="3 months",
        duration_months=3.0,
        application_deadline=application_deadline,
        deadline_text="Available" if application_deadline else "Unavailable",
        posting_date=posting_date,
        posting_date_text="Recent" if posting_date else "Unavailable",
        source_platform="greenhouse",
        original_application_url=f"https://boards.greenhouse.io/acme/jobs/{external_id}",
        canonical_url=f"https://boards.greenhouse.io/acme/jobs/{external_id}",
        is_verified=is_verified,
        listing_status=listing_status,
        created_at=created_at or now,
        updated_at=created_at or now,
    )
    db.add(job)
    db.flush()

    for req_type, sk_list in (("required", required_skills or []), ("preferred", preferred_skills or [])):
        for sk_name in sk_list:
            sk_obj: Skill = get_or_create_skill(db, sk_name)
            db.add(
                JobSkill(
                    job_id=job.id,
                    skill_id=sk_obj.id,
                    requirement_type=req_type,
                )
            )
    db.commit()
    db.refresh(job)
    return job


def test_health_and_onboarding_gating(web_client: TestClient):
    health = web_client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    # Unauthenticated blocked
    assert web_client.get("/api/v1/dashboard/summary").status_code == 401
    assert web_client.get("/api/v1/jobs").status_code == 401
    assert web_client.get("/api/v1/applications").status_code == 401

    # Un-onboarded user blocked with 403 ONBOARDING_REQUIRED
    tok_raw, _ = _register_and_onboard(web_client, "raw@example.com", complete_onboarding=False)
    headers = {"Authorization": f"Bearer {tok_raw}"}

    for method, path in (
        ("GET", "/api/v1/dashboard/summary"),
        ("GET", "/api/v1/jobs"),
        ("GET", "/api/v1/jobs/some-id"),
        ("POST", "/api/v1/jobs/some-id/save"),
        ("DELETE", "/api/v1/jobs/some-id/save"),
        ("POST", "/api/v1/jobs/some-id/dismiss"),
        ("DELETE", "/api/v1/jobs/some-id/dismiss"),
        ("GET", "/api/v1/applications"),
        ("POST", "/api/v1/applications"),
    ):
        resp = web_client.request(method, path, headers=headers, json={"job_id": "x"} if method == "POST" and "applications" in path else None)
        assert resp.status_code == 403, f"{method} {path} returned {resp.status_code}: {resp.text}"
        assert resp.json()["detail"]["code"] == "ONBOARDING_REQUIRED"


def test_dashboard_summary_counts_and_lazy_ensure(web_client: TestClient):
    token, user = _register_and_onboard(web_client, "dash@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    now = datetime.now(timezone.utc)

    with SessionLocal() as db:
        # 1. Excellent match, upcoming deadline (3 days), newly discovered
        j_exc = _seed_job(
            db,
            external_id="JOB-DASH-1",
            title="AI/ML Intern",
            technical_domain="AI/ML",
            opportunity_type="Internship",
            required_skills=["Python", "FastAPI", "PyTorch"],
            application_deadline=now + timedelta(days=3),
            posting_date=now - timedelta(days=1),
            created_at=now - timedelta(hours=4),
        )
        # 2. Strong/Stretch match (different domain, some skills missing), deadline in 20 days, older created_at
        j_str = _seed_job(
            db,
            external_id="JOB-DASH-2",
            title="Backend Software Engineer",
            company_name="Beta Corp",
            org_type="MNC",
            technical_domain="Backend",
            opportunity_type="Full-time",
            experience_level="Junior",
            compensation_text="$50,000 / year",
            compensation_min=50000.0,
            compensation_max=55000.0,
            required_skills=["Python", "PostgreSQL", "Kafka", "Go"],
            application_deadline=now + timedelta(days=20),
            posting_date=now - timedelta(days=15),
            created_at=now - timedelta(days=15),
        )
        # 3. Ineligible high-skill job (US-only remote)
        _seed_job(
            db,
            external_id="JOB-DASH-3",
            title="AI/ML Intern US",
            technical_domain="AI/ML",
            opportunity_type="Internship",
            location="Remote (US only)",
            country="United States",
            remote_scope="country_restricted",
            work_authorization_required="US work authorization required",
            required_skills=["Python", "FastAPI", "PyTorch"],
            application_deadline=now + timedelta(days=5),
            created_at=now - timedelta(days=2),
        )
        # 4. Expired job (must be excluded from active dashboard/feed)
        _seed_job(
            db,
            external_id="JOB-DASH-EXP",
            title="Expired AI Intern",
            listing_status="Expired",
            required_skills=["Python"],
            application_deadline=now + timedelta(days=2),
        )

        # Unread notification for current user + 1 read notification
        db.add(
            Notification(
                user_id=user["id"],
                category="high_match",
                title="High Match Found",
                message="AI/ML Intern matches strongly.",
                job_id=j_exc.id,
                dedup_key=f"high_match:{j_exc.id}",
                is_read=False,
            )
        )
        db.add(
            Notification(
                user_id=user["id"],
                category="daily_discovery",
                title="Old Digest",
                message="Read item",
                dedup_key="daily_discovery:2026-01-01",
                is_read=True,
            )
        )
        db.commit()

    # Dashboard automatically lazy-ensures matches without manual /recompute
    resp = web_client.get("/api/v1/dashboard/summary", headers=headers)
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["total_relevant"] == 3
    assert data["excellent"] >= 1
    assert data["excellent"] + data["strong"] + data["stretch"] <= 3
    assert data["ineligible_count"] == 1
    assert data["newly_discovered"] == 2
    assert data["upcoming_deadlines"] == 2
    assert data["saved_count"] == 0
    assert data["applied_count"] == 0
    assert data["unread_notifications"] == 1

    # Save j_exc -> saved_count=1, applied_count=0 (status is 'Saved')
    save_r = web_client.post(f"/api/v1/jobs/{j_exc.id}/save", headers=headers)
    assert save_r.status_code == 200
    d2 = web_client.get("/api/v1/dashboard/summary", headers=headers).json()
    assert d2["saved_count"] == 1
    assert d2["applied_count"] == 0

    # Mark j_str as Applied -> applied_count=1
    app_r = web_client.post(
        "/api/v1/applications",
        headers=headers,
        json={"job_id": j_str.id, "status": "Applied", "notes": "Applied via portal"},
    )
    assert app_r.status_code == 201
    d3 = web_client.get("/api/v1/dashboard/summary", headers=headers).json()
    assert d3["applied_count"] == 1

    # Dismiss j_str -> total_relevant drops from 3 to 2
    dis_r = web_client.post(f"/api/v1/jobs/{j_str.id}/dismiss", headers=headers)
    assert dis_r.status_code == 200
    d4 = web_client.get("/api/v1/dashboard/summary", headers=headers).json()
    assert d4["total_relevant"] == 2


def test_job_feed_filters_and_portable_nulls_last_sorting(web_client: TestClient):
    token, _ = _register_and_onboard(web_client, "feed@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    now = datetime.now(timezone.utc)

    with SessionLocal() as db:
        j1 = _seed_job(
            db,
            external_id="JOB-FEED-1",
            title="GenAI Research Intern",
            company_name="Alpha Startup",
            org_type="Startup",
            technical_domain="AI/ML",
            opportunity_type="Internship",
            experience_level="Entry-level/Fresher",
            location="Remote Worldwide",
            country="Global",
            work_mode="Remote",
            compensation_text="$2,000 / month",
            compensation_min=2000.0,
            compensation_max=2500.0,
            application_deadline=now + timedelta(days=2),
            posting_date=now - timedelta(days=3),
            required_skills=["Python", "FastAPI", "PyTorch"],
            is_verified=True,
        )
        j2 = _seed_job(
            db,
            external_id="JOB-FEED-2",
            title="Backend Platform Engineer",
            company_name="MegaCorp",
            org_type="MNC",
            technical_domain="Backend",
            opportunity_type="Full-time",
            experience_level="Junior",
            location="Bengaluru, India",
            country="India",
            work_mode="On-site",
            remote_scope="onsite_only",
            compensation_text="$80,000 / year",
            compensation_min=80000.0,
            compensation_max=90000.0,
            application_deadline=now + timedelta(days=10),
            posting_date=now - timedelta(hours=6),
            required_skills=["Python", "PostgreSQL"],
            is_verified=False,
        )
        j3 = _seed_job(
            db,
            external_id="JOB-FEED-3",
            title="Data Science Intern",
            company_name="NullStats Labs",
            org_type="Research lab",
            technical_domain="Data Science",
            opportunity_type="Internship",
            experience_level="Entry-level/Fresher",
            location="Hyderabad, India",
            country="India",
            work_mode="Remote",
            compensation_text="Unavailable",
            compensation_min=None,
            compensation_max=None,
            application_deadline=None,
            posting_date=None,
            required_skills=["Python"],
            is_verified=True,
        )

    # Default feed surfaces both Eligible and Ineligible (j2 is On-site -> Ineligible for Remote-only candidate)
    feed = web_client.get("/api/v1/jobs", headers=headers)
    assert feed.status_code == 200, feed.text
    f_data = feed.json()
    assert f_data["total"] == 3
    by_id = {item["id"]: item for item in f_data["items"]}
    assert by_id[j1.id]["external_job_id"] == "JOB-FEED-1"
    assert by_id[j1.id]["hard_eligibility_passed"] is True
    assert by_id[j2.id]["hard_eligibility_passed"] is False
    assert by_id[j2.id]["eligibility_status"] == "Ineligible"

    # eligible_only=true hides Ineligible job j2
    elig = web_client.get("/api/v1/jobs?eligible_only=true", headers=headers).json()
    assert {item["id"] for item in elig["items"]} == {j1.id, j3.id}

    # Multi-facet filters
    assert [i["id"] for i in web_client.get("/api/v1/jobs?opportunity_type=Full-time", headers=headers).json()["items"]] == [j2.id]
    assert [i["id"] for i in web_client.get("/api/v1/jobs?domain=AI/ML", headers=headers).json()["items"]] == [j1.id]
    assert [i["id"] for i in web_client.get("/api/v1/jobs?location=Bengaluru", headers=headers).json()["items"]] == [j2.id]
    assert [i["id"] for i in web_client.get("/api/v1/jobs?work_mode=On-site", headers=headers).json()["items"]] == [j2.id]
    assert [i["id"] for i in web_client.get("/api/v1/jobs?experience_level=Junior", headers=headers).json()["items"]] == [j2.id]
    assert [i["id"] for i in web_client.get("/api/v1/jobs?company_type=Startups", headers=headers).json()["items"]] == [j1.id]
    assert [i["id"] for i in web_client.get("/api/v1/jobs?search=megacorp", headers=headers).json()["items"]] == [j2.id]

    ver = web_client.get("/api/v1/jobs?verified_only=true", headers=headers).json()
    assert {i["id"] for i in ver["items"]} == {j1.id, j3.id}

    # compensation_min > 0 MUST exclude NULL compensation_min_normalized (j3)
    comp = web_client.get("/api/v1/jobs?compensation_min=1000", headers=headers).json()
    assert {i["id"] for i in comp["items"]} == {j1.id, j2.id}

    # band filter
    exc_band = web_client.get("/api/v1/jobs?band=Excellent", headers=headers).json()
    assert all(i["match_band"] == "Excellent" for i in exc_band["items"])

    # Portable NULLS LAST sorting
    s_deadline = web_client.get("/api/v1/jobs?sort_by=closest_deadline", headers=headers).json()["items"]
    assert [i["id"] for i in s_deadline] == [j1.id, j2.id, j3.id]

    s_comp = web_client.get("/api/v1/jobs?sort_by=highest_compensation", headers=headers).json()["items"]
    assert [i["id"] for i in s_comp] == [j2.id, j1.id, j3.id]

    s_posted = web_client.get("/api/v1/jobs?sort_by=latest_posted", headers=headers).json()["items"]
    assert [i["id"] for i in s_posted] == [j2.id, j1.id, j3.id]

    # Pagination
    p1 = web_client.get("/api/v1/jobs?page=1&page_size=2", headers=headers).json()
    p2 = web_client.get("/api/v1/jobs?page=2&page_size=2", headers=headers).json()
    assert p1["total"] == 3 and len(p1["items"]) == 2
    assert p2["total"] == 3 and len(p2["items"]) == 1

    # Job detail endpoint includes 8-field match_breakdown & skills
    detail = web_client.get(f"/api/v1/jobs/{j1.id}", headers=headers)
    assert detail.status_code == 200
    d_json = detail.json()
    assert d_json["external_job_id"] == "JOB-FEED-1"
    assert len(d_json["skills"]) == 3
    assert "match_explanation" in d_json["match_breakdown"]
    assert "eligibility_assessment" in d_json["match_breakdown"]
    assert web_client.get("/api/v1/jobs/does-not-exist", headers=headers).status_code == 404


def test_save_unsave_sync_dismiss_and_user_isolation(web_client: TestClient):
    tok_a, user_a = _register_and_onboard(web_client, "usera@example.com")
    tok_b, user_b = _register_and_onboard(web_client, "userb@example.com")
    hdr_a = {"Authorization": f"Bearer {tok_a}"}
    hdr_b = {"Authorization": f"Bearer {tok_b}"}

    with SessionLocal() as db:
        job = _seed_job(db, external_id="JOB-SYNC-1", title="AI Backend Intern", required_skills=["Python"])

    # Save creates SavedJob + Application(status="Saved")
    s1 = web_client.post(f"/api/v1/jobs/{job.id}/save", headers=hdr_a)
    assert s1.status_code == 200
    assert s1.json()["is_saved"] is True
    assert s1.json()["application_status"] == "Saved"

    apps_a = web_client.get("/api/v1/applications", headers=hdr_a).json()
    assert apps_a["total"] == 1
    app_id = apps_a["items"][0]["id"]

    # User B sees nothing saved or applied
    assert web_client.get("/api/v1/applications", headers=hdr_b).json()["total"] == 0
    feed_b = web_client.get("/api/v1/jobs", headers=hdr_b).json()
    assert feed_b["items"][0]["is_saved"] is False
    assert feed_b["items"][0]["application_status"] is None

    # Unsave deletes Application ONLY when status is still "Saved"
    u1 = web_client.delete(f"/api/v1/jobs/{job.id}/save", headers=hdr_a)
    assert u1.status_code == 200
    assert u1.json()["is_saved"] is False
    assert u1.json()["application_status"] is None
    assert web_client.get("/api/v1/applications", headers=hdr_a).json()["total"] == 0

    # Save again -> transition to Applied -> Unsave MUST NOT delete Applied application!
    web_client.post(f"/api/v1/jobs/{job.id}/save", headers=hdr_a)
    apps_a2 = web_client.get("/api/v1/applications", headers=hdr_a).json()
    app_id2 = apps_a2["items"][0]["id"]
    upd = web_client.patch(
        f"/api/v1/applications/{app_id2}",
        headers=hdr_a,
        json={"status": "Applied", "notes": "Submitted manually"},
    )
    assert upd.status_code == 200
    assert upd.json()["applied_at"] is not None

    u2 = web_client.delete(f"/api/v1/jobs/{job.id}/save", headers=hdr_a)
    assert u2.status_code == 200
    assert u2.json()["is_saved"] is False
    assert u2.json()["application_status"] == "Applied"
    assert web_client.get("/api/v1/applications", headers=hdr_a).json()["total"] == 1

    # Re-saving an Applied job NEVER downgrades status back to "Saved"
    s2 = web_client.post(f"/api/v1/jobs/{job.id}/save", headers=hdr_a)
    assert s2.status_code == 200
    assert s2.json()["is_saved"] is True
    assert s2.json()["application_status"] == "Applied"

    # Dismiss & undismiss (isolated per user)
    d1 = web_client.post(f"/api/v1/jobs/{job.id}/dismiss", headers=hdr_a)
    assert d1.status_code == 200 and d1.json()["is_dismissed"] is True
    assert web_client.get("/api/v1/jobs", headers=hdr_a).json()["total"] == 0
    assert web_client.get("/api/v1/jobs?include_dismissed=true", headers=hdr_a).json()["total"] == 1
    assert web_client.get("/api/v1/jobs", headers=hdr_b).json()["total"] == 1

    undis = web_client.delete(f"/api/v1/jobs/{job.id}/dismiss", headers=hdr_a)
    assert undis.status_code == 200 and undis.json()["is_dismissed"] is False
    assert web_client.get("/api/v1/jobs", headers=hdr_a).json()["total"] == 1


def test_applications_all_8_statuses_tailored_resume_gate_and_idor(web_client: TestClient):
    tok_a, user_a = _register_and_onboard(web_client, "appa@example.com")
    tok_b, user_b = _register_and_onboard(web_client, "appb@example.com")
    hdr_a = {"Authorization": f"Bearer {tok_a}"}
    hdr_b = {"Authorization": f"Bearer {tok_b}"}

    with SessionLocal() as db:
        job = _seed_job(db, external_id="JOB-APP-1", title="Full Stack Intern", required_skills=["Python"])
        up_a = UploadedResume(
            user_id=user_a["id"],
            original_filename="resume_a.pdf",
            file_type="pdf",
            file_size_bytes=1024,
            storage_path="data/uploads/a.pdf",
            sha256_hash="a" * 64,
            consent_accepted=True,
        )
        up_b = UploadedResume(
            user_id=user_b["id"],
            original_filename="resume_b.pdf",
            file_type="pdf",
            file_size_bytes=1024,
            storage_path="data/uploads/b.pdf",
            sha256_hash="b" * 64,
            consent_accepted=True,
        )
        db.add_all([up_a, up_b])
        db.flush()

        tr_pending = TailoredResume(
            user_id=user_a["id"],
            uploaded_resume_id=up_a.id,
            job_id=job.id,
            generation_mode="local_tfidf_rag",
            review_status="pending_review",
        )
        tr_approved_a = TailoredResume(
            user_id=user_a["id"],
            uploaded_resume_id=up_a.id,
            job_id=job.id,
            generation_mode="local_tfidf_rag",
            review_status="approved",
            approved_at=datetime.now(timezone.utc),
        )
        tr_approved_b = TailoredResume(
            user_id=user_b["id"],
            uploaded_resume_id=up_b.id,
            job_id=job.id,
            generation_mode="local_tfidf_rag",
            review_status="approved",
            approved_at=datetime.now(timezone.utc),
        )
        db.add_all([tr_pending, tr_approved_a, tr_approved_b])
        db.commit()
        tr_pending_id = tr_pending.id
        tr_approved_a_id = tr_approved_a.id
        tr_approved_b_id = tr_approved_b.id

    # Attaching unapproved (pending_review) tailored resume MUST fail with 403
    bad_create = web_client.post(
        "/api/v1/applications",
        headers=hdr_a,
        json={
            "job_id": job.id,
            "status": "Interested",
            "tailored_resume_id": tr_pending_id,
        },
    )
    assert bad_create.status_code == 403
    assert bad_create.json()["detail"]["code"] == "TAILORED_RESUME_NOT_APPROVED"

    # Cross-user tailored resume attachment MUST fail with 403
    idor_attach = web_client.post(
        "/api/v1/applications",
        headers=hdr_a,
        json={
            "job_id": job.id,
            "status": "Interested",
            "tailored_resume_id": tr_approved_b_id,
        },
    )
    assert idor_attach.status_code == 403

    # Create valid application
    created = web_client.post(
        "/api/v1/applications",
        headers=hdr_a,
        json={"job_id": job.id, "status": "Interested", "notes": "Preparing application"},
    )
    assert created.status_code == 201, created.text
    app_id = created.json()["id"]

    # Invalid status rejected
    bad_status = web_client.patch(
        f"/api/v1/applications/{app_id}",
        headers=hdr_a,
        json={"status": "AutoSubmitted"},
    )
    assert bad_status.status_code == 422

    # Transition across all 8 canonical statuses
    for st in APPLICATION_STATUSES:
        upd = web_client.patch(
            f"/api/v1/applications/{app_id}",
            headers=hdr_a,
            json={"status": st, "notes": f"Status={st}"},
        )
        assert upd.status_code == 200, upd.text
        assert upd.json()["status"] == st

    # Filter by status
    filtered = web_client.get("/api/v1/applications?status=Withdrawn", headers=hdr_a)
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1
    assert web_client.get("/api/v1/applications?status=Offer", headers=hdr_a).json()["total"] == 0

    # Attach approved owned tailored resume -> succeeds; then detach with null
    att_ok = web_client.patch(
        f"/api/v1/applications/{app_id}",
        headers=hdr_a,
        json={"tailored_resume_id": tr_approved_a_id},
    )
    assert att_ok.status_code == 200
    assert att_ok.json()["tailored_resume_id"] == tr_approved_a_id

    det_ok = web_client.patch(
        f"/api/v1/applications/{app_id}",
        headers=hdr_a,
        json={"tailored_resume_id": None},
    )
    assert det_ok.status_code == 200
    assert det_ok.json()["tailored_resume_id"] is None

    # Cross-user IDOR on PATCH and DELETE blocked with 403
    assert (
        web_client.patch(
            f"/api/v1/applications/{app_id}",
            headers=hdr_b,
            json={"status": "Rejected"},
        ).status_code
        == 403
    )
    assert web_client.delete(f"/api/v1/applications/{app_id}", headers=hdr_b).status_code == 403

    # Owner delete succeeds
    del_ok = web_client.delete(f"/api/v1/applications/{app_id}", headers=hdr_a)
    assert del_ok.status_code == 200
    assert del_ok.json()["deleted"] is True
    assert web_client.get("/api/v1/applications", headers=hdr_a).json()["total"] == 0
