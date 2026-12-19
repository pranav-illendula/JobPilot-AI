"""Tests for Phase 1 authentication, OAuth, rate limiting, security helpers, deletion, and user isolation."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import docx
import pymupdf
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.v1 import auth as auth_router
from app.api.v1 import onboarding as onboarding_router
from app.api.v1 import profile as profile_router
from app.api.v1.deps import get_oauth_provider_service, require_onboarded
from app.core.config import WebSettings, clear_settings_cache, get_web_settings
from app.core.logging import redact_secrets
from app.core.rate_limit import reset_rate_limiter
from app.core.security import (
    decrypt_secret,
    encrypt_secret,
    is_safe_http_url,
    mask_api_key,
    sanitize_filename,
    validate_upload_bytes,
)
from app.db.models import CandidateProfile, OnboardingResponse, RevokedToken, User
from app.db.session import SessionLocal, configure_database, init_db
from app.services.auth_service import OAuthProviderService, OAuthUserInfo, create_oauth_state


@pytest.fixture()
def m1_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "test_m1_auth.db"
    upload_dir = tmp_path / "uploads"
    tailored_dir = tmp_path / "tailored"
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file.as_posix()}")
    monkeypatch.setenv("UPLOAD_DIR", str(upload_dir))
    monkeypatch.setenv("TAILORED_DIR", str(tailored_dir))
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "true")
    monkeypatch.setenv("RATE_LIMIT_AUTH_PER_MIN", "20")
    monkeypatch.setenv("RATE_LIMIT_API_PER_MIN", "120")
    monkeypatch.setenv("TRUST_PROXY_HEADERS", "false")
    clear_settings_cache()
    reset_rate_limiter()

    eng = configure_database(f"sqlite:///{db_file.as_posix()}")
    init_db(eng)

    app = FastAPI()
    app.include_router(auth_router.router, prefix="/api/v1")
    app.include_router(onboarding_router.router, prefix="/api/v1")
    app.include_router(profile_router.router, prefix="/api/v1")

    @app.get("/api/v1/gated-check")
    def gated_check(user: User = Depends(require_onboarded)):
        return {"ok": True, "user_id": user.id}

    with TestClient(app) as client:
        yield client, app, upload_dir, tailored_dir

    eng.dispose()
    reset_rate_limiter()
    clear_settings_cache()


def _register(client: TestClient, email: str, password: str = "StrongPass123!", full_name: str = "Test User") -> dict:
    resp = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "full_name": full_name},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_register_login_logout_and_token_revocation(m1_client):
    client, _, _, _ = m1_client
    reg = _register(client, "Alice@Example.com", "SecurePass99!", "Alice Dev")
    assert reg["user"]["email"] == "alice@example.com"
    assert reg["user"]["onboarding_completed"] is False
    token = reg["access_token"]

    # Duplicate registration blocked
    dup = client.post(
        "/api/v1/auth/register",
        json={"email": "alice@example.com", "password": "SecurePass99!", "full_name": "Dup"},
    )
    assert dup.status_code == 409

    # /auth/me succeeds with Bearer token
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["email"] == "alice@example.com"

    # Wrong password fails
    bad_login = client.post(
        "/api/v1/auth/login",
        json={"email": "alice@example.com", "password": "WrongPassword!"},
    )
    assert bad_login.status_code == 401

    # Valid login succeeds
    good_login = client.post(
        "/api/v1/auth/login",
        json={"email": "alice@example.com", "password": "SecurePass99!"},
    )
    assert good_login.status_code == 200
    login_token = good_login.json()["access_token"]

    # Logout revokes token jti
    out = client.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {login_token}"})
    assert out.status_code == 200
    assert out.json()["status"] == "logged_out"

    # Revoked token is rejected
    after = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {login_token}"})
    assert after.status_code == 401
    assert after.json()["detail"]["code"] == "TOKEN_REVOKED"

    # Tampered token rejected
    tampered = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer invalid.jwt.token"})
    assert tampered.status_code == 401

    with SessionLocal() as db:
        assert len(db.scalars(select(RevokedToken)).all()) == 1


def test_optional_oauth_unconfigured_and_mocked_flow(m1_client):
    client, app, _, _ = m1_client

    # Unconfigured OAuth returns clean 501
    unconf = client.get("/api/v1/auth/oauth/google/login")
    assert unconf.status_code == 501
    assert unconf.json()["detail"]["code"] == "OAUTH_NOT_CONFIGURED"

    # Unsupported provider returns 400
    bad_prov = client.get("/api/v1/auth/oauth/unknownprovider/login")
    assert bad_prov.status_code == 400

    # Mocked OAuth provider creates passwordless account
    class FakeOAuthService(OAuthProviderService):
        def get_authorization_url(self, provider: str, state: str | None = None) -> tuple[str, str]:
            resolved_state = state or create_oauth_state(provider)
            return f"https://accounts.google.com/o/oauth2/v2/auth?mock=1&state={resolved_state}", resolved_state

        def exchange_code(self, provider: str, code: str, state: str | None = None) -> OAuthUserInfo:
            return OAuthUserInfo(
                provider=provider,
                subject="google-sub-12345",
                email="oauth.user@example.com",
                full_name="OAuth Candidate",
                email_verified=True,
            )

    app.dependency_overrides[get_oauth_provider_service] = lambda: FakeOAuthService()
    try:
        login_init = client.get("/api/v1/auth/oauth/google/login")
        assert login_init.status_code == 200
        assert "accounts.google.com" in login_init.json()["authorization_url"]
        oauth_state = login_init.json()["state"]

        mismatch = client.get(
            "/api/v1/auth/oauth/google/callback?code=authcode1&state=wrong",
            follow_redirects=False,
        )
        assert mismatch.status_code == 400
        assert mismatch.json()["detail"]["code"] == "OAUTH_STATE_MISMATCH"

        invalid_state = "not-a-valid-signed-state"
        client.cookies.clear()
        invalid = client.get(
            f"/api/v1/auth/oauth/google/callback?code=authcode1&state={invalid_state}",
            headers={"Cookie": f"jobpilot_oauth_google={invalid_state}"},
            follow_redirects=False,
        )
        assert invalid.status_code == 400
        assert invalid.json()["detail"]["code"] == "OAUTH_STATE_INVALID"
        client.cookies.set("jobpilot_oauth_google", oauth_state, path="/api/v1/auth/oauth/")

        cb = client.get(
            f"/api/v1/auth/oauth/google/callback?code=authcode1&state={oauth_state}",
            follow_redirects=False,
        )
        assert cb.status_code == 303
        assert cb.headers["location"].startswith("http://localhost:3000/auth/callback#access_token=")
        oauth_token = cb.headers["location"].split("access_token=", maxsplit=1)[1]
        assert oauth_token

        # Password login rejected cleanly for passwordless OAuth account
        pw_attempt = client.post(
            "/api/v1/auth/login",
            json={"email": "oauth.user@example.com", "password": "SomePassword123!"},
        )
        assert pw_attempt.status_code == 401
        assert pw_attempt.json()["detail"]["code"] == "OAUTH_ACCOUNT_ONLY"

        # Passwordless OAuth account requires confirm_phrase="DELETE"
        bad_del = client.request(
            "DELETE",
            "/api/v1/auth/delete-account",
            headers={"Authorization": f"Bearer {oauth_token}"},
            json={"confirm": True, "confirm_phrase": "NO"},
        )
        assert bad_del.status_code == 400

        ok_del = client.request(
            "DELETE",
            "/api/v1/auth/delete-account",
            headers={"Authorization": f"Bearer {oauth_token}"},
            json={"confirm": True, "confirm_phrase": "DELETE"},
        )
        assert ok_del.status_code == 200
        assert ok_del.json()["deleted"] is True

        # Deleted user's token is rejected immediately
        after_del = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {oauth_token}"})
        assert after_del.status_code == 401
    finally:
        app.dependency_overrides.clear()


def test_account_deletion_cascades_db_and_purges_disk_artifacts(m1_client):
    client, _, upload_dir, tailored_dir = m1_client
    reg = _register(client, "delete.me@example.com", "DeletePass123!", "Delete User")
    user_id = reg["user"]["id"]
    token = reg["access_token"]

    # Create user-scoped disk files simulating uploads & tailored exports
    u_up = upload_dir / user_id
    u_tail = tailored_dir / user_id
    u_up.mkdir(parents=True, exist_ok=True)
    u_tail.mkdir(parents=True, exist_ok=True)
    (u_up / "resume.pdf").write_bytes(b"%PDF-1.4\n")
    (u_tail / "tailored.pdf").write_bytes(b"%PDF-1.4\n")

    # Wrong password rejected
    wrong = client.request(
        "DELETE",
        "/api/v1/auth/delete-account",
        headers={"Authorization": f"Bearer {token}"},
        json={"confirm": True, "password": "WrongPassword!"},
    )
    assert wrong.status_code == 401
    assert u_up.exists()

    # Correct password hard-deletes DB rows + disk folders
    ok = client.request(
        "DELETE",
        "/api/v1/auth/delete-account",
        headers={"Authorization": f"Bearer {token}"},
        json={"confirm": True, "password": "DeletePass123!"},
    )
    assert ok.status_code == 200
    assert not u_up.exists()
    assert not u_tail.exists()

    # Token rejected for deleted user
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 401

    with SessionLocal() as db:
        assert db.scalar(select(User).where(User.id == user_id)) is None
        assert db.scalar(select(CandidateProfile).where(CandidateProfile.user_id == user_id)) is None
        assert db.scalar(select(OnboardingResponse).where(OnboardingResponse.user_id == user_id)) is None


def test_rate_limiting_and_non_spoofable_ip(m1_client, monkeypatch: pytest.MonkeyPatch):
    client, _, _, _ = m1_client
    monkeypatch.setenv("RATE_LIMIT_AUTH_PER_MIN", "3")
    clear_settings_cache()
    reset_rate_limiter()

    for i in range(3):
        r = client.post(
            "/api/v1/auth/login",
            headers={"X-Forwarded-For": f"203.0.113.{i + 10}"},
            json={"email": "nobody@example.com", "password": "BadPassword1!"},
        )
        assert r.status_code == 401

    # 4th attempt hits 429 even with spoofed X-Forwarded-For because TRUST_PROXY_HEADERS=false
    r4 = client.post(
        "/api/v1/auth/login",
        headers={"X-Forwarded-For": "198.51.100.99"},
        json={"email": "nobody@example.com", "password": "BadPassword1!"},
    )
    assert r4.status_code == 429
    assert "retry-after" in {k.lower() for k in r4.headers.keys()}

    reset_rate_limiter()
    r5 = client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@example.com", "password": "BadPassword1!"},
    )
    assert r5.status_code == 401


def test_multi_user_isolation_profile_and_onboarding(m1_client):
    client, _, _, _ = m1_client
    a = _register(client, "user.a@example.com", "PasswordA123!", "User A")
    b = _register(client, "user.b@example.com", "PasswordB123!", "User B")
    tok_a = a["access_token"]
    tok_b = b["access_token"]

    # User A saves profile & onboarding data
    client.put(
        "/api/v1/onboarding",
        headers={"Authorization": f"Bearer {tok_a}"},
        json={
            "complete": False,
            "current_step": 3,
            "headline": "User A Secret Headline",
            "skills": [{"name": "Rust", "proficiency": "Expert", "category": "language"}],
        },
    )

    # User B must NEVER see User A's headline or skills
    b_onb = client.get("/api/v1/onboarding", headers={"Authorization": f"Bearer {tok_b}"})
    assert b_onb.status_code == 200
    assert b_onb.json()["answers"] == {}

    b_prof = client.get("/api/v1/profile", headers={"Authorization": f"Bearer {tok_b}"})
    assert b_prof.status_code == 200
    assert b_prof.json()["user_id"] == b["user"]["id"]
    assert b_prof.json()["profile"]["headline"] == ""
    assert b_prof.json()["skills"] == []


def test_security_helpers_ssrf_encryption_logging_and_uploads(m1_client):
    # SSRF guard
    assert is_safe_http_url("https://boards-api.greenhouse.io/v1/boards/acme/jobs") is True
    for bad_url in [
        "http://127.0.0.1:8000/admin",
        "http://localhost/secret",
        "http://10.0.0.5/internal",
        "http://172.16.5.4/internal",
        "http://192.168.1.10/router",
        "http://169.254.169.254/latest/meta-data/",
        "http://[::1]:8080/",
        "http://service.internal/api",
        "http://printer.local/",
        "ftp://example.com/file",
        "https://user:pass@example.com/",
    ]:
        assert is_safe_http_url(bad_url) is False, f"Should have blocked {bad_url}"

    # Fernet API key encryption & masking
    raw_key = "sk-test-1234567890abcdef"
    enc = encrypt_secret(raw_key)
    assert enc != raw_key
    assert decrypt_secret(enc) == raw_key
    assert mask_api_key(raw_key) == "...cdef"

    # Log secret redaction
    sample_log = "Using key sk-proj-abc1234567890xyz hf_SecretToken123456 gsk_Key987654321012 AIzaSyDummyKey123456789012 Bearer jwt.token.value password=MySecretPass99"
    redacted = redact_secrets(sample_log)
    assert "sk-proj-" not in redacted
    assert "hf_Secret" not in redacted
    assert "gsk_Key" not in redacted
    assert "AIzaSy" not in redacted
    assert "jwt.token.value" not in redacted
    assert "MySecretPass99" not in redacted

    # Filename sanitization
    assert sanitize_filename("../../etc/passwd") == "passwd"

    # Valid PDF upload
    pdf_doc = pymupdf.open()
    page = pdf_doc.new_page()
    page.insert_text((72, 72), "Candidate Resume Python FastAPI")
    pdf_bytes = pdf_doc.tobytes()
    pdf_doc.close()
    assert validate_upload_bytes("../../my_cv.pdf", pdf_bytes) == ("my_cv.pdf", "pdf")

    # Valid DOCX upload
    docx_buf = io.BytesIO()
    d = docx.Document()
    d.add_paragraph("Candidate Resume Python FastAPI")
    d.save(docx_buf)
    docx_bytes = docx_buf.getvalue()
    assert validate_upload_bytes("resume.docx", docx_bytes) == ("resume.docx", "docx")

    # Reject fake/corrupt PDF, oversized file, and DOCX zip-bomb
    with pytest.raises(Exception) as exc_fake:
        validate_upload_bytes("evil.pdf", b"NOT_A_PDF")
    assert exc_fake.value.status_code == 400

    with pytest.raises(Exception) as exc_big:
        validate_upload_bytes("big.pdf", pdf_bytes, max_bytes=10)
    assert exc_big.value.status_code == 413

    bomb_buf = io.BytesIO()
    with zipfile.ZipFile(bomb_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", "<Types></Types>")
        zf.writestr("word/document.xml", "A" * 200_000)
    with pytest.raises(Exception) as exc_bomb:
        validate_upload_bytes("bomb.docx", bomb_buf.getvalue(), max_docx_uncompressed=10_000)
    assert exc_bomb.value.status_code == 400


def test_production_config_fails_fast_on_missing_or_placeholder_secrets():
    with pytest.raises(ValueError):
        WebSettings(app_env="production", jwt_secret_key="", encryption_key="")
    with pytest.raises(ValueError):
        WebSettings(
            app_env="production",
            jwt_secret_key="dev-only-change-me-in-production-32-bytes",
            encryption_key="",
        )
    # Dev settings produce deterministic non-empty keys
    dev = WebSettings(app_env="development", jwt_secret_key="", encryption_key="")
    assert len(dev.jwt_secret_key) >= 32
    assert len(dev.encryption_key) >= 32
    assert get_web_settings() is not None
