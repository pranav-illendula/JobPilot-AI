"""Tests for Phase 3 Hybrid AI Matching Engine, Eligibility Gate, Embeddings, and Gateway."""

from __future__ import annotations

import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.ai.embeddings import (
    EmbeddingProvider,
    clear_embedding_provider_cache,
    cosine_similarity,
    rank_chunks,
)
from app.ai.llm_gateway import (
    call_external_llm,
    generate_local_rag_tailoring,
    strip_pii,
)
from app.api.v1 import auth as auth_router
from app.api.v1 import matching as matching_router
from app.api.v1 import onboarding as onboarding_router
from app.core.config import clear_settings_cache
from app.core.constants import MATCH_WEIGHTS
from app.core.rate_limit import reset_rate_limiter
from app.db.models import Company, JobListing, JobSkill, JobSource, MatchResult, Skill
from app.db.session import SessionLocal, configure_database, init_db
from app.services.matching_service import (
    classify_match_band,
    ensure_matches_for_user,
    recompute_matches_for_user,
)
from app.services.onboarding_service import get_or_create_skill


@pytest.fixture()
def matching_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "test_m3_matching.db"
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file.as_posix()}")
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "false")
    monkeypatch.setenv("EMBEDDING_BACKEND", "tfidf")
    clear_settings_cache()
    clear_embedding_provider_cache()
    reset_rate_limiter()

    eng = configure_database(f"sqlite:///{db_file.as_posix()}")
    init_db(eng)

    app = FastAPI()
    app.include_router(auth_router.router, prefix="/api/v1")
    app.include_router(onboarding_router.router, prefix="/api/v1")
    app.include_router(matching_router.router, prefix="/api/v1")

    with TestClient(app) as client:
        yield client

    eng.dispose()
    reset_rate_limiter()
    clear_embedding_provider_cache()
    clear_settings_cache()


def _register_and_onboard(
    client: TestClient,
    email: str,
    overrides: dict | None = None,
) -> tuple[str, dict]:
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Candidate Test"},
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
        "preferred_countries": ["India", "Remote Global"],
        "preferred_cities": ["Bengaluru", "Hyderabad"],
        "country": "India",
        "city": "Hyderabad",
        "work_authorizations": ["India"],
        "compensation": {
            "currency": "INR",
            "min_amount": 1000000,
            "preferred_amount": 1500000,
            "unit": "annual",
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
        "primary_domains": ["AI/ML", "GenAI/LLM/AI Agents"],
        "secondary_domains": ["Backend"],
        "custom_domains": ["RAG Systems"],
        "skills": [
            {"name": "Python", "proficiency": "Expert", "category": "language"},
            {"name": "FastAPI", "proficiency": "Advanced", "category": "framework"},
            {"name": "PyTorch", "proficiency": "Advanced", "category": "library"},
            {"name": "RAG", "proficiency": "Advanced", "category": "other"},
            {"name": "PostgreSQL", "proficiency": "Intermediate", "category": "database"},
        ],
        "education": [
            {
                "highest_qualification": "Bachelor's",
                "degree": "B.Tech",
                "specialization": "Computer Science",
                "institution": "Tech University",
                "graduation_year": 2027,
                "current_academic_year": "3rd Year",
                "gpa_or_percentage": 7.6,
                "gpa_scale": 10.0,
                "is_primary": True,
            }
        ],
        "practical_experience": [
            {
                "entry_type": "academic_project",
                "title": "Hybrid RAG Career Matcher",
                "organization": "University AI Lab",
                "description": "Built a Python FastAPI RAG pipeline with PyTorch and PostgreSQL.",
                "tech_stack": ["Python", "FastAPI", "PyTorch", "RAG"],
            }
        ],
        "preferred_opportunity_level": "Fresher",
        "availability": "Immediately",
        "internship_durations": ["2–3 months", "4–6 months"],
        "organization_preferences": ["Startups", "Product-based"],
        "preferred_sources": ["Official company career pages"],
        "additional_flags": ["Fresher-friendly", "Paid only"],
    }
    if overrides:
        payload.update(overrides)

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
    org_type: str = "Startups",
    technical_domain: str = "AI/ML",
    opportunity_type: str = "Internship",
    experience_level: str = "Entry-level/Fresher",
    experience_requirement: str = "0-1 years",
    min_experience_years: float | None = 0.0,
    education_requirement: str = "Bachelor's in Computer Science",
    location: str = "Remote Worldwide",
    country: str = "Global",
    work_mode: str = "Remote",
    remote_scope: str = "anywhere",
    work_authorization_required: str = "Unavailable",
    cgpa_cutoff: float | None = None,
    compensation_text: str = "₹35,000 / month",
    compensation_min: float | None = 35000.0,
    compensation_max: float | None = 35000.0,
    currency: str = "INR",
    internship_duration: str = "3 months",
    duration_months: float | None = 3.0,
    description: str = "Build Python, FastAPI, PyTorch, and RAG pipelines for AI agents.",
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
        experience_requirement=experience_requirement,
        min_experience_years=min_experience_years,
        education_requirement=education_requirement,
        location=location,
        country=country,
        work_mode=work_mode,
        remote_scope=remote_scope,
        work_authorization_required=work_authorization_required,
        cgpa_cutoff=cgpa_cutoff,
        compensation_text=compensation_text,
        compensation_min_normalized=compensation_min,
        compensation_max_normalized=compensation_max,
        currency=currency,
        internship_duration=internship_duration,
        duration_months=duration_months,
        application_deadline=datetime.now(timezone.utc) + timedelta(days=10),
        deadline_text="In 10 days",
        posting_date=datetime.now(timezone.utc) - timedelta(days=1),
        posting_date_text="Yesterday",
        source_platform="greenhouse",
        original_application_url=f"https://boards.greenhouse.io/acme/jobs/{external_id}",
        canonical_url=f"https://boards.greenhouse.io/acme/jobs/{external_id}",
        is_verified=is_verified,
        listing_status=listing_status,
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


def test_weights_sum_and_exact_classification_bands():
    assert MATCH_WEIGHTS == {
        "technical_skills": 0.25,
        "domain_relevance": 0.20,
        "experience_eligibility": 0.15,
        "location_work_mode": 0.15,
        "compensation": 0.10,
        "education": 0.05,
        "availability_duration": 0.05,
        "organization_preferences": 0.05,
    }
    assert math.isclose(sum(MATCH_WEIGHTS.values()), 1.0, rel_tol=1e-9)

    assert classify_match_band(100.0) == "Excellent"
    assert classify_match_band(85.0) == "Excellent"
    assert classify_match_band(84.99) == "Strong"
    assert classify_match_band(75.0) == "Strong"
    assert classify_match_band(74.99) == "Stretch"
    assert classify_match_band(55.0) == "Stretch"
    assert classify_match_band(54.99) == "Low"
    assert classify_match_band(0.0) == "Low"


def test_embeddings_tfidf_fallback_and_llm_gateway(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("EMBEDDING_BACKEND", "auto")
    clear_settings_cache()
    clear_embedding_provider_cache()

    provider = EmbeddingProvider()
    assert provider.active_backend in {"hf", "tfidf"}

    sim_high = cosine_similarity(
        "Python FastAPI PyTorch RAG Large Language Models",
        "Seeking Python and FastAPI developer with PyTorch RAG LLM skills",
    )
    sim_low = cosine_similarity(
        "Python FastAPI PyTorch RAG",
        "Mainframe COBOL accounting payroll reconciliation",
    )
    assert sim_high > sim_low
    assert sim_high > 0.2

    chunks = [
        "Designed an Android Kotlin UI calculator",
        "Built a FastAPI RAG microservice using Python, PyTorch, and PostgreSQL",
        "Managed Linux Apache firewall configs",
    ]
    ranked = rank_chunks("Python FastAPI PyTorch RAG engineer", chunks, top_k=2)
    assert len(ranked) == 2
    assert ranked[0][0] == 1  # RAG chunk ranked first

    # PII stripping check
    raw_resume = (
        "Pranav Candidate\n"
        "Email: pranav.secret@example.com | Phone: +91 98765 43210\n"
        "GitHub: https://github.com/pranav-secret | LinkedIn: https://linkedin.com/in/pranav\n"
        "\n"
        "EXPERIENCE\n"
        "Built Python FastAPI RAG systems reducing latency by 40%.\n"
    )
    stripped = strip_pii(
        raw_resume,
        user_pii={
            "full_name": "Pranav Candidate",
            "email": "pranav.secret@example.com",
            "city": "Hyderabad",
        },
    )
    assert "pranav.secret@example.com" not in stripped
    assert "98765" not in stripped
    assert "github.com/pranav-secret" not in stripped
    assert "Pranav" not in stripped
    assert "FastAPI RAG systems" in stripped

    # Local RAG tailoring fallback (zero external keys)
    rag_out = generate_local_rag_tailoring(
        job_title="AI Engineer Intern",
        job_description="Build RAG pipelines using Python, FastAPI, and PyTorch.",
        job_skills=["Python", "FastAPI", "PyTorch", "Docker"],
        resume_sections={
            "skills": ["Python", "FastAPI", "PyTorch", "SQL"],
            "projects": [
                {
                    "title": "RAG Assistant",
                    "tech_stack": ["Python", "FastAPI", "PyTorch"],
                    "description": "Local retrieval augmented generation pipeline.",
                },
                {
                    "title": "Java Desktop App",
                    "tech_stack": ["Java"],
                    "description": "Offline billing GUI.",
                },
            ],
            "experience": [],
        },
        profile_summary={"primary_domains": ["AI/ML"]},
    )
    assert rag_out["generation_mode"] in {"local_tfidf_rag", "local_hf_rag"}
    assert rag_out["prioritized_skills"][:3] == ["Python", "FastAPI", "PyTorch"]
    assert "Docker" not in rag_out["prioritized_skills"]  # anti-fabrication check
    assert "RAG Assistant" in rag_out["prioritized_projects"][0]

    # External LLM call via httpx.MockTransport (verifies no secret leakage & response parsing)
    def mock_handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer sk-test-secret-key-999"
        body = json.loads(request.content.decode("utf-8"))
        assert "pranav.secret@example.com" not in json.dumps(body)
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": '{"summary": "Tailored summary"}'}}]},
        )

    transport = httpx.MockTransport(mock_handler)
    reply = call_external_llm(
        provider="openai",
        api_key="sk-test-secret-key-999",
        prompt=f"Tailor resume:\n{stripped}",
        transport=transport,
    )
    assert "Tailored summary" in reply


def test_hard_eligibility_never_hidden_and_preferred_skills_non_blocking(
    matching_client: TestClient,
):
    token, user = _register_and_onboard(matching_client, "matcher1@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    with SessionLocal() as db:
        # 1. Strong match where candidate misses ONLY preferred skills -> MUST stay Eligible & high score
        eligible_pref_gap = _seed_job(
            db,
            external_id="JOB-ELIG-PREF",
            title="AI/ML Intern",
            technical_domain="AI/ML",
            opportunity_type="Internship",
            required_skills=["Python", "FastAPI", "PyTorch", "RAG"],
            preferred_skills=["Kubernetes", "Rust", "Terraform"],
        )

        # 2. High technical/domain match, BUT mandatory US-only remote restriction -> Ineligible!
        us_only_job = _seed_job(
            db,
            external_id="JOB-US-ONLY",
            title="GenAI LLM Engineer Intern",
            technical_domain="GenAI/LLM/AI Agents",
            opportunity_type="Internship",
            location="Remote (US only)",
            country="United States",
            work_mode="Remote",
            remote_scope="country_restricted",
            work_authorization_required="US work authorization required",
            description="US residents only. Build Python, FastAPI, PyTorch, and LLM RAG systems.",
            required_skills=["Python", "FastAPI", "PyTorch", "RAG"],
        )

        # 3. High technical/domain match, BUT mandatory 5+ years experience for Fresher -> Ineligible!
        senior_exp_job = _seed_job(
            db,
            external_id="JOB-5YOE",
            title="Senior AI Platform Engineer",
            technical_domain="AI/ML",
            opportunity_type="Full-time",
            experience_level="Senior",
            experience_requirement="Minimum 5+ years experience",
            min_experience_years=5.0,
            compensation_text="$150,000 / year",
            compensation_min=150000.0,
            compensation_max=150000.0,
            currency="USD",
            required_skills=["Python", "FastAPI", "PyTorch", "RAG"],
        )

        # 4. CGPA cutoff >= 8.5 vs candidate 7.6 -> Ineligible!
        cgpa_job = _seed_job(
            db,
            external_id="JOB-CGPA",
            title="Research AI Intern",
            technical_domain="AI/ML",
            opportunity_type="Internship",
            cgpa_cutoff=8.5,
            required_skills=["Python", "PyTorch"],
        )

        # 5. On-site job when candidate wants Remote-only -> Ineligible!
        onsite_job = _seed_job(
            db,
            external_id="JOB-ONSITE",
            title="Backend Python Intern",
            technical_domain="Backend",
            opportunity_type="Internship",
            location="Bengaluru, India",
            country="India",
            work_mode="On-site",
            remote_scope="onsite_only",
            required_skills=["Python", "FastAPI", "PostgreSQL"],
        )

        # 6. Unpaid job with candidate "Paid only" flag -> Eligible (soft flag), compensation=0, concern!
        unpaid_job = _seed_job(
            db,
            external_id="JOB-UNPAID",
            title="Unpaid AI Research Volunteer",
            technical_domain="AI/ML",
            opportunity_type="Internship",
            compensation_text="Unpaid",
            compensation_min=None,
            compensation_max=None,
            currency="Unavailable",
            required_skills=["Python", "PyTorch"],
        )

    # Test POST /api/v1/matching/recompute
    recomp = matching_client.post("/api/v1/matching/recompute", headers=headers)
    assert recomp.status_code == 200, recomp.text
    data = recomp.json()
    assert data["recomputed_count"] == 6
    assert data["eligible_count"] == 2
    assert data["ineligible_count"] == 4

    by_job_id = {m["job_id"]: m for m in data["matches"]}

    # Verify missing preferred skills never fail eligibility or reject strong match
    m_pref = by_job_id[eligible_pref_gap.id]
    assert m_pref["hard_eligibility_passed"] is True
    assert m_pref["eligibility_status"] == "Eligible"
    assert m_pref["overall_score"] >= 75.0
    assert m_pref["match_band"] in {"Strong", "Excellent"}
    assert m_pref["missing_required_skills"] == []
    assert set(m_pref["missing_preferred_skills"]) == {"Kubernetes", "Rust", "Terraform"}
    assert set(m_pref["missing_skills"]) == {"Kubernetes", "Rust", "Terraform"}

    # Verify all 8 explanation fields on GET /api/v1/matching/{job_id}
    detail = matching_client.get(f"/api/v1/matching/{us_only_job.id}", headers=headers)
    assert detail.status_code == 200, detail.text
    m_us = detail.json()
    assert m_us["hard_eligibility_passed"] is False
    assert m_us["eligibility_status"] == "Ineligible"
    assert m_us["overall_score"] >= 75.0  # High score NOT suppressed, failure clearly surfaced!
    assert len(m_us["eligibility_assessment"]["failures"]) >= 1
    assert "match_explanation" in m_us and len(m_us["match_explanation"]) > 10
    assert "matching_skills" in m_us and "Python" in m_us["matching_skills"]
    assert "missing_skills" in m_us
    assert "fresher_suitability" in m_us and "Not suitable" in m_us["fresher_suitability"]
    assert "potential_concerns" in m_us and len(m_us["potential_concerns"]) >= 1
    assert "recommended_preparation" in m_us and len(m_us["recommended_preparation"]) >= 1

    # Check other hard failures
    assert by_job_id[senior_exp_job.id]["hard_eligibility_passed"] is False
    assert by_job_id[senior_exp_job.id]["eligibility_status"] == "Ineligible"
    assert by_job_id[cgpa_job.id]["hard_eligibility_passed"] is False
    assert any("CGPA" in f for f in by_job_id[cgpa_job.id]["eligibility_assessment"]["failures"])
    assert by_job_id[onsite_job.id]["hard_eligibility_passed"] is False

    # Check Paid-only vs Unpaid soft concern
    m_unpaid = by_job_id[unpaid_job.id]
    assert m_unpaid["hard_eligibility_passed"] is True
    assert m_unpaid["component_scores"]["compensation"] == 0.0
    assert any("unpaid" in c.lower() for c in m_unpaid["potential_concerns"])

    # 404 on unknown job_id
    not_found = matching_client.get("/api/v1/matching/nonexistent-job-id", headers=headers)
    assert not_found.status_code == 404


def test_compensation_fx_and_multiuser_isolation_and_lazy_ensure(matching_client: TestClient):
    # User A: Indian fresher wanting INR 15L/yr full-time, Remote
    token_a, user_a = _register_and_onboard(matching_client, "usera@example.com")
    # User B: US senior engineer (6 yrs) wanting Remote/US, $180k
    token_b, user_b = _register_and_onboard(
        matching_client,
        "userb@example.com",
        overrides={
            "current_status": "Working professional",
            "experience_years": 6,
            "experience_months": 0,
            "country": "United States",
            "city": "Austin",
            "work_authorizations": ["United States"],
            "preferred_countries": ["United States"],
            "preferred_opportunity_level": "Senior",
            "compensation": {
                "currency": "USD",
                "min_amount": 130000,
                "preferred_amount": 160000,
                "unit": "annual",
                "negotiable": False,
                "by_type": {},
            },
            "additional_flags": [],
        },
    )

    # Un-onboarded User C is blocked with 403
    reg_c = matching_client.post(
        "/api/v1/auth/register",
        json={"email": "userc@example.com", "password": "Password123!", "full_name": "User C"},
    )
    token_c = reg_c.json()["access_token"]
    blocked = matching_client.post(
        "/api/v1/matching/recompute",
        headers={"Authorization": f"Bearer {token_c}"},
    )
    assert blocked.status_code == 403

    with SessionLocal() as db:
        # US-only Senior Full-time job paying $85/hr (~$176,800/yr) -> Eligible for B, Ineligible for A
        job = _seed_job(
            db,
            external_id="JOB-HOURLY-USD",
            title="Senior AI Backend Engineer",
            technical_domain="AI/ML",
            opportunity_type="Full-time",
            experience_level="Senior",
            experience_requirement="5+ years experience",
            min_experience_years=5.0,
            location="Remote - US",
            country="United States",
            work_mode="Remote",
            remote_scope="country_restricted",
            work_authorization_required="Authorized to work in the US",
            compensation_text="$85/hr",
            compensation_min=85.0,
            compensation_max=85.0,
            currency="USD",
            required_skills=["Python", "FastAPI", "PostgreSQL"],
        )

    # Lazy-ensure computes missing match automatically on GET /api/v1/matching/{job_id}
    res_a = matching_client.get(
        f"/api/v1/matching/{job.id}",
        headers={"Authorization": f"Bearer {token_a}"},
    )
    res_b = matching_client.get(
        f"/api/v1/matching/{job.id}",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert res_a.status_code == 200
    assert res_b.status_code == 200

    data_a = res_a.json()
    data_b = res_b.json()
    assert data_a["hard_eligibility_passed"] is False
    assert data_b["hard_eligibility_passed"] is True
    assert data_b["eligibility_status"] == "Eligible"
    assert data_b["component_scores"]["compensation"] == 100.0  # $85/hr * 2080 = $176.8k >= $160k
    assert data_b["overall_score"] >= 85.0
    assert data_b["match_band"] == "Excellent"

    # Verify ensure_matches_for_user + recompute_matches_for_user idempotency (no duplicate rows)
    with SessionLocal() as db:
        ensured = ensure_matches_for_user(db, user_b["id"])
        assert len(ensured) == 1
        recompute_matches_for_user(db, user_b["id"])
        rows_b = db.scalars(select(MatchResult).where(MatchResult.user_id == user_b["id"])).all()
        assert len(rows_b) == 1
