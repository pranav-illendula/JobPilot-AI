# AI CAREER MATCH

A multi-user, privacy-preserving AI-powered job and internship discovery, hybrid matching, resume intelligence, and application tracking web platform serving software engineering and technology candidates globally (students, freshers, recent graduates, experienced professionals, career switchers, part-time, and freelance talent).

> **Human-in-the-Loop Guarantee:** AI CAREER MATCH is strictly a discovery, matching, and preparation platform. It **never** auto-submits applications, bypasses CAPTCHAs or authentication walls, or fabricates job listings, compensation, or resume claims.

---

## Current Implementation Status (Phases 1–3 Complete, Phases 4–6 Planned)

| Phase | Scope | Status |
|---|---|---|
| **Phase 1 (M1)** | Architecture & schema docs, core security/rate-limiting, 21-table SQLAlchemy ORM, multi-user auth/OAuth, 15-question onboarding & persistent profile | **Complete** (`9/9` tests passing) |
| **Phase 2 (M2)** | Modular free-source job discovery connectors, schema normalization, fraud & SSRF-guarded URL verification, cross-source deduplication, stale refresh | **Complete** (`7/7` tests passing) |
| **Phase 3 (M3)** | Hybrid AI matching engine (local HF/TF-IDF embeddings, independent hard eligibility rules, 8-component 100% scoring, 4 bands, 8 explanation fields) | **Complete** (`4/4` tests passing) |
| **Phase 4 (M4)** | Dashboard summary, Job Feed filters & `NULLS LAST` sorting, Saved Jobs, 8-status Application Tracking, unified FastAPI entrypoint (`app/web.py`) | **Planned** |
| **Phase 5 (M5)** | PDF/DOCX Resume Intelligence (RAG tailoring + anti-fabrication verifier + approval gate), Fernet-encrypted BYOK API keys, Notifications & APScheduler | **Planned** |
| **Phase 6 (M6)** | Responsive Next.js App Router frontend (`frontend/`), Docker/Compose deployment, live-website E2E & security audit | **Planned** |

---

## Implemented Features (Phases 1–3)

### 1. Multi-User Authentication, Security & Isolation (`app/core/`, `app/db/`, `app/api/v1/auth.py`)
- **Argon2id + HS256 JWT (`jti` Revocation):** Registration (`/api/v1/auth/register`), login (`/api/v1/auth/login`), logout (`/api/v1/auth/logout`), current user (`/api/v1/auth/me`), optional OAuth2 (`/api/v1/auth/oauth/{provider}/login|callback`), and full account deletion (`/api/v1/auth/delete-account`) with DB cascade + disk purge.
- **Strict Multi-User Isolation:** All user-owned tables (`candidate_profiles`, `onboarding_responses`, `candidate_skills`, `education`, `experience`, `preferences`, `match_results`, `saved_jobs`, `applications`, `uploaded_resumes`, `tailored_resumes`, `user_api_keys`, `notifications`, `notification_preferences`) enforce `user_id` ownership and `ON DELETE CASCADE`.
- **Security Controls:** Fail-fast production secret validation (`JWT_SECRET_KEY`, `ENCRYPTION_KEY`), Fernet encryption for user keys, hardened SSRF URL validation (`is_safe_http_url`), PDF/DOCX magic-byte & zip-bomb validation, secret-redacting logging (`app/core/logging.py`), and sliding-window rate limiting (`app/core/rate_limit.py`).

### 2. 15-Question Onboarding & Persistent Profile (`app/api/v1/onboarding.py`, `app/api/v1/profile.py`)
- **15-Question Structured Onboarding (`GET/PUT /api/v1/onboarding`):** Supports partial draft saves (`complete=false`), conditional Q2 experience fields, conditional Q5 multi-type compensation, conditional Q12 internship duration, Q6 primary/secondary/custom domain split across all 16 canonical tech domains + `Other`, and optional fresher Q9 fields.
- **Gating & Persistence:** `require_onboarded` gates discovery/matching routes (`403 ONBOARDING_REQUIRED`) until completed; once completed, users are never re-prompted on login and can edit their persistent profile anytime via `GET/PUT /api/v1/profile`.

### 3. Modular Job Discovery Engine (`app/connectors/`, `app/services/discovery_service.py`, `app/api/v1/discovery.py`)
- **Free Public Connectors:** `remotive`, `himalayas`, `greenhouse`, `lever`, `ashby`, and configurable `rss_feeds`, each respecting `robots.txt`, timeouts, and rate limits, with `httpx.MockTransport` support for deterministic offline testing.
- **Key-Gated Pluggable Interfaces:** `app/connectors/key_gated_stubs.py` (`adzuna`, `jsearch`, `usajobs`) remain disabled unless API keys are configured and never fabricate listings.
- **Normalization, Fraud & Deduplication:** `app/services/job_normalizer.py` maps listings to the standard schema (marking unknown fields `"Unavailable"` / `None`), screens fraud (`evaluate_fraud_risk`), verifies URLs safely with SSRF checks, refreshes stale/expired listings, isolates connector failures, and deduplicates across sources while preferring official ATS boards.

### 4. Hybrid AI Matching Engine (`app/ai/`, `app/services/eligibility_service.py`, `app/services/matching_service.py`, `app/api/v1/matching.py`)
- **Free Local Embeddings + Optional External LLM Gateway:** `EMBEDDING_BACKEND=auto|hf|tfidf` tries local Hugging Face `sentence-transformers/all-MiniLM-L6-v2` and falls back automatically to deterministic `numpy` TF-IDF + cosine similarity when offline or when optional ML packages are not installed. External LLM calls strip PII before sending context.
- **Exact R5 Weights & Bands:** Technical Skills (25%), Domain Relevance (20%), Experience & Eligibility (15%), Location & Work Mode (15%), Compensation (10%), Education (5%), Availability & Duration (5%), Organization Preferences (5%); classified into **Excellent** (85–100), **Strong** (75–84), **Stretch** (55–74), and **Low** (<55).
- **Independent Hard Eligibility & 8 Explanation Fields:** Mandatory location, work authorization, degree/CGPA, and experience restrictions are surfaced independently (`hard_eligibility_passed`, `eligibility_status`) and are never masked by a high weighted score. Missing preferred skills never block a match.

---

## Documentation
- `docs/ARCHITECTURE.md` — System architecture, security/isolation model, and legacy boundaries
- `docs/DATABASE_SCHEMA.md` — ER diagram and 21-table SQLAlchemy schema specification
- `docs/ROADMAP.md` — Phased 1–6 roadmap and verification gates
- `docs/API_COST_ANALYSIS.md` — $0/month free-tier stack vs optional paid LLM/job APIs
- `docs/JOB_SOURCE_ASSESSMENT.md` — Legal (`robots.txt`/ToS) and technical assessment of job platforms

---

## Setup & Local Verification

1. **Create virtual environment and install dependencies:**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   # Optional heavy local ML embeddings (platform falls back to numpy TF-IDF if omitted):
   # pip install -r requirements-ml.txt
   ```

2. **Configure environment variables:**
   ```powershell
   Copy-Item .env.example .env
   ```
   See `.env.example` for all supported variables:
   - **Runtime & DB:** `APP_ENV`, `LOG_LEVEL`, `TIMEZONE`, `DATABASE_URL` (default `sqlite:///./data/aicm.db`; supports `postgresql+psycopg://...`)
   - **Auth & Encryption:** `JWT_SECRET_KEY`, `JWT_ALGORITHM`, `JWT_EXPIRE_MINUTES`, `ENCRYPTION_KEY` (required non-placeholder in `production`)
   - **CORS, Proxy & Rate Limits:** `CORS_ORIGINS`, `TRUST_PROXY_HEADERS`, `RATE_LIMIT_ENABLED`, `RATE_LIMIT_AUTH_PER_MIN`, `RATE_LIMIT_API_PER_MIN`
   - **Optional OAuth2:** `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`, `GITHUB_OAUTH_CLIENT_ID`, `GITHUB_OAUTH_CLIENT_SECRET`, `OAUTH_REDIRECT_BASE_URL`
   - **Uploads & Discovery:** `MAX_UPLOAD_BYTES`, `MAX_DOCX_UNCOMPRESSED_BYTES`, `UPLOAD_DIR`, `TAILORED_DIR`, `MAX_JOBS_PER_CONNECTOR`, `MAX_VERIFY_URLS_PER_RUN`, `CONNECTOR_TIMEOUT_SECONDS`, `CONNECTOR_RATE_LIMIT_SECONDS`, `STALE_LISTING_HOURS`, `ADZUNA_APP_ID`, `ADZUNA_APP_KEY`, `JSEARCH_API_KEY`, `USAJOBS_API_KEY`, `USAJOBS_USER_AGENT`
   - **AI, Cache, Scheduler & SMTP:** `EMBEDDING_BACKEND`, `HF_EMBEDDING_MODEL`, `HF_TAILOR_MODEL`, `HF_LOCAL_FILES_ONLY`, `REDIS_URL`, `SCHEDULER_ENABLED`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL`, `SMTP_USE_TLS`

3. **Run the verified test suite (Phases 1–3 + non-LaTeX legacy tests):**
   ```powershell
   .\.venv\Scripts\python.exe -m pytest tests/ -k "not test_real_latex_compilation_and_pdf_validation" -v
   ```
   Expected current result: **34 passed, 1 deselected**.

---

## Known Limitations (Current Phase 3 Checkpoint)
- **Web Entrypoint & Frontend Pending (Phases 4–6):** Unified FastAPI entrypoint (`app/web.py`), dashboard/feed/applications endpoints, resume intelligence upload/tailoring endpoints, notifications/scheduler, and the Next.js frontend (`frontend/`) are scheduled for Phases 4–6. Currently, Phase 1–3 routers are mounted and exercised via FastAPI `TestClient` suites.
- **ToS-Restricted & Key-Gated Job Boards:** Platforms with strict anti-bot/ToS restrictions (LinkedIn, Glassdoor, Indeed, Internshala, Wellfound, Naukri) are not scraped automatically in the web discovery engine; Adzuna, JSearch, and USAJobs require user/operator API keys to activate.
- **Optional Heavy ML Stack:** `requirements-ml.txt` (`sentence-transformers`, `transformers`, `torch`) is optional; when absent or offline, `EMBEDDING_BACKEND=auto` seamlessly falls back to deterministic `numpy` TF-IDF + cosine similarity.
- **Windows MiKTeX Legacy Test:** Legacy test `tests/test_resume_pipeline.py::test_real_latex_compilation_and_pdf_validation` can fail in sandboxed Windows environments due to MiKTeX registry access permissions (`pdflatex.exe`). The multi-user web platform uses pure-Python PDF/DOCX libraries (`pymupdf`, `python-docx`, `reportlab`) and does not require `pdflatex`.

---

## Legacy Single-User CLI (Preserved for Backward Compatibility)

The original single-user internship CLI (`app/main.py`, `app/config/*.yaml`, `app/storage/*`, `app/integrations/google_*`, `app/resume/latex_*`, `.github/workflows/daily_jobagent.yml`) remains intact and isolated from the multi-user web platform.

```powershell
# Legacy CLI verification & dry run (uses app/config/profile.yaml & preferences.yaml)
python -m app.main verify-env
python -m app.main check-schedule
python -m app.main run --dry-run
```
