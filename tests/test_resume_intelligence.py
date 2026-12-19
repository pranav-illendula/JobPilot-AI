"""Tests for Phase 5 Resume Intelligence: upload, validation, extraction, RAG tailoring, anti-fabrication, approval/export, API keys, and isolation."""

from __future__ import annotations

import io
import json
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import docx
import httpx
import pymupdf
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from reportlab.lib.pagesizes import LETTER
from reportlab.pdfgen import canvas
from sqlalchemy import select

from app.ai.embeddings import clear_embedding_provider_cache
from app.api.v1 import auth as auth_router
from app.api.v1 import onboarding as onboarding_router
from app.api.v1 import profile as profile_router
from app.api.v1 import resumes as resumes_router
from app.api.v1 import settings as settings_router
from app.core.config import clear_settings_cache
from app.core.rate_limit import reset_rate_limiter
from app.db.models import Company, JobListing, JobSkill, JobSource, Skill, TailoredResume, UploadedResume, UserApiKey
from app.db.session import SessionLocal, configure_database, init_db
from app.services.onboarding_service import get_or_create_skill


def _make_sample_pdf_bytes(lines: list[str]) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=LETTER)
    y = 750
    for line in lines:
        c.drawString(50, y, line)
        y -= 16
        if y < 50:
            c.showPage()
            y = 750
    c.save()
    return buf.getvalue()


def _make_encrypted_pdf_bytes() -> bytes:
    raw = _make_sample_pdf_bytes(["Secret Resume", "Python Developer"])
    with pymupdf.open(stream=raw, filetype="pdf") as doc:
        return doc.tobytes(
            encryption=pymupdf.PDF_ENCRYPT_AES_256,
            owner_pw="owner123",
            user_pw="user123",
        )


def _make_sample_docx_bytes(paragraphs: list[str], table_rows: list[list[str]] | None = None) -> bytes:
    document = docx.Document()
    for p in paragraphs:
        document.add_paragraph(p)
    if table_rows:
        tbl = document.add_table(rows=len(table_rows), cols=len(table_rows[0]))
        for r_idx, row in enumerate(table_rows):
            for c_idx, val in enumerate(row):
                tbl.cell(r_idx, c_idx).text = val
    buf = io.BytesIO()
    document.save(buf)
    return buf.getvalue()


def _make_zip_bomb_docx_bytes(uncompressed_size: int = 30 * 1024 * 1024) -> bytes:
    """Create a valid-header DOCX zip whose uncompressed member exceeds safety limits."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types></Types>')
        zf.writestr("word/document.xml", b"A" * uncompressed_size)
    return buf.getvalue()


@pytest.fixture()
def resume_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "test_m5_resumes.db"
    upload_dir = tmp_path / "uploads"
    tailored_dir = tmp_path / "tailored"

    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file.as_posix()}")
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "false")
    monkeypatch.setenv("EMBEDDING_BACKEND", "tfidf")
    monkeypatch.setenv("UPLOAD_DIR", upload_dir.as_posix())
    monkeypatch.setenv("TAILORED_DIR", tailored_dir.as_posix())
    clear_settings_cache()
    clear_embedding_provider_cache()
    reset_rate_limiter()

    eng = configure_database(f"sqlite:///{db_file.as_posix()}")
    init_db(eng)

    app = FastAPI()
    app.include_router(auth_router.router, prefix="/api/v1")
    app.include_router(onboarding_router.router, prefix="/api/v1")
    app.include_router(profile_router.router, prefix="/api/v1")
    app.include_router(resumes_router.router, prefix="/api/v1")
    app.include_router(settings_router.router, prefix="/api/v1")

    with TestClient(app) as client:
        yield client, app, upload_dir, tailored_dir

    app.dependency_overrides.clear()
    eng.dispose()
    reset_rate_limiter()
    clear_embedding_provider_cache()
    clear_settings_cache()


def _register_user(client: TestClient, email: str, full_name: str = "Alice Candidate") -> tuple[str, dict]:
    res = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": full_name},
    )
    assert res.status_code == 201, res.text
    return res.json()["access_token"], res.json()["user"]


def _complete_onboarding(client: TestClient, token: str) -> None:
    payload = {
        "complete": True,
        "current_step": 15,
        "headline": "Backend & AI Developer",
        "opportunity_types": ["Internship", "Full-time"],
        "current_status": "Student",
        "experience_years": 0,
        "experience_months": 6,
        "employment_preference": "Both",
        "work_modes": ["Remote"],
        "remote_flexibility": "remote_anywhere",
        "preferred_countries": ["India"],
        "preferred_cities": ["Hyderabad"],
        "country": "India",
        "city": "Hyderabad",
        "work_authorizations": ["India"],
        "github_url": "https://github.com/alice-secret",
        "linkedin_url": "https://linkedin.com/in/alice-secret",
        "primary_domains": ["AI/ML", "Backend"],
        "secondary_domains": ["GenAI/LLM/AI Agents"],
        "skills": [
            {"name": "Python", "proficiency": "Expert", "category": "language"},
            {"name": "FastAPI", "proficiency": "Advanced", "category": "framework"},
            {"name": "PostgreSQL", "proficiency": "Intermediate", "category": "database"},
            {"name": "Docker", "proficiency": "Intermediate", "category": "tool"},
        ],
        "education": [
            {
                "highest_qualification": "Bachelor's",
                "degree": "B.Tech",
                "specialization": "Computer Science",
                "institution": "Hyderabad Institute of Technology",
                "graduation_year": 2026,
                "gpa_or_percentage": 8.7,
                "gpa_scale": 10.0,
                "is_primary": True,
            }
        ],
        "practical_experience": [
            {
                "entry_type": "internship",
                "title": "Backend Intern",
                "organization": "CloudNova Labs",
                "start_date": "May 2025",
                "end_date": "Jul 2025",
                "description": "Built FastAPI services with PostgreSQL reducing response time by 40%.",
                "tech_stack": ["Python", "FastAPI", "PostgreSQL"],
            }
        ],
        "preferred_opportunity_level": "Fresher",
        "availability": "Immediately",
        "internship_durations": ["2–3 months", "4–6 months"],
    }
    res = client.put(
        "/api/v1/onboarding",
        headers={"Authorization": f"Bearer {token}"},
        json=payload,
    )
    assert res.status_code == 200, res.text


def _seed_job(db, *, title: str = "AI Backend Intern", required_skills: list[str] | None = None) -> JobListing:
    company = Company(
        name="OrbitAI",
        normalized_name="orbitai",
        website="https://orbitai.example.com",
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
        external_job_id="JOB-ORBIT-1",
        company_id=company.id,
        source_id=source.id,
        title=title,
        company_name="OrbitAI",
        company_website="https://orbitai.example.com",
        description=(
            "Build Python, FastAPI, RAG, and PostgreSQL backend services. "
            "Nice to have: Kubernetes and Rust."
        ),
        description_hash="hash-orbit-1",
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
        compensation_text="$2000/month",
        compensation_min_normalized=2000.0,
        compensation_max_normalized=2000.0,
        currency="USD",
        application_deadline=datetime.now(timezone.utc) + timedelta(days=10),
        deadline_text="In 10 days",
        posting_date=datetime.now(timezone.utc),
        posting_date_text="Today",
        source_platform="greenhouse",
        original_application_url="https://boards.greenhouse.io/orbitai/jobs/1",
        canonical_url="https://boards.greenhouse.io/orbitai/jobs/1",
        is_verified=True,
        listing_status="Active",
    )
    db.add(job)
    db.flush()
    for sk_name in required_skills or ["Python", "FastAPI", "PostgreSQL", "Rust"]:
        sk: Skill = get_or_create_skill(db, sk_name)
        db.add(JobSkill(job_id=job.id, skill_id=sk.id, requirement_type="required"))
    db.commit()
    db.refresh(job)
    return job


def test_upload_consent_and_file_safety_validation(resume_env, monkeypatch: pytest.MonkeyPatch):
    client, _app, upload_dir, _tailored_dir = resume_env
    token, user = _register_user(client, "consent@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    valid_pdf = _make_sample_pdf_bytes(["Alice Candidate", "Skills: Python, FastAPI"])

    # 1. consent_accepted=false MUST reject before storing or parsing
    no_consent = client.post(
        "/api/v1/resumes/upload",
        headers=headers,
        data={"consent_accepted": "false"},
        files={"file": ("resume.pdf", valid_pdf, "application/pdf")},
    )
    assert no_consent.status_code == 400
    assert no_consent.json()["detail"]["code"] == "CONSENT_REQUIRED"
    with SessionLocal() as db:
        assert db.scalars(select(UploadedResume)).all() == []
    assert not (upload_dir / user["id"]).exists()

    # 2. Invalid file extension
    bad_ext = client.post(
        "/api/v1/resumes/upload",
        headers=headers,
        data={"consent_accepted": "true"},
        files={"file": ("resume.txt", b"Python developer", "text/plain")},
    )
    assert bad_ext.status_code == 400
    assert bad_ext.json()["detail"]["code"] == "INVALID_FILE_TYPE"

    # 3. Spoofed PDF magic bytes
    fake_pdf = client.post(
        "/api/v1/resumes/upload",
        headers=headers,
        data={"consent_accepted": "true"},
        files={"file": ("fake.pdf", b"NOT_A_PDF_HEADER", "application/pdf")},
    )
    assert fake_pdf.status_code == 400
    assert fake_pdf.json()["detail"]["code"] == "INVALID_PDF"

    # 4. Encrypted PDF rejected
    enc_pdf = _make_encrypted_pdf_bytes()
    enc_res = client.post(
        "/api/v1/resumes/upload",
        headers=headers,
        data={"consent_accepted": "true"},
        files={"file": ("locked.pdf", enc_pdf, "application/pdf")},
    )
    assert enc_res.status_code == 400
    assert enc_res.json()["detail"]["code"] == "ENCRYPTED_PDF"

    # 5. DOCX zip-bomb rejected
    bomb_docx = _make_zip_bomb_docx_bytes(26 * 1024 * 1024)
    bomb_res = client.post(
        "/api/v1/resumes/upload",
        headers=headers,
        data={"consent_accepted": "true"},
        files={
            "file": (
                "bomb.docx",
                bomb_docx,
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
    )
    assert bomb_res.status_code == 400
    assert bomb_res.json()["detail"]["code"] == "DOCX_ZIP_BOMB"

    # 6. Oversized upload rejected with 413
    monkeypatch.setenv("MAX_UPLOAD_BYTES", "128")
    clear_settings_cache()
    too_big = client.post(
        "/api/v1/resumes/upload",
        headers=headers,
        data={"consent_accepted": "true"},
        files={"file": ("big.pdf", valid_pdf, "application/pdf")},
    )
    assert too_big.status_code == 413
    assert too_big.json()["detail"]["code"] == "FILE_TOO_LARGE"


def test_pdf_docx_extraction_profile_compare_and_local_rag_tailoring(resume_env):
    client, _app, upload_dir, _tailored_dir = resume_env
    token, user = _register_user(client, "alice@example.com", full_name="Alice Candidate")
    headers = {"Authorization": f"Bearer {token}"}

    pdf_bytes = _make_sample_pdf_bytes(
        [
            "Alice Candidate",
            "Email: alice.private@example.com | Phone: +91 98765 43210",
            "GitHub: https://github.com/alice-secret | LinkedIn: https://linkedin.com/in/alice-secret",
            "Skills",
            "Python, FastAPI, postgres, sklearn, RAG, js",
            "Experience",
            "Backend Intern | CloudNova Labs | May 2025 - Jul 2025",
            "- Built FastAPI APIs with postgres reducing latency by 40%",
            "Projects",
            "Career RAG Engine | Python, FastAPI, RAG",
            "- Ranked job postings with 92% retrieval precision",
            "Education",
            "B.Tech in Computer Science - Hyderabad Institute of Technology (2026)",
            "Certifications",
            "AWS Certified Cloud Practitioner",
            "Achievements",
            "Winner of University AI Hackathon 2025",
        ]
    )

    up_pdf = client.post(
        "/api/v1/resumes/upload",
        headers=headers,
        data={"consent_accepted": "true"},
        files={"file": ("../../evil/Alice_Resume.pdf", pdf_bytes, "application/pdf")},
    )
    assert up_pdf.status_code == 201, up_pdf.text
    pdf_data = up_pdf.json()
    assert pdf_data["file_type"] == "pdf"
    assert pdf_data["original_filename"] == "Alice_Resume.pdf"
    assert "Python" in pdf_data["extracted_data"]["skills"]
    assert "PostgreSQL" in pdf_data["extracted_data"]["skills"]
    assert "Scikit-learn" in pdf_data["extracted_data"]["skills"]
    assert "JavaScript" in pdf_data["extracted_data"]["skills"]
    assert "40%" in pdf_data["extracted_data"]["metrics"]
    assert len(pdf_data["extracted_data"]["certifications"]) >= 1
    assert len(pdf_data["extracted_data"]["achievements"]) >= 1
    assert (upload_dir / user["id"] / f"{pdf_data['id']}.pdf").exists()

    # Also test DOCX upload & extraction
    docx_bytes = _make_sample_docx_bytes(
        [
            "Alice Candidate",
            "Skills",
            "Python, FastAPI, PyTorch, PostgreSQL",
            "Projects",
            "Neural Job Matcher - Built with PyTorch and FastAPI",
        ],
        table_rows=[["Education", "B.Tech Computer Science, Hyderabad Institute of Technology 2026"]],
    )
    up_docx = client.post(
        "/api/v1/resumes/upload",
        headers=headers,
        data={"consent_accepted": "true"},
        files={
            "file": (
                "Alice_Resume.docx",
                docx_bytes,
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
    )
    assert up_docx.status_code == 201, up_docx.text
    assert up_docx.json()["file_type"] == "docx"
    assert "PyTorch" in up_docx.json()["extracted_data"]["skills"]

    # Complete onboarding so profile has skills (Python, FastAPI, PostgreSQL, Docker)
    _complete_onboarding(client, token)

    # Profile comparison diff on PDF resume
    cmp_res = client.get(f"/api/v1/resumes/{pdf_data['id']}/compare", headers=headers)
    assert cmp_res.status_code == 200, cmp_res.text
    cmp_data = cmp_res.json()
    assert set(["Python", "FastAPI", "PostgreSQL"]).issubset(set(cmp_data["matched_skills"]))
    assert "Scikit-learn" in cmp_data["resume_only_skills"]
    assert "Docker" in cmp_data["profile_only_skills"]

    with SessionLocal() as db:
        job = _seed_job(db, title="AI Backend Intern", required_skills=["Python", "FastAPI", "PostgreSQL", "Rust"])

    # Local RAG tailoring (zero external API keys)
    tailor_res = client.post(
        f"/api/v1/resumes/{pdf_data['id']}/tailor",
        headers=headers,
        json={"job_id": job.id, "mode": "local"},
    )
    assert tailor_res.status_code == 201, tailor_res.text
    t_data = tailor_res.json()
    assert t_data["generation_mode"] in {"local_tfidf_rag", "local_hf_rag"}
    assert t_data["review_status"] == "pending_review"
    assert t_data["approved_at"] is None
    assert t_data["truthfulness_verified"] is True
    assert "Rust" not in t_data["tailored_content"]["prioritized_skills"]
    assert "Python" in t_data["tailored_content"]["prioritized_skills"]


def test_external_llm_pii_stripping_anti_fabrication_approval_export_and_isolation(resume_env):
    client, app, _upload_dir, tailored_dir = resume_env
    token_a, user_a = _register_user(client, "usera@example.com", full_name="Alice Secret")
    token_b, _user_b = _register_user(client, "userb@example.com", full_name="Bob User")
    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    _complete_onboarding(client, token_a)

    pdf_bytes = _make_sample_pdf_bytes(
        [
            "Alice Secret",
            "Email: alice.secret.pii@example.com | Phone: +91 98765 43210",
            "GitHub: https://github.com/alice-secret",
            "Skills",
            "Python, FastAPI, PostgreSQL",
            "Experience",
            "Backend Intern | CloudNova Labs | May 2025 - Jul 2025",
            "- Built FastAPI APIs reducing latency by 40%",
            "Education",
            "B.Tech Computer Science - Hyderabad Institute of Technology (2026)",
        ]
    )
    up = client.post(
        "/api/v1/resumes/upload",
        headers=headers_a,
        data={"consent_accepted": "true"},
        files={"file": ("alice.pdf", pdf_bytes, "application/pdf")},
    )
    assert up.status_code == 201
    resume_id = up.json()["id"]

    with SessionLocal() as db:
        job = _seed_job(db, title="Systems & AI Engineer", required_skills=["Python", "FastAPI", "Rust"])

    # External LLM without configured key MUST return 400 EXTERNAL_LLM_NOT_CONFIGURED
    no_key_res = client.post(
        f"/api/v1/resumes/{resume_id}/tailor",
        headers=headers_a,
        json={"job_id": job.id, "mode": "external_llm", "provider": "openai"},
    )
    assert no_key_res.status_code == 400
    assert no_key_res.json()["detail"]["code"] == "EXTERNAL_LLM_NOT_CONFIGURED"

    # Save User A API key -> stored Fernet-encrypted, only hint returned
    secret_key = "sk-super-secret-openai-key-9876"
    put_key = client.put(
        "/api/v1/settings/api-keys",
        headers=headers_a,
        json={"provider": "openai", "api_key": secret_key, "use_for_tailoring": True},
    )
    assert put_key.status_code == 200, put_key.text
    key_out = put_key.json()
    assert key_out["key_hint"] == "...9876"
    assert secret_key not in json.dumps(key_out)

    with SessionLocal() as db:
        key_row = db.scalar(select(UserApiKey).where(UserApiKey.user_id == user_a["id"]))
        assert key_row is not None
        assert key_row.encrypted_key != secret_key

    # User B cannot see User A's API key
    keys_b = client.get("/api/v1/settings/api-keys", headers=headers_b)
    assert keys_b.status_code == 200
    assert keys_b.json()["keys"] == []

    # Mock external LLM that tries to hallucinate Rust, FakeMegaCorp, 99% metric, and 6+ years!
    captured_prompts: list[str] = []

    def mock_llm_handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == f"Bearer {secret_key}"
        body = json.loads(request.content.decode("utf-8"))
        prompt_text = json.dumps(body)
        captured_prompts.append(prompt_text)
        # Verify PII was stripped before external call
        assert "alice.secret.pii@example.com" not in prompt_text
        assert "98765" not in prompt_text
        assert "github.com/alice-secret" not in prompt_text
        assert "Alice Secret" not in prompt_text

        hallucinated_payload = {
            "summary": "Engineer with 6+ years experience in Python, Rust, and FastAPI at FakeMegaCorp.",
            "prioritized_skills": ["Python", "FastAPI", "Rust", "Solidity"],
            "prioritized_experience": [
                "Backend Intern | CloudNova Labs | May 2025 - Jul 2025 | Built FastAPI APIs reducing latency by 40%",
                "Principal Architect | FakeMegaCorp | 2020 - 2024 | Improved throughput by 99%",
            ],
            "prioritized_projects": [],
            "education": ["B.Tech Computer Science - Hyderabad Institute of Technology (2026)"],
            "certifications": ["Fake PhD Certificate"],
            "achievements": [],
            "recommendations": ["Highlight FastAPI work at CloudNova Labs."],
        }
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": json.dumps(hallucinated_payload)}}]},
        )

    app.dependency_overrides[resumes_router.get_llm_transport] = lambda: httpx.MockTransport(
        mock_llm_handler
    )

    ext_res = client.post(
        f"/api/v1/resumes/{resume_id}/tailor",
        headers=headers_a,
        json={"job_id": job.id, "mode": "external_llm", "provider": "openai"},
    )
    assert ext_res.status_code == 201, ext_res.text
    assert len(captured_prompts) == 1
    ext_data = ext_res.json()
    tailored_id = ext_data["id"]

    # Anti-fabrication assertions
    assert ext_data["generation_mode"] == "external_llm"
    assert ext_data["review_status"] == "pending_review"
    assert ext_data["truthfulness_verified"] is False
    assert "Rust" not in ext_data["tailored_content"]["prioritized_skills"]
    assert "Solidity" not in ext_data["tailored_content"]["prioritized_skills"]
    assert "Python" in ext_data["tailored_content"]["prioritized_skills"]
    exp_blob = " ".join(str(x) for x in ext_data["tailored_content"]["prioritized_experience"])
    assert "FakeMegaCorp" not in exp_blob
    assert "99%" not in exp_blob
    assert "CloudNova Labs" in exp_blob
    assert ext_data["tailored_content"]["certifications"] == []
    assert "FakeMegaCorp" not in ext_data["tailored_content"]["summary"]
    assert len(ext_data["diff_summary"]) >= 4

    # Download BEFORE approval MUST return 403
    dl_before = client.get(
        f"/api/v1/resumes/tailored/{tailored_id}/download?format=pdf",
        headers=headers_a,
    )
    assert dl_before.status_code == 403

    # Cross-user isolation: User B cannot read, compare, tailor, review, or download User A's assets
    assert client.get(f"/api/v1/resumes/{resume_id}", headers=headers_b).status_code == 404
    assert client.get(f"/api/v1/resumes/{resume_id}/compare", headers=headers_b).status_code == 404
    assert (
        client.post(
            f"/api/v1/resumes/tailored/{tailored_id}/review",
            headers=headers_b,
            json={"action": "approve"},
        ).status_code
        == 404
    )
    assert (
        client.get(
            f"/api/v1/resumes/tailored/{tailored_id}/download?format=pdf",
            headers=headers_b,
        ).status_code
        == 404
    )

    # Approve and download PDF + DOCX
    approve = client.post(
        f"/api/v1/resumes/tailored/{tailored_id}/review",
        headers=headers_a,
        json={"action": "approve"},
    )
    assert approve.status_code == 200
    assert approve.json()["review_status"] == "approved"
    assert approve.json()["approved_at"] is not None

    dl_pdf = client.get(
        f"/api/v1/resumes/tailored/{tailored_id}/download?format=pdf",
        headers=headers_a,
    )
    assert dl_pdf.status_code == 200
    assert dl_pdf.headers["content-type"].startswith("application/pdf")
    assert dl_pdf.content.startswith(b"%PDF-")
    with pymupdf.open(stream=dl_pdf.content, filetype="pdf") as pdf_doc:
        extracted_pdf = "\n".join(p.get_text("text") for p in pdf_doc)
        assert "CloudNova Labs" in extracted_pdf
        assert "FakeMegaCorp" not in extracted_pdf

    dl_docx = client.get(
        f"/api/v1/resumes/tailored/{tailored_id}/download?format=docx",
        headers=headers_a,
    )
    assert dl_docx.status_code == 200
    assert "wordprocessingml" in dl_docx.headers["content-type"]
    assert dl_docx.content.startswith(b"PK\x03\x04")
    doc_check = docx.Document(io.BytesIO(dl_docx.content))
    doc_text = "\n".join(p.text for p in doc_check.paragraphs)
    assert "Python" in doc_text
    assert (tailored_dir / user_a["id"] / f"{tailored_id}.pdf").exists()
    assert (tailored_dir / user_a["id"] / f"{tailored_id}.docx").exists()

    # Delete uploaded resume removes DB rows + disk artifacts
    del_res = client.delete(f"/api/v1/resumes/{resume_id}", headers=headers_a)
    assert del_res.status_code == 200
    assert del_res.json()["deleted"] is True
    assert not (tailored_dir / user_a["id"] / f"{tailored_id}.pdf").exists()
    with SessionLocal() as db:
        assert db.scalars(select(TailoredResume).where(TailoredResume.user_id == user_a["id"])).all() == []

    # Delete API key
    del_key = client.delete("/api/v1/settings/api-keys/openai", headers=headers_a)
    assert del_key.status_code == 200
    assert del_key.json() == {"deleted": True, "provider": "openai"}
    assert client.delete("/api/v1/settings/api-keys/openai", headers=headers_a).status_code == 404
