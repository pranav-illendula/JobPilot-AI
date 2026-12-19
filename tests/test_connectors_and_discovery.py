"""Tests for Phase 2 modular job connectors, normalization, SSRF-guarded verification, dedup, stale refresh, and discovery API."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.v1 import auth as auth_router
from app.api.v1 import discovery as discovery_router
from app.api.v1 import onboarding as onboarding_router
from app.connectors.ashby import AshbyConnector
from app.connectors.base import BaseConnector, ConnectorListing, ConnectorSearchContext
from app.connectors.greenhouse import GreenhouseConnector
from app.connectors.himalayas import HimalayasConnector
from app.connectors.key_gated_stubs import (
    AdzunaConnector,
    JSearchConnector,
    USAJobsConnector,
)
from app.connectors.lever import LeverConnector
from app.connectors.remotive import RemotiveConnector
from app.connectors.rss_feeds import RSSFeedConnector
from app.core.config import clear_settings_cache
from app.core.rate_limit import reset_rate_limiter
from app.db.models import Company, JobListing, JobSkill, JobSource
from app.db.session import SessionLocal, configure_database, init_db
from app.schemas.discovery import DiscoveryRunRequest
from app.services.discovery_service import WebSourceVerifier, run_discovery
from app.services.job_normalizer import UNAVAILABLE, normalize_listing


@pytest.fixture()
def m2_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "test_m2_discovery.db"
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file.as_posix()}")
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "false")
    monkeypatch.setenv("CONNECTOR_RATE_LIMIT_SECONDS", "0.0")
    monkeypatch.setenv("CONNECTOR_TIMEOUT_SECONDS", "5.0")
    monkeypatch.setenv("MAX_JOBS_PER_CONNECTOR", "25")
    monkeypatch.setenv("MAX_VERIFY_URLS_PER_RUN", "50")
    monkeypatch.setenv("STALE_LISTING_HOURS", "24")
    monkeypatch.setenv("ADZUNA_APP_ID", "")
    monkeypatch.setenv("ADZUNA_APP_KEY", "")
    monkeypatch.setenv("JSEARCH_API_KEY", "")
    monkeypatch.setenv("USAJOBS_API_KEY", "")
    clear_settings_cache()
    reset_rate_limiter()

    eng = configure_database(f"sqlite:///{db_file.as_posix()}")
    init_db(eng)
    yield eng
    eng.dispose()
    reset_rate_limiter()
    clear_settings_cache()


def _build_mock_transport(
    *,
    fail_remotive_500: bool = False,
    timeout_himalayas: bool = False,
) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        url_str = str(request.url)

        if url_str.endswith("/robots.txt"):
            if "blocked.example.com" in url_str:
                return httpx.Response(200, text="User-agent: *\nDisallow: /private/\n")
            return httpx.Response(404, text="Not found")

        if url_str.startswith("https://remotive.com/api/remote-jobs"):
            if fail_remotive_500:
                return httpx.Response(500, json={"error": "upstream down"})
            return httpx.Response(
                200,
                json={
                    "jobs": [
                        {
                            "id": 101,
                            "url": "https://remotive.com/remote-jobs/software-dev/backend-python-engineer-101?utm_source=remotive",
                            "title": "Backend Python Engineer",
                            "company_name": "Acme Cloud",
                            "category": "Software Development",
                            "tags": ["Python", "FastAPI", "PostgreSQL"],
                            "job_type": "full_time",
                            "publication_date": "2026-12-10T10:00:00Z",
                            "candidate_required_location": "Worldwide",
                            "salary": "$120k - $150k/year",
                            "description": "<p>Build scalable REST APIs with Python, FastAPI, PostgreSQL, and Docker. Nice to have: Kubernetes.</p>",
                        },
                        {
                            "id": 102,
                            "url": "https://bit.ly/scamjob999",
                            "title": "Python Intern",
                            "company_name": "Shady Corp",
                            "description": "Pay registration fee of Rs 500 to apply.",
                        },
                    ]
                },
            )

        if url_str.startswith("https://himalayas.app/jobs/api"):
            if timeout_himalayas:
                raise httpx.ReadTimeout("Simulated Himalayas timeout", request=request)
            return httpx.Response(
                200,
                json={
                    "jobs": [
                        {
                            "title": "AI Research Intern",
                            "companyName": "Nova Labs",
                            "applicationLink": "https://himalayas.app/jobs/nova-labs/ai-research-intern",
                            "guid": "https://himalayas.app/jobs/nova-labs/ai-research-intern",
                            "description": "<p>Work on LLMs, RAG, and PyTorch for 3 months. Paid stipend ₹30,000/month. Remote anywhere.</p>",
                            "locationRestrictions": [],
                            "categories": ["AI/ML", "Python"],
                            "seniority": ["Entry-level"],
                            "pubDate": "2026-12-12",
                        }
                    ]
                },
            )

        if "boards-api.greenhouse.io/v1/boards/acme-cloud/jobs" in url_str:
            return httpx.Response(
                200,
                json={
                    "jobs": [
                        {
                            "id": 5001,
                            "title": "Backend Python Engineer",
                            "absolute_url": "https://boards.greenhouse.io/acme-cloud/jobs/5001",
                            "location": {"name": "Remote - Anywhere"},
                            "updated_at": "2026-12-11T09:00:00Z",
                            "departments": [{"name": "Backend"}],
                            "content": "<p>Official ATS posting: Build scalable APIs with Python, FastAPI, PostgreSQL. 2+ years experience. Preferred: Kubernetes.</p>",
                        }
                    ]
                },
            )

        if "api.lever.co/v0/postings/lever-co" in url_str:
            return httpx.Response(
                200,
                json=[
                    {
                        "id": "lv-1",
                        "text": "Frontend React Developer",
                        "hostedUrl": "https://jobs.lever.co/lever-co/lv-1",
                        "applyUrl": "https://jobs.lever.co/lever-co/lv-1/apply",
                        "categories": {"location": "Remote - US", "commitment": "Full-time"},
                        "workplaceType": "remote",
                        "description": "<p>Build React and TypeScript UIs. US work authorization required.</p>",
                        "createdAt": 1765400000000,
                    }
                ],
            )

        if "api.ashbyhq.com/posting-api/job-board/ashby-co" in url_str:
            return httpx.Response(
                200,
                json={
                    "jobs": [
                        {
                            "id": "ash-1",
                            "title": "GenAI LLM Engineer",
                            "jobUrl": "https://jobs.ashbyhq.com/ashby-co/ash-1",
                            "applyUrl": "https://jobs.ashbyhq.com/ashby-co/ash-1/application",
                            "location": "San Francisco, CA",
                            "isRemote": False,
                            "workplaceType": "Hybrid",
                            "employmentType": "FullTime",
                            "descriptionPlain": "Build AI agents using LangGraph and Python. Bachelor's degree required.",
                            "publishedAt": "2026-12-14T12:00:00Z",
                        }
                    ]
                },
            )

        if "feeds.example.org/jobs.rss" in url_str:
            rss_xml = """<?xml version="1.0" encoding="UTF-8"?>
            <rss version="2.0">
              <channel>
                <title>Example Tech Jobs</title>
                <item>
                  <title>Orbit Systems: Data Engineering Intern</title>
                  <link>https://orbit.example.org/careers/de-intern</link>
                  <description>Build Airflow and dbt pipelines in Python and SQL. 6 months internship.</description>
                  <pubDate>Mon, 15 Dec 2026 08:00:00 GMT</pubDate>
                </item>
              </channel>
            </rss>"""
            return httpx.Response(200, text=rss_xml)

        # Job application URL verification responses
        if "gone.example.org" in url_str:
            return httpx.Response(410, text="Gone")
        if "notfound.example.org" in url_str:
            return httpx.Response(404, text="404 Not Found")
        if "closed.example.org" in url_str:
            return httpx.Response(200, text="<html><body>Sorry, this job has expired and is no longer accepting applications.</body></html>")
        if "blocked.example.com/private/" in url_str:
            return httpx.Response(200, text="Should not be fetched")

        # Default live public job page
        return httpx.Response(200, text="<html><body>Open role - Apply now</body></html>")

    return httpx.MockTransport(handler)


def test_all_free_connectors_and_robots_compliance(m2_env):
    transport = _build_mock_transport()
    ctx = ConnectorSearchContext(
        queries=["Python", "Backend", "AI/ML", "React", "Data Engineering", "GenAI"],
        board_slugs={
            "greenhouse": ["acme-cloud"],
            "lever": ["lever-co"],
            "ashby": ["ashby-co"],
        },
        rss_urls=["https://feeds.example.org/jobs.rss"],
    )

    remotive = RemotiveConnector(transport=transport, rate_limit_seconds=0.0).discover(ctx)
    # 1 valid (the scam bit.ly one is still returned raw by connector before normalizer, so 2 raw or filtered)
    assert any(r.title == "Backend Python Engineer" for r in remotive)

    himalayas = HimalayasConnector(transport=transport, rate_limit_seconds=0.0).discover(ctx)
    assert len(himalayas) == 1
    assert himalayas[0].company_name == "Nova Labs"

    gh = GreenhouseConnector(transport=transport, rate_limit_seconds=0.0).discover(ctx)
    assert len(gh) == 1
    assert gh[0].source_platform == "greenhouse:acme-cloud"

    lever = LeverConnector(transport=transport, rate_limit_seconds=0.0).discover(ctx)
    assert len(lever) == 1
    assert lever[0].source_platform == "lever:lever-co"

    ashby = AshbyConnector(transport=transport, rate_limit_seconds=0.0).discover(ctx)
    assert len(ashby) == 1
    assert ashby[0].source_platform == "ashby:ashby-co"

    rss = RSSFeedConnector(transport=transport, rate_limit_seconds=0.0).discover(ctx)
    assert len(rss) == 1
    assert rss[0].company_name == "Orbit Systems"
    assert rss[0].title == "Data Engineering Intern"

    # Verify robots.txt blocks disallowed path without hitting /private/
    rss_robots = RSSFeedConnector(
        feed_urls=["https://blocked.example.com/private/jobs.rss"],
        transport=transport,
        rate_limit_seconds=0.0,
        respect_robots=True,
    )
    assert rss_robots.discover(ConnectorSearchContext(queries=["Python"])) == []


def test_key_gated_stubs_disabled_by_default_and_never_fabricate(m2_env, monkeypatch: pytest.MonkeyPatch):
    stubs = [
        AdzunaConnector(rate_limit_seconds=0.0),
        JSearchConnector(rate_limit_seconds=0.0),
        USAJobsConnector(rate_limit_seconds=0.0),
    ]
    for stub in stubs:
        assert stub.requires_api_key is True
        assert stub.is_enabled() is False
        assert stub.discover(ConnectorSearchContext(queries=["Python"])) == []

    # When keys are provided, Adzuna uses real API transport (never fabricating)
    monkeypatch.setenv("ADZUNA_APP_ID", "test-id")
    monkeypatch.setenv("ADZUNA_APP_KEY", "test-key")
    clear_settings_cache()

    def adzuna_handler(request: httpx.Request) -> httpx.Response:
        if "api.adzuna.com" in str(request.url):
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "title": "Python Backend Developer",
                            "company": {"display_name": "Adzuna Partner Co"},
                            "location": {"display_name": "Austin, TX"},
                            "redirect_url": "https://adzuna.example.org/job/1",
                            "description": "Python and SQL backend development.",
                            "salary_min": 110000,
                            "salary_max": 130000,
                        }
                    ]
                },
            )
        return httpx.Response(404)

    adzuna = AdzunaConnector(
        transport=httpx.MockTransport(adzuna_handler),
        rate_limit_seconds=0.0,
    )
    assert adzuna.is_enabled() is True
    items = adzuna.discover(ConnectorSearchContext(queries=["Python"]))
    assert len(items) == 1
    assert items[0].company_name == "Adzuna Partner Co"


def test_normalization_unknowns_unavailable_and_fraud_rejection(m2_env):
    # Minimal listing with missing optional fields -> must mark strings "Unavailable" and numerics None
    minimal = ConnectorListing(
        source_key="rss",
        source_platform="rss:minimal.org",
        title="Software Engineer",
        company_name="Minimal Tech",
        original_application_url="https://minimal.org/jobs/1?utm_source=rss",
        description="Build reliable systems.",
    )
    res = normalize_listing(minimal)
    assert res.accepted is True
    assert res.data is not None
    d = res.data
    assert d.technical_domain in {"Software Development/SDE", UNAVAILABLE}
    assert d.opportunity_type == UNAVAILABLE
    assert d.experience_level == UNAVAILABLE
    assert d.min_experience_years is None
    assert d.education_requirement == UNAVAILABLE
    assert d.location == UNAVAILABLE
    assert d.country == UNAVAILABLE
    assert d.work_mode == UNAVAILABLE
    assert d.remote_scope == UNAVAILABLE
    assert d.compensation_text == UNAVAILABLE
    assert d.compensation_min_normalized is None
    assert d.compensation_max_normalized is None
    assert d.currency == UNAVAILABLE
    assert d.application_deadline is None
    assert d.deadline_text == UNAVAILABLE
    assert d.posting_date is None
    assert d.posting_date_text == UNAVAILABLE
    assert d.cgpa_cutoff is None
    assert d.canonical_url == "https://minimal.org/jobs/1"

    # Rich listing verifies domain, skills split, compensation, remote_scope
    rich = ConnectorListing(
        source_key="remotive",
        source_platform="remotive",
        title="Backend Python Engineer",
        company_name="Acme Cloud",
        original_application_url="https://remotive.com/jobs/101",
        location="Worldwide",
        work_mode_hint="Remote",
        compensation_text="$120k - $150k/year",
        opportunity_type_hint="full_time",
        description="Develop APIs with Python, FastAPI, PostgreSQL. 3+ years experience. Minimum CGPA 8.0. Nice to have: Kubernetes, AWS.",
    )
    rich_res = normalize_listing(rich)
    assert rich_res.accepted is True and rich_res.data is not None
    rd = rich_res.data
    assert rd.technical_domain == "Backend"
    assert rd.opportunity_type == "Full-time"
    assert rd.experience_level == "Mid-level"
    assert rd.min_experience_years == 3.0
    assert rd.work_mode == "Remote"
    assert rd.remote_scope == "anywhere"
    assert rd.currency == "USD"
    assert rd.compensation_min_normalized == 120000.0
    assert rd.compensation_max_normalized == 150000.0
    assert rd.cgpa_cutoff == 8.0
    req_names = {s[0] for s in rd.required_skills}
    pref_names = {s[0] for s in rd.preferred_skills}
    assert {"Python", "FastAPI", "PostgreSQL"}.issubset(req_names)
    assert {"Kubernetes", "AWS"}.issubset(pref_names)

    # Fraudulent listing rejected
    scam = ConnectorListing(
        source_key="remotive",
        source_platform="remotive",
        title="ML Intern",
        company_name="Scam Org",
        original_application_url="https://bit.ly/apply-now",
        description="Pay a registration fee of Rs 999 to join.",
    )
    scam_res = normalize_listing(scam)
    assert scam_res.accepted is False


def test_ssrf_guard_blocks_private_urls_without_network_io_and_verifier_statuses(m2_env):
    calls: list[str] = []

    def tracking_handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        url_str = str(request.url)
        if "notfound.example.org" in url_str:
            return httpx.Response(404, text="Not Found")
        if "closed.example.org" in url_str:
            return httpx.Response(200, text="No longer accepting applications")
        return httpx.Response(200, text="Apply now")

    verifier = WebSourceVerifier(transport=httpx.MockTransport(tracking_handler))

    # SSRF targets MUST never touch the transport
    for unsafe_url in (
        "http://127.0.0.1:8000/admin",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.1/secret",
        "http://localhost/health",
        "file:///etc/passwd",
    ):
        res = verifier.verify_url(unsafe_url)
        assert res.is_verified is False
        assert res.listing_status == "Needs Verification"
    assert calls == []

    # Live URL -> Active + verified
    live = verifier.verify_url("https://boards.greenhouse.io/acme/jobs/1")
    assert live.is_verified is True
    assert live.listing_status == "Active"

    # 404 -> Closed
    dead = verifier.verify_url("https://notfound.example.org/job/1")
    assert dead.is_verified is False
    assert dead.listing_status == "Closed"

    # Closed body text -> Closed
    closed = verifier.verify_url("https://closed.example.org/job/2")
    assert closed.is_verified is False
    assert closed.listing_status == "Closed"

    # Past deadline -> Expired (without needing HTTP call)
    past = datetime.now(timezone.utc) - timedelta(days=1)
    expired = verifier.verify_url("https://boards.greenhouse.io/acme/jobs/9", application_deadline=past)
    assert expired.is_verified is False
    assert expired.listing_status == "Expired"


def test_cross_source_dedup_stale_refresh_and_fault_isolation(m2_env):
    transport = _build_mock_transport(timeout_himalayas=True)

    class Failing500Connector(BaseConnector):
        source_key = "broken_feed"
        display_name = "Broken Feed"
        source_type = "public_api"

        def discover(self, context=None):
            raise RuntimeError("Simulated HTTP 500 failure")

    # Run discovery with Remotive + Greenhouse (overlapping Backend Python Engineer) + Himalayas (timeout) + Broken500
    connectors = [
        RemotiveConnector(transport=transport, rate_limit_seconds=0.0),
        GreenhouseConnector(board_slugs=["acme-cloud"], transport=transport, rate_limit_seconds=0.0),
        HimalayasConnector(transport=transport, rate_limit_seconds=0.0, retry_attempts=1),
        Failing500Connector(rate_limit_seconds=0.0),
    ]
    verifier = WebSourceVerifier(transport=transport)
    discovered_ids_hook: list[str] = []

    with SessionLocal() as db:
        summary = run_discovery(
            db,
            request=DiscoveryRunRequest(queries=["Python", "Backend"]),
            connectors=connectors,
            verifier=verifier,
            on_jobs_discovered=lambda _db, ids: discovered_ids_hook.extend(ids),
        )
        assert summary.discovered_count == 1  # Acme Cloud / Backend Python Engineer deduped across remotive + greenhouse
        assert summary.new_count == 1
        assert len(discovered_ids_hook) == 1

        status_by_key = {sr.source_key: sr for sr in summary.source_results}
        assert status_by_key["remotive"].status == "success"
        assert status_by_key["greenhouse"].status == "success"
        assert status_by_key["himalayas"].status == "failed"
        assert status_by_key["broken_feed"].status == "failed"

        # Verify official Greenhouse source won over Remotive and stored Remotive in alternative_urls_json
        jobs = list(db.scalars(select(JobListing)).all())
        assert len(jobs) == 1
        job = jobs[0]
        assert job.source_platform == "greenhouse:acme-cloud"
        assert job.original_application_url == "https://boards.greenhouse.io/acme-cloud/jobs/5001"
        assert any("remotive.com" in u for u in job.alternative_urls_json)
        assert job.is_verified is True
        assert job.listing_status == "Active"

        # Verify DB JobSource failure states persisted
        him_src = db.scalar(select(JobSource).where(JobSource.source_key == "himalayas"))
        assert him_src is not None
        assert him_src.last_status == "failed"
        assert "timed out" in him_src.last_error.lower()

        # Verify skills & company persisted
        comp = db.scalar(select(Company).where(Company.id == job.company_id))
        assert comp is not None and comp.name == "Acme Cloud"
        job_skills = list(db.scalars(select(JobSkill).where(JobSkill.job_id == job.id)).all())
        assert len(job_skills) >= 3

        # Now test STALE_LISTING_HOURS refresh: backdate job's last_verified_at > 24h and point URL to 410 Gone
        job.last_verified_at = datetime.now(timezone.utc) - timedelta(hours=30)
        job.original_application_url = "https://gone.example.org/jobs/5001"
        job.canonical_url = "https://gone.example.org/jobs/5001"
        db.commit()

        summary2 = run_discovery(
            db,
            request=DiscoveryRunRequest(queries=["Python"]),
            connectors=[RemotiveConnector(transport=transport, rate_limit_seconds=0.0)],
            verifier=verifier,
        )
        assert summary2.expired_count >= 1
        db.refresh(job)
        assert job.listing_status == "Closed"
        assert job.is_verified is False


def test_discovery_api_endpoints_and_onboarding_gate(m2_env):
    transport = _build_mock_transport()

    app = FastAPI()
    app.include_router(auth_router.router, prefix="/api/v1")
    app.include_router(onboarding_router.router, prefix="/api/v1")
    app.include_router(discovery_router.router, prefix="/api/v1")
    app.dependency_overrides[discovery_router.get_discovery_transport] = lambda: transport

    with TestClient(app) as client:
        reg = client.post(
            "/api/v1/auth/register",
            json={"email": "seeker@example.com", "password": "Password123!", "full_name": "Seeker"},
        )
        assert reg.status_code == 201
        token = reg.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        # GET /sources allowed for authenticated user before onboarding
        sources_resp = client.get("/api/v1/discovery/sources", headers=headers)
        assert sources_resp.status_code == 200
        source_keys = {s["source_key"] for s in sources_resp.json()}
        assert {"remotive", "himalayas", "greenhouse", "lever", "ashby", "rss", "adzuna", "jsearch", "usajobs"}.issubset(
            source_keys
        )

        # POST /run blocked before onboarding with 403 ONBOARDING_REQUIRED
        blocked_run = client.post("/api/v1/discovery/run", headers=headers, json={})
        assert blocked_run.status_code == 403
        assert blocked_run.json()["detail"]["code"] == "ONBOARDING_REQUIRED"

        # Complete onboarding
        onb = client.put(
            "/api/v1/onboarding",
            headers=headers,
            json={
                "complete": True,
                "current_step": 15,
                "opportunity_types": ["Full-time", "Internship"],
                "current_status": "Fresher",
                "employment_preference": "Full-time",
                "work_modes": ["Remote", "Hybrid"],
                "primary_domains": ["Backend", "AI/ML"],
                "skills": [{"name": "Python", "proficiency": "Advanced", "category": "language"}],
                "preferred_opportunity_level": "Entry-level",
                "availability": "Immediately",
                "internship_durations": ["2–3 months"],
            },
        )
        assert onb.status_code == 200, onb.text

        # Now POST /run succeeds using MockTransport
        run_resp = client.post(
            "/api/v1/discovery/run",
            headers=headers,
            json={
                "board_slugs": {
                    "greenhouse": ["acme-cloud"],
                    "lever": ["lever-co"],
                    "ashby": ["ashby-co"],
                },
                "rss_urls": ["https://feeds.example.org/jobs.rss"],
            },
        )
        assert run_resp.status_code == 200, run_resp.text
        data = run_resp.json()
        assert data["discovered_count"] >= 3
        assert data["new_count"] >= 3
        assert len(data["source_results"]) >= 6

        # Verify key-gated stubs remained disabled
        by_key = {sr["source_key"]: sr for sr in data["source_results"]}
        assert by_key["adzuna"]["status"] == "disabled"
        assert by_key["jsearch"]["status"] == "disabled"
        assert by_key["usajobs"]["status"] == "disabled"


def test_http_500_fault_isolation_and_db_official_source_promotion(m2_env, monkeypatch: pytest.MonkeyPatch):
    # 1. HTTP 500 on RemotiveConnector isolates failure while Himalayas succeeds
    transport_500 = _build_mock_transport(fail_remotive_500=True)
    with SessionLocal() as db:
        res = run_discovery(
            db,
            request=DiscoveryRunRequest(queries=["AI/ML", "Python"]),
            connectors=[
                RemotiveConnector(transport=transport_500, rate_limit_seconds=0.0, retry_attempts=2),
                HimalayasConnector(transport=transport_500, rate_limit_seconds=0.0),
            ],
            verifier=WebSourceVerifier(transport=transport_500),
        )
        by_key = {sr.source_key: sr for sr in res.source_results}
        assert by_key["remotive"].status == "failed"
        assert "500" in by_key["remotive"].error
        assert by_key["himalayas"].status == "success"
        assert res.new_count == 1

    # 2. Existing DB row from aggregator gets promoted when later discovered on official Lever ATS
    def upgrade_handler(request: httpx.Request) -> httpx.Response:
        url_str = str(request.url)
        if url_str.endswith("/robots.txt"):
            return httpx.Response(404)
        if "api.lever.co/v0/postings/nova-labs" in url_str:
            return httpx.Response(
                200,
                json=[
                    {
                        "id": "nv-1",
                        "text": "AI Research Intern",
                        "hostedUrl": "https://jobs.lever.co/nova-labs/nv-1",
                        "applyUrl": "https://jobs.lever.co/nova-labs/nv-1/apply",
                        "categories": {"location": "Remote - Anywhere", "commitment": "Internship"},
                        "workplaceType": "remote",
                        "description": "<p>Official Lever posting for Nova Labs AI Research Intern.</p>",
                    }
                ],
            )
        return httpx.Response(200, text="OK")

    upgrade_transport = httpx.MockTransport(upgrade_handler)
    with SessionLocal() as db:
        res2 = run_discovery(
            db,
            request=DiscoveryRunRequest(queries=["AI/ML"]),
            connectors=[
                LeverConnector(
                    board_slugs=["nova-labs"],
                    transport=upgrade_transport,
                    rate_limit_seconds=0.0,
                )
            ],
            verifier=WebSourceVerifier(transport=upgrade_transport),
        )
        assert res2.updated_count >= 1
        job = db.scalar(select(JobListing).where(JobListing.title == "AI Research Intern"))
        assert job is not None
        assert job.source_platform == "lever:nova-labs"
        assert job.original_application_url == "https://jobs.lever.co/nova-labs/nv-1/apply"
        assert "https://himalayas.app/jobs/nova-labs/ai-research-intern" in job.alternative_urls_json

    # 3. Verify MAX_VERIFY_URLS_PER_RUN caps verification calls
    monkeypatch.setenv("MAX_VERIFY_URLS_PER_RUN", "1")
    clear_settings_cache()
    verify_calls: list[str] = []

    def bounded_handler(request: httpx.Request) -> httpx.Response:
        url_str = str(request.url)
        if url_str.endswith("/robots.txt"):
            return httpx.Response(404)
        if "verify.example.org" in url_str:
            verify_calls.append(url_str)
            return httpx.Response(200, text="Live")
        if "api.lever.co/v0/postings/bounded-co" in url_str:
            return httpx.Response(
                200,
                json=[
                    {
                        "id": f"b-{i}",
                        "text": f"Python Backend Role {i}",
                        "hostedUrl": f"https://verify.example.org/job/{i}",
                        "applyUrl": f"https://verify.example.org/job/{i}",
                        "categories": {"location": "Remote"},
                        "workplaceType": "remote",
                        "description": "Python FastAPI engineer.",
                    }
                    for i in range(3)
                ],
            )
        return httpx.Response(200, text="Live")

    bounded_transport = httpx.MockTransport(bounded_handler)
    with SessionLocal() as db:
        run_discovery(
            db,
            request=DiscoveryRunRequest(queries=["Python"]),
            connectors=[
                LeverConnector(
                    board_slugs=["bounded-co"],
                    transport=bounded_transport,
                    rate_limit_seconds=0.0,
                )
            ],
            verifier=WebSourceVerifier(transport=bounded_transport),
        )
        assert len(verify_calls) == 1
        unverified_roles = list(
            db.scalars(
                select(JobListing).where(
                    JobListing.company_name == "Bounded Co",
                    JobListing.listing_status == "Needs Verification",
                )
            ).all()
        )
        assert len(unverified_roles) == 2
