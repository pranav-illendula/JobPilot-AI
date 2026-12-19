# AI CAREER MATCH

A multi-user, privacy-preserving AI-powered job and internship discovery, hybrid matching, resume intelligence, and application tracking web platform serving software engineering and technology candidates globally (students, freshers, recent graduates, experienced professionals, career switchers, part-time, and freelance talent).

> **Human-in-the-Loop Guarantee:** AI CAREER MATCH is strictly a discovery, matching, and preparation platform. It **never** auto-submits applications, bypasses CAPTCHAs or authentication walls, or fabricates job listings, compensation, or resume claims. Tailored resumes always remain `pending_review` until explicit candidate approval.

---

## Current Implementation Status (Phases 1–6 Complete)

| Phase | Scope | Status |
|---|---|---|
| **Phase 1 (M1)** | Architecture & schema docs, core security/rate-limiting, 21-table SQLAlchemy ORM, multi-user auth/OAuth, 15-question onboarding & persistent profile | **Complete** (`9/9` tests passing) |
| **Phase 2 (M2)** | Modular free-source job discovery connectors, schema normalization, fraud & SSRF-guarded URL verification, cross-source deduplication, stale refresh | **Complete** (`7/7` tests passing) |
| **Phase 3 (M3)** | Hybrid AI matching engine (local HF/TF-IDF embeddings, independent hard eligibility rules, 8-component 100% scoring, 4 bands, 8 explanation fields) | **Complete** (`4/4` tests passing) |
| **Phase 4 (M4)** | Dashboard summary, Job Feed filters & portable `NULLS LAST` sorting, Saved Jobs & 8-status Application Tracking, unified FastAPI entrypoint (`app/web.py`) | **Complete** (`5/5` tests passing) |
| **Phase 5 (M5)** | PDF/DOCX Resume Intelligence (consent-gated upload, profile compare, local HF/TF-IDF RAG & BYOK external LLM tailoring, anti-fabrication verifier, approval gate, PDF/DOCX export), Fernet-encrypted BYOK API keys, Notifications & APScheduler | **Complete** (`5/5` tests passing) |
| **Phase 6 (M6)** | Responsive Next.js App Router frontend (`frontend/`), Docker/Compose deployment, live-website E2E & security audit | **Complete** |

---

## Implemented Backend Platform (Phases 1–5)

### 1. Unified FastAPI Web Server (`app/web.py`, `app/api/v1/router.py`)
- **Health & OpenAPI:** `GET /health` and interactive Swagger/OpenAPI docs at `/docs`.
- **CORS, Lifespan & Rate Limiting:** Configurable `CORS_ORIGINS`, automatic SQLAlchemy table initialization on startup, optional `APScheduler` lifecycle (`SCHEDULER_ENABLED`), secret-redacting logging (`app/core/logging.py`), and sliding-window rate limiting (`app/core/rate_limit.py`).

### 2. Multi-User Authentication, Security & Isolation (`app/api/v1/auth.py`)
- **Argon2id + HS256 JWT (`jti` Revocation):** `POST /api/v1/auth/register`, `POST /api/v1/auth/login`, `POST /api/v1/auth/logout`, `GET /api/v1/auth/me`, optional OAuth2 (`GET /api/v1/auth/oauth/{provider}/login|callback`), and `DELETE /api/v1/auth/delete-account` (commits DB cascade deletion + purges `data/uploads/{user_id}` and `data/tailored/{user_id}`). OAuth uses a signed, provider-bound, short-lived state cookie and returns successful sessions to the frontend at `/auth/callback`.
- **Strict Multi-User Isolation:** Every user-owned table enforces `user_id` ownership and `ON DELETE CASCADE`; cross-user access returns `403`/`404`.

### 3. 15-Question Onboarding & Persistent Profile (`app/api/v1/onboarding.py`, `app/api/v1/profile.py`)
- **`GET/PUT /api/v1/onboarding`:** Partial draft saves (`complete=false`), experience year/month fields only for Working professional, conditional Q5 multi-type compensation, conditional Q12 internship duration, Q6 primary/secondary/custom domain split across 16 canonical tech domains + `Other`, and optional fresher Q9 fields. Location suggestions (`GET /api/v1/onboarding/options/locations`) are constrained to known listings plus the Indian tech-hub directory; default country/currency are India/INR.
- **Resume-assisted profile setup:** The onboarding skills step supports consent-gated PDF/DOCX upload and editable parsed skills/education. Institution search uses published NIRF 2024 category entries and JoSAA 2026 participants (`frontend/public/data/institutions.json`); the catalogue is not exhaustive and allows manual institution entry. Indian city suggestions span tier-1 and selected tier-2 tech hubs (`app/data/india_tech_cities.json`).
- **`require_onboarded` Gate & Profile CRUD:** Gates discovery, matching, feed, dashboard, applications, and resume tailoring (`403 ONBOARDING_REQUIRED`) until completed. Completed users are never re-prompted on login and can edit via `GET/PUT /api/v1/profile`.

### 4. Modular Job Discovery Engine (`app/connectors/`, `app/api/v1/discovery.py`)
- **Free Public Connectors:** `remotive`, `himalayas`, `greenhouse`, `lever`, `ashby`, and configurable `rss_feeds` respecting `robots.txt`, rate limits, timeouts, and `httpx.MockTransport` testability.
- **Key-Gated Pluggable Interfaces:** `app/connectors/key_gated_stubs.py` (`adzuna`, `jsearch`, `usajobs`) remain disabled unless official API keys are configured and never fabricate listings.
- **Endpoints:** `POST /api/v1/discovery/run`, `GET /api/v1/discovery/sources`.

### 5. Hybrid AI Matching Engine (`app/ai/`, `app/api/v1/matching.py`)
- **Local-First Embeddings:** `EMBEDDING_BACKEND=auto|hf|tfidf` attempts local Hugging Face `sentence-transformers/all-MiniLM-L6-v2` and falls back deterministically to `numpy` TF-IDF + cosine similarity when offline or when optional ML weights are absent.
- **Exact R5 Weights, Bands & Hard Eligibility:** 25/20/15/15/10/5/5/5 weights; **Excellent** (85–100), **Strong** (75–84), **Stretch** (55–74), **Low** (<55); independent hard eligibility surfacing (never hidden by high weighted score); 8 explanation fields; non-blocking preferred skills.
- **Endpoints:** `POST /api/v1/matching/recompute`, `GET /api/v1/matching/{job_id}`.

### 6. Dashboard, Job Feed, Saved Jobs & Application Tracker (`app/api/v1/{dashboard,jobs,applications}.py`)
- **Dashboard (`GET /api/v1/dashboard/summary`):** Overview counts (`total_relevant`, `excellent`, `strong`, `stretch`, `ineligible_count`, `newly_discovered`, `upcoming_deadlines`, `saved_count`, `applied_count`, `unread_notifications`) with lazy-ensure matching.
- **Job Feed (`GET /api/v1/jobs`, `GET /api/v1/jobs/{job_id}`):** Multi-facet filtering (`opportunity_type`, `domain`, `location`, `work_mode`, `compensation_min`, `experience_level`, `match_score_min`, `band`, `company_type`, `verified_only`, `eligible_only`, `include_dismissed`, `search`) and portable `NULLS LAST` sorting (`highest_match`, `latest_posted`, `closest_deadline`, `highest_compensation`).
- **Save, Dismiss & 8-Status Application Tracking:** `POST/DELETE /api/v1/jobs/{job_id}/save` (syncs idempotently with `applications(status="Saved")`), `POST/DELETE /api/v1/jobs/{job_id}/dismiss`, and `GET/POST/PATCH/DELETE /api/v1/applications` supporting all 8 statuses (`Saved`, `Interested`, `Applied`, `Assessment`, `Interview`, `Offer`, `Rejected`, `Withdrawn`), manual notes, and approved-tailored-resume attachment verification.

### 7. Resume Intelligence, Encrypted BYOK API Keys & Notifications (`app/api/v1/{resumes,settings,notifications}.py`)
- **Consent-Gated Upload & Parsing (`POST /api/v1/resumes/upload`, `GET/DELETE /api/v1/resumes`, `GET /api/v1/resumes/{id}/compare`):** Enforces `consent_accepted=true` before reading bytes, validates PDF/DOCX magic bytes + corrupt/encrypted PDF + DOCX zip-bomb limits, extracts structured sections (`education`, `skills`, `experience`, `projects`, `certifications`, `achievements`), and diffs against the candidate's DB profile.
- **Factual RAG Tailoring, Anti-Fabrication Verifier & Approval Gate:** `POST /api/v1/resumes/{id}/tailor` defaults to free local HF/TF-IDF RAG (`mode="local"`); optional `mode="external_llm"` uses the candidate's Fernet-encrypted key (`GET/PUT/DELETE /api/v1/settings/api-keys`) with PII stripped before external calls. Every output passes ground-truth anti-fabrication verification, requires explicit approval (`POST /api/v1/resumes/tailored/{tailored_id}/review`), and exports to real PDF (`reportlab`) or DOCX (`python-docx`) via `GET /api/v1/resumes/tailored/{tailored_id}/download?format=pdf|docx` (`403` until approved).
- **Notifications & Background Automation:** `GET /api/v1/notifications`, `PATCH /api/v1/notifications/{id}/read`, `POST /api/v1/notifications/read-all`, `GET/PUT /api/v1/notifications/preferences` with deterministic `dedup_key` deduplication across 5 categories (`daily_discovery`, `weekly_summary`, `high_match`, `deadline_reminder`, `application_followup`), optional SMTP hooks, and `APScheduler` (`SCHEDULER_ENABLED`) pruning expired `revoked_tokens`.

---

## Documentation
- `docs/ARCHITECTURE.md` — System architecture, security/isolation model, and legacy boundaries
- `docs/DATABASE_SCHEMA.md` — ER diagram and 21-table SQLAlchemy schema specification
- `docs/ROADMAP.md` — Phased 1–6 roadmap and verification gates
- `docs/API_COST_ANALYSIS.md` — $0/month free-tier stack vs optional paid LLM/job APIs
- `docs/JOB_SOURCE_ASSESSMENT.md` — Legal (`robots.txt`/ToS) and technical assessment of job platforms

---

## Setup, Running & Verification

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
   Key variables documented in `.env.example`:
   - **Runtime & Database:** `APP_ENV`, `LOG_LEVEL`, `TIMEZONE`, `DATABASE_URL` (default `sqlite:///./data/aicm.db`; supports `postgresql+psycopg://...`)
   - **Security & Encryption:** `JWT_SECRET_KEY`, `JWT_ALGORITHM`, `JWT_EXPIRE_MINUTES`, `ENCRYPTION_KEY` (Fernet key; required non-placeholder in `production`)
   - **CORS, Proxy & Rate Limits:** `CORS_ORIGINS`, `TRUST_PROXY_HEADERS`, `RATE_LIMIT_ENABLED`, `RATE_LIMIT_AUTH_PER_MIN`, `RATE_LIMIT_API_PER_MIN`
   - **Optional OAuth2:** `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`, `GITHUB_OAUTH_CLIENT_ID`, `GITHUB_OAUTH_CLIENT_SECRET`, `OAUTH_REDIRECT_BASE_URL`, `FRONTEND_BASE_URL`. Register `http://localhost:8000/api/v1/auth/oauth/google/callback` and/or `http://localhost:8000/api/v1/auth/oauth/github/callback` in the provider console. Without provider credentials, social sign-in returns `OAUTH_NOT_CONFIGURED`.
   - **Uploads & Discovery:** `MAX_UPLOAD_BYTES`, `MAX_DOCX_UNCOMPRESSED_BYTES`, `UPLOAD_DIR`, `TAILORED_DIR`, `MAX_JOBS_PER_CONNECTOR`, `MAX_VERIFY_URLS_PER_RUN`, `CONNECTOR_TIMEOUT_SECONDS`, `CONNECTOR_RATE_LIMIT_SECONDS`, `STALE_LISTING_HOURS`, `ADZUNA_APP_ID`, `ADZUNA_APP_KEY`, `JSEARCH_API_KEY`, `USAJOBS_API_KEY`, `USAJOBS_USER_AGENT`
   - **AI, Cache, Scheduler & SMTP:** `EMBEDDING_BACKEND`, `HF_EMBEDDING_MODEL`, `HF_TAILOR_MODEL`, `HF_LOCAL_FILES_ONLY`, `REDIS_URL`, `SCHEDULER_ENABLED`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL`, `SMTP_USE_TLS`

3. **Run the FastAPI backend server locally:**
   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn app.web:app --reload --port 8000
   ```
   - OpenAPI / Swagger UI: `http://localhost:8000/docs`
   - Healthcheck: `http://localhost:8000/health`

4. **Run the verified test suite (Phases 1–5 + non-LaTeX legacy tests):**
   ```powershell
   .\.venv\Scripts\python.exe -m pytest tests/ -k "not test_real_latex_compilation_and_pdf_validation" -v
   ```
   Expected current result: **48 passed, 1 deselected**.

5. **Run the Next.js frontend locally:**
   ```powershell
   Copy-Item frontend/.env.example frontend/.env.local
   Set-Location frontend
   npm install
   npm run dev
   ```
   Open `http://localhost:3000` (keep the host consistent with the OAuth callback and API settings).

6. **Run the Docker Compose stack:**
   ```powershell
   docker compose up --build
   ```
   Services are FastAPI (`8000`), Next.js (`3000`), and PostgreSQL (`5432`). Optional Redis can be enabled with `docker compose --profile with-redis up --build`.

---

## Known Limitations (Current Phase 6 Checkpoint)
- **ToS-Restricted & Key-Gated Job Boards:** Platforms with strict anti-bot/ToS restrictions (LinkedIn, Glassdoor, Indeed, Internshala, Wellfound, Naukri) are not scraped automatically in the web discovery engine; Adzuna, JSearch, and USAJobs require operator API keys to activate.
- **Optional Heavy ML Stack:** `requirements-ml.txt` (`sentence-transformers`, `transformers`, `torch`) is optional; when absent or offline, `EMBEDDING_BACKEND=auto` seamlessly falls back to deterministic `numpy` TF-IDF + cosine similarity and local RAG tailoring.
- **Windows MiKTeX Legacy Test:** Legacy test `tests/test_resume_pipeline.py::test_real_latex_compilation_and_pdf_validation` can fail in sandboxed Windows environments due to MiKTeX registry access permissions (`pdflatex.exe`). The multi-user web platform uses pure-Python PDF/DOCX libraries (`pymupdf`, `python-docx`, `reportlab`) and does not require `pdflatex`.
- **OAuth Credentials:** Google/GitHub sign-in is implemented but cannot succeed until provider-issued client ID/secret values and the matching callback URLs are configured. The institution snapshot contains published NIRF 2024 ranking entries and JoSAA 2026 participants, not every Indian institution; candidates can enter other institutions manually.
- **Frontend Lint:** The workspace-wide ESLint command reports existing issues in other routes; targeted ESLint checks for the updated onboarding and auth pages pass.

---

## Legacy Single-User CLI (Preserved for Backward Compatibility)

The original single-user internship CLI (`app/main.py`, `app/config/*.yaml`, `app/storage/*`, `app/integrations/google_*`, `app/resume/latex_*`, `.github/workflows/daily_jobagent.yml`) remains intact and isolated from the multi-user web platform.

```powershell
# Legacy CLI verification & dry run (uses app/config/profile.yaml & preferences.yaml)
python -m app.main verify-env
python -m app.main check-schedule
python -m app.main run --dry-run
```
