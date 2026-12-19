# AGENTS.md — AI CAREER MATCH Execution Guide & Phase Handoff Log

> **Purpose:** Single source of truth for any AI coding agent working on **AI CAREER MATCH** (`c:\Users\prana\AI Job agent`).
> Every agent **must** read this file, `docs/ARCHITECTURE.md`, and `docs/ROADMAP.md` before writing code, and **must update this file** after completing—or pausing mid-way through—any phase.

---

## 1. Mandatory Agent Operating Rules

1. **Incremental Phased Execution:** Follow Phases 1–6 in order. Do not skip verification gates.
2. **Legacy CLI Preservation & Isolation:**
   - Keep the existing single-user CLI (`app/main.py`, `app/config/*.yaml`, `app/storage/*`, `app/integrations/google_*`, `app/resume/latex_*`) intact and passing existing tests.
   - **Strict boundary:** The multi-user web platform (`app/core/*`, `app/db/*`, `app/api/v1/*`, `app/services/*`, `app/connectors/*`, `app/ai/*`, `frontend/`) must **never** read `app/config/profile.yaml`, `app/config/preferences.yaml`, or `templates/Original_Resume.tex`.
3. **Human-in-the-Loop & Security Non-Negotiables:**
   - Never auto-submit job applications.
   - Never fabricate job listings, API availability, compensation, or resume claims.
   - Tailored resumes must use the candidate's uploaded resume + DB profile as source of truth and remain `pending_review` until explicit candidate approval.
   - Enforce strict `user_id` isolation across all user-owned DB tables and disk paths (`data/uploads/{user_id}/`, `data/tailored/{user_id}/`).
   - Never commit or push to Git autonomously (`git commit` / `git push` are user-controlled at phase checkpoints).
4. **Mandatory `AGENTS.md` Update Rule (End of Every Phase or Mid-Phase Pause):**
   Before ending a phase or handing off work, the active agent **must** update:
   - The **Phase Checklist & Status** in Section 3 (files created/edited, exact test commands run, pass/fail counts, known limitations).
   - The **Active Handoff Message for Next Agent** in Section 2 with exact resume instructions in case tokens/context run out mid-phase.

---

## 2. Active Handoff Message for Next Agent

> **Update this block whenever a phase completes, a checkpoint pauses, or you are stopping mid-phase.**

```markdown
### HANDOFF SNAPSHOT
- **Last Updated:** 2026-12-19 19:48 IST
- **Current Phase:** Phase 6 (M6) complete; requested OAuth and India-first onboarding follow-up complete
- **Overall Status:** Phases 1–6 and requested follow-up verified (`48 passed, 1 deselected`); frontend production build passes; no Git commit or push performed.

#### What Was Completed
- **Phase 1 (M1):** `docs/*`, `.env.example`, `requirements.txt`, `requirements-ml.txt`, `app/core/*`, `app/db/*` (21 tables), `app/schemas/{auth,onboarding,profile}.py`, `app/services/{auth,onboarding,profile}_service.py`, `app/api/v1/{deps,auth,onboarding,profile}.py`, `tests/test_auth_and_isolation.py` + `tests/test_onboarding_and_profile.py` -> **9/9 passed**.
- **Phase 2 (M2 — Modular Discovery):** `app/connectors/{base,remotive,himalayas,greenhouse,lever,ashby,rss_feeds,key_gated_stubs,registry}.py`, `app/schemas/discovery.py`, `app/services/{job_normalizer,discovery_service}.py`, `app/api/v1/discovery.py`, `tests/test_connectors_and_discovery.py` -> **7/7 passed**.
- **Phase 3 (M3 — Hybrid AI Matching):** `app/ai/{embeddings,llm_gateway}.py`, `app/schemas/matching.py`, `app/services/{eligibility,matching}_service.py`, `app/api/v1/matching.py`, `tests/test_hybrid_matching.py` -> **4/4 passed**.
- **Phase 4 (M4 — Feed, Dashboard, Applications & FastAPI Entrypoint):** `app/schemas/{jobs,applications}.py`, `app/services/{job_feed_service,application_service}.py`, `app/api/v1/{jobs,dashboard,applications,router}.py`, `app/web.py`, `tests/test_feed_and_applications.py` -> **5/5 passed**.
- **Phase 5 (M5 — Resume Intelligence, BYOK Keys, Notifications & Scheduler):** `app/schemas/{resumes,notifications}.py`, `app/services/{resume_parser_service,resume_tailor_service,resume_export_service,api_key_service,notification_service,scheduler_service}.py`, `app/api/v1/{resumes,settings,notifications}.py`, `tests/test_resume_intelligence.py` (**3/3 passed**) & `tests/test_notifications_and_scheduler.py` (**2/2 passed**).
- **Phase 6 (M6 — Frontend, Containerization & Final Verification):** `frontend/` App Router UI, `Dockerfile`, `docker-compose.yml`, `.dockerignore`, and `tests/test_security_and_e2e.py` implemented and verified.
- **Frontend Redesign:** Applied the downloaded `frontend-design` skill direction across auth, dashboard, opportunities, applications, resumes, notifications, profile, settings, and onboarding.
- **OAuth & India-first Onboarding Follow-up:** Signed, provider-bound OAuth state and cookie validation; callback handoff to `/auth/callback`; user-facing provider errors; working-professional-only experience inputs; no Unemployed/Job seeker choice; selectable listing-backed country/city suggestions with India tech hubs; INR defaults and currency select; consent-gated resume upload with editable extracted skills/education; searchable NIRF 2024 + JoSAA 2026 institution snapshot with manual entry; Portfolio URL removed from onboarding. Updated `app/api/v1/{auth,onboarding}.py`, `app/core/{config,constants}.py`, `app/db/models.py`, `app/schemas/onboarding.py`, `app/services/{auth,onboarding}_service.py`, `frontend/app/{auth/callback,login,onboarding}/page.tsx`, `frontend/public/data/institutions.json`, `app/data/india_tech_cities.json`, and focused tests.
- **Checkpoint Docs & Combined Verification:**
  - Updated `docs/ROADMAP.md`, `README.md`, and `AGENTS.md` for Phases 1–5 completion.
  - Combined Wave 3 suite (`.\.venv\Scripts\python.exe -m pytest tests/test_feed_and_applications.py tests/test_resume_intelligence.py tests/test_notifications_and_scheduler.py -v`): **10/10 passed**.
  - Current focused OAuth/onboarding suite (`.\.venv\Scripts\python.exe -m pytest tests\test_auth_and_isolation.py tests\test_onboarding_and_profile.py -v`): **10/10 passed**.
  - Current full suite (`.\.venv\Scripts\python.exe -m pytest tests\ -k "not test_real_latex_compilation_and_pdf_validation" -v`): **48 passed, 1 deselected**.
  - Current frontend build (`Set-Location frontend; npm run build`): **passed**, including static prerender of `/auth/callback`.

#### Exact Next Steps for Next Agent
- OAuth endpoints are ready for configuration, but Google/GitHub credentials are not present in the local environment; add provider client IDs/secrets and register the documented localhost callback URLs to test a real provider login.
- Frontend and API were responding at `http://localhost:3000/login` and `http://localhost:8000/health` during the latest check. Keep hostnames consistent (`localhost`, not `127.0.0.1`) for OAuth cookies.
- Before a GitHub checkpoint, let the user review the final worktree.
- Optional follow-up work: Docker image builds, real OAuth credentials, real SMTP configuration, and official job-API credentials.
- Do not commit or push autonomously.

#### Known Environment Quirks & Constraints
- Legacy test `tests/test_resume_pipeline.py::test_real_latex_compilation_and_pdf_validation` remains excluded from the full suite; prior runs on Windows reported MiKTeX registry access errors.
- Workspace-wide `npm run lint` still reports unrelated existing violations in other frontend routes; targeted ESLint for the changed onboarding and auth pages passes.
- Default embeddings/RAG run offline at `$0/month` (`EMBEDDING_BACKEND=auto` with local `sentence-transformers/all-MiniLM-L6-v2` and deterministic `numpy` TF-IDF fallback; `requirements-ml.txt` is optional). External LLM tailoring is strictly opt-in via user-supplied API key (`user_api_keys`, Fernet-encrypted).
- Key-gated (`Adzuna`, `JSearch`, `USAJobs`) and ToS-restricted boards (`LinkedIn`, `Glassdoor`, `Indeed`, `Internshala`, `Wellfound`, `Naukri`) remain disabled unless official API keys are configured.
```

---

## 3. Detailed Phase-by-Phase Work Breakdown

### Phase 1 (M1): Repository Inspection, Architecture, Auth, 15Q Onboarding & Profile DB
- **Status:** `[x] COMPLETE`
- **Scope & Deliverables:**
  - Inspect legacy repository, preserve CLI compatibility, and document architecture (`docs/ARCHITECTURE.md`, `docs/DATABASE_SCHEMA.md`, `docs/ROADMAP.md`, `docs/API_COST_ANALYSIS.md`, `docs/JOB_SOURCE_ASSESSMENT.md`).
  - Merged dependencies (`requirements.txt`, optional `requirements-ml.txt`) and documented environment template (`.env.example`).
  - Core utilities (`app/core/`): `WebSettings`, canonical R3/R5/R6 constants, Argon2id + HS256 JWT (`jti` revocation) + Fernet encryption + SSRF/upload validation, secret-redacting logger, sliding-window rate limiter.
  - Database (`app/db/`): 21 SQLAlchemy 2.x tables covering Users, OnboardingResponses, CandidateProfiles, Skills, CandidateSkills, Education, Experience, Preferences, Companies, JobSources, JobListings, JobSkills, MatchResults, SavedJobs, Applications, UploadedResumes, TailoredResumes, UserApiKeys, Notifications, NotificationPreferences, RevokedTokens.
  - API & Services: Registration, login, logout, optional OAuth2 (`501 OAUTH_NOT_CONFIGURED` when unconfigured), account deletion (DB cascade + disk purge), 15-question onboarding (partial saves, conditional Q2/Q5/Q12, primary/secondary domain extraction, `onboarding_completed` gate), editable profile CRUD.
- **Verification Gate:** `tests/test_auth_and_isolation.py`, `tests/test_onboarding_and_profile.py` (9/9 passing), plus non-LaTeX legacy tests (12/12 passing).
- **Known Limitations:** OAuth requires provider client ID/secret in `.env` to activate; otherwise cleanly returns `501`.

---

### Phase 2 (M2): Modular Job Discovery Engine
- **Status:** `[x] COMPLETE`
- **Scope & Deliverables:**
  - `app/connectors/base.py`: `BaseConnector` respecting `robots.txt`, rate limits, retries, timeouts, and `MockTransport` support for deterministic testing.
  - Free public/unauthenticated connectors: `app/connectors/remotive.py`, `himalayas.py`, `greenhouse.py`, `lever.py`, `ashby.py`, `rss_feeds.py`.
  - Key-gated pluggable stubs: `app/connectors/key_gated_stubs.py` (disabled unless API keys are configured, never fabricating data) + `app/connectors/registry.py`.
  - `app/services/job_normalizer.py`: Standard job schema normalization (unknown fields marked `"Unavailable"` / `None`), multi-currency normalization, 16-domain classification, fraud screening.
  - `app/services/discovery_service.py`: Candidate-query search, SSRF-safe URL liveness verification, stale listing refresh & expiry detection, cross-source deduplication (preferring official ATS sources), fault isolation so one failing connector never breaks discovery.
  - `app/schemas/discovery.py` & `app/api/v1/discovery.py`: `POST /api/v1/discovery/run`, `GET /api/v1/discovery/sources`.
  - Docs updated: `docs/ROADMAP.md` and `README.md`.
- **Verification Gate:**
  - `.\.venv\Scripts\python.exe -m pytest tests/test_connectors_and_discovery.py -v` -> **7/7 passed**.
  - Combined suite: `.\.venv\Scripts\python.exe -m pytest tests/ -k "not test_real_latex_compilation_and_pdf_validation" -v` -> **34 passed, 1 deselected**.
- **Known Limitations:** Key-gated aggregators (`Adzuna`, `JSearch`, `USAJobs`) and ToS-restricted boards (`LinkedIn`, `Glassdoor`, `Indeed`, `Internshala`, `Wellfound`, `Naukri`) remain disabled without official API keys.
- **Phase-End Update Checklist:**
  - [x] Confirm `tests/test_connectors_and_discovery.py` passes (`7/7`).
  - [x] Update `README.md`, `docs/ROADMAP.md`, and `.env.example` with discovery env vars/limitations.
  - [x] Update Section 2 Handoff Snapshot before starting Phase 4.

---

### Phase 3 (M3): Hybrid AI Matching Engine & Embeddings Abstraction
- **Status:** `[x] COMPLETE`
- **Scope & Deliverables:**
  - `app/ai/embeddings.py`: `EMBEDDING_BACKEND=auto|hf|tfidf` — local Hugging Face `all-MiniLM-L6-v2` with deterministic `numpy` TF-IDF + cosine similarity offline fallback.
  - `app/ai/llm_gateway.py`: Local RAG + optional user-supplied API key gateway (Gemini / OpenAI / Anthropic) with PII minimization before external calls.
  - `app/services/eligibility_service.py`: Deterministic hard eligibility rules (location restrictions, work authorization, mandatory qualifications, mandatory experience, other explicit rules) surfaced independently of weighted score.
  - `app/services/matching_service.py`: Exact 100% weights (Technical skills 25%, Domain relevance 20%, Experience & eligibility 15%, Location & work mode 15%, Compensation 10%, Education 5%, Availability & duration 5%, Organization preferences 5%), bands (85–100 Excellent, 75–84 Strong, 55–74 Stretch, <55 Low relevance), and all 8 required explanation fields (overall score, why matched, matching skills, missing skills, eligibility assessment, fresher suitability, potential concerns, recommended preparation). Does not reject roles solely for missing preferred skills.
  - `app/schemas/matching.py`, `app/api/v1/matching.py`, and `tests/test_hybrid_matching.py`.
  - Docs updated: `docs/ROADMAP.md` and `README.md`.
- **Verification Gate:**
  - `.\.venv\Scripts\python.exe -m pytest tests/test_hybrid_matching.py -v` -> **4/4 passed**.
  - Combined suite: `.\.venv\Scripts\python.exe -m pytest tests/ -k "not test_real_latex_compilation_and_pdf_validation" -v` -> **34 passed, 1 deselected**.
- **Known Limitations:** Heavy ML packages (`requirements-ml.txt`) are optional and not installed by default (falls back deterministically to `numpy` TF-IDF offline); Phases 4–6 (Feed/App tracking, Resume Intelligence, Notifications, Frontend) are not yet built; legacy Windows MiKTeX test fails under sandbox registry permissions.
- **Phase-End Update Checklist:**
  - [x] Confirm `tests/test_hybrid_matching.py` passes (`4/4`).
  - [x] Verify hard-eligibility failure is never hidden by high weighted score.
  - [x] Update Section 2 Handoff Snapshot before starting Phase 4.

---

### Phase 4 (M4): Dashboard, Job Feed, Saved Jobs, Application Tracking & FastAPI Entrypoint
- **Status:** `[x] COMPLETE`
- **Scope & Deliverables:**
  - `app/schemas/jobs.py` & `app/schemas/applications.py`.
  - `app/services/job_feed_service.py`: Dashboard summary counts (`total_relevant`, `excellent`, `strong`, `stretch`, `ineligible_count`, `newly_discovered`, `upcoming_deadlines`, `saved_count`, `applied_count`, `unread_notifications`), multi-facet filters (opportunity type, domain, location, work mode, compensation, experience, match score, band, company type, verified/eligible/dismissed, search), portable `NULLS LAST` sorting across SQLite & PostgreSQL (`highest_match`, `latest_posted`, `closest_deadline`, `highest_compensation`), lazy-ensure matching, save/dismiss state.
  - `app/services/application_service.py`: `saved_jobs` and `applications` sync, all 8 statuses (`Saved`, `Interested`, `Applied`, `Assessment`, `Interview`, `Offer`, `Rejected`, `Withdrawn`), manual notes & status updates, approved-tailored-resume attachment gate, strict prohibition on auto-submission.
  - `app/api/v1/jobs.py`, `app/api/v1/dashboard.py`, `app/api/v1/applications.py`, `app/api/v1/router.py`, and `app/web.py` (FastAPI app, CORS, lifespan DB init + scheduler hooks, `/health`).
  - `tests/test_feed_and_applications.py` & checkpoint updates in `docs/ROADMAP.md` and `README.md`.
- **Verification Gate:**
  - `.\.venv\Scripts\python.exe -m pytest tests/test_feed_and_applications.py -v` -> **5/5 passed**.
  - Combined Wave 3: `.\.venv\Scripts\python.exe -m pytest tests/test_feed_and_applications.py tests/test_resume_intelligence.py tests/test_notifications_and_scheduler.py -v` -> **10/10 passed**.
  - Combined suite: `.\.venv\Scripts\python.exe -m pytest tests/ -k "not test_real_latex_compilation_and_pdf_validation" -v` -> **44 passed, 1 deselected**.
- **Known Limitations:** Next.js frontend UI, Dockerfiles, and live-website E2E tests are scheduled for Phase 6 (M6); legacy Windows MiKTeX test fails under sandbox registry permissions.
- **Phase-End Update Checklist:**
  - [x] Confirm all M4 tests pass (`5/5`).
  - [x] Update `README.md` with API startup command (`uvicorn app.web:app`) and Phase 4 endpoints/limitations.
  - [x] Update Section 2 Handoff Snapshot before starting Phase 6.

---

### Phase 5 (M5): Resume Intelligence, User API Keys, Notifications & Scheduler
- **Status:** `[x] COMPLETE`
- **Scope & Deliverables:**
  - `app/schemas/resumes.py` & `app/schemas/notifications.py`.
  - `app/services/resume_parser_service.py`: PDF (`pymupdf`) and DOCX (`python-docx`) upload with `consent_accepted=true` gate, magic-byte & zip-bomb validation, extraction of education, skills, experience, projects, certifications, achievements, and comparison diff against candidate profile.
  - `app/services/resume_tailor_service.py`: Local Hugging Face embeddings + RAG tailoring by default (with deterministic TF-IDF/template fallback); optional toggle accepting a user-supplied LLM API key with PII stripping; anti-fabrication verifier guaranteeing no invented experience/skills/achievements; mandatory `pending_review` -> candidate review & explicit approval before use.
  - `app/services/resume_export_service.py`: `reportlab` PDF and `python-docx` DOCX export for approved tailored resumes (`403` until approved).
  - `app/services/api_key_service.py`: Per-user Fernet-encrypted storage of optional user-supplied LLM API keys (`user_api_keys`), masked display (`key_hint`), instant deletion, zero cross-user visibility.
  - `app/services/notification_service.py` & `app/services/scheduler_service.py`: Configurable frequencies (`daily_discovery`, `weekly_summary`, `high_match`, `deadline_reminder`, `application_followup`), deterministic `dedup_key` deduplication, in-app notification center + optional SMTP hooks, `APScheduler` (`SCHEDULER_ENABLED`), and expired `revoked_tokens` pruning.
  - `app/api/v1/resumes.py`, `app/api/v1/settings.py`, `app/api/v1/notifications.py`, `tests/test_resume_intelligence.py`, and `tests/test_notifications_and_scheduler.py`.
- **Verification Gate:**
  - `.\.venv\Scripts\python.exe -m pytest tests/test_resume_intelligence.py tests/test_notifications_and_scheduler.py -v` -> **5/5 passed** (`3/3` resume intelligence + `2/2` notifications/scheduler).
  - Combined suite: `.\.venv\Scripts\python.exe -m pytest tests/ -k "not test_real_latex_compilation_and_pdf_validation" -v` -> **44 passed, 1 deselected**.
- **Known Limitations:** Heavy ML packages (`requirements-ml.txt`) are optional (falls back deterministically to `numpy` TF-IDF offline); SMTP email delivery requires configuring `SMTP_*` env vars; Next.js frontend UI for resume review/notifications is scheduled for Phase 6 (M6).
- **Phase-End Update Checklist:**
  - [x] Confirm M5 test suites pass (`5/5`).
  - [x] Document `EMBEDDING_BACKEND`, `SCHEDULER_ENABLED`, `SMTP_*`, `ENCRYPTION_KEY` in `.env.example` and `README.md`.
  - [x] Update Section 2 Handoff Snapshot before starting Phase 6.

---

### Phase 6 (M6): Next.js Frontend, Containerization, Security/E2E Verification & Final Docs
- **Status:** `[x] COMPLETE`
- **Scope & Deliverables:**
  - `frontend/` (Next.js App Router, TypeScript, Tailwind CSS):
    - Registration / login / optional OAuth UI + account settings & data deletion.
    - 15-question onboarding wizard (conditional Q2/Q5/Q12 fields, custom domains, skill proficiencies, partial save/skip) + editable profile page.
    - Dashboard overview (counts & deadlines), Job Feed (cards, 8 filters, 4 sort modes, actions: save, dismiss, mark applied, track status, notes, open original URL, request tailored resume), and full 8-part Match Breakdown drawer/view.
    - Resume Intelligence view (consent checkbox, PDF/DOCX upload, profile comparison diff, local HF+RAG default vs optional BYOK LLM API key toggle, side-by-side tailored resume review & explicit approval, PDF/DOCX download).
    - Application Tracker across all 8 statuses.
    - In-App Notification Center & Notification Frequency Preferences.
  - Deployment: `Dockerfile` (backend + frontend or multi-service) and `docker-compose.yml` (FastAPI + Next.js + PostgreSQL + optional Redis).
  - Security Audit & E2E Tests: `tests/test_security_and_e2e.py` verifying cross-user isolation, rate limits, upload validation, account deletion, and full running-website E2E user journey.
  - Final `README.md` update covering architecture, setup, local run, Docker run, env vars, test commands, and known limitations.
- **Post-M6 User Follow-up:** OAuth state/callback hardening and frontend callback handoff; India-first onboarding defaults (India/INR), conditional working-professional experience fields, searchable country/city suggestions, consent-gated editable resume autofill for skills and education, NIRF/JoSAA institute search with manual entry, removal of Portfolio URL, and user-facing OAuth errors. Updated README setup guidance and this handoff. Current tests: `.\.venv\Scripts\python.exe -m pytest tests\test_auth_and_isolation.py tests\test_onboarding_and_profile.py -v` -> **10 passed**; full non-LaTeX suite -> **48 passed, 1 deselected**; `Set-Location frontend; npm run build` -> **passed**.
- **Verification Gate:** `tests/test_security_and_e2e.py` passed `3/3`; live FastAPI `/health` and Next.js `/login` routes returned successfully on ports 8000 and 3000. Real Google/GitHub login still requires provider credentials and matching callback configuration.
- **Phase-End Update Checklist:**
  - [x] Mark Phase 6 `[x] COMPLETE` and record final test/build results in Section 2 & Section 3.
