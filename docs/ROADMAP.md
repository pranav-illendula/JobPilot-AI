# AI CAREER MATCH — Implementation Roadmap (`docs/ROADMAP.md`)

This roadmap follows the incremental 6-phase delivery plan (R1) with disjoint module boundaries and automated acceptance gates.

---

## Phase 1 (M1): Repository Inspection, Architecture, Auth, 15Q Onboarding & Profile DB — **COMPLETE**
- **Implemented Modules & Files:**
  - Technical docs: `docs/ARCHITECTURE.md`, `docs/DATABASE_SCHEMA.md`, `docs/ROADMAP.md`, `docs/API_COST_ANALYSIS.md`, `docs/JOB_SOURCE_ASSESSMENT.md`.
  - Dependencies & env template: `requirements.txt`, `requirements-ml.txt`, `.env.example`.
  - Core utilities: `app/core/{config,constants,security,logging,rate_limit}.py`.
  - Relational ORM (21 tables): `app/db/{base,session,models}.py` (`UTCDateTime`, SQLite WAL/FK/busy_timeout, PostgreSQL portability).
  - Auth, 15Q Onboarding & Profile: `app/schemas/{auth,onboarding,profile}.py`, `app/services/{auth,onboarding,profile}_service.py`, `app/api/v1/{deps,auth,onboarding,profile}.py`.
- **Verification Gate:** `tests/test_auth_and_isolation.py` (7/7 passed) and `tests/test_onboarding_and_profile.py` (2/2 passed) — **9/9 passed**.

---

## Phase 2 (M2): Modular Job Discovery Engine — **COMPLETE**
- **Implemented Modules & Files:**
  - Free public connectors & pluggable stubs: `app/connectors/{base,remotive,himalayas,greenhouse,lever,ashby,rss_feeds,key_gated_stubs,registry}.py` (`robots.txt` compliance, rate limiting, timeouts, `httpx.MockTransport` support, key-gated stubs disabled without API keys).
  - Normalization & verification: `app/services/job_normalizer.py` (marks unknown fields `"Unavailable"` / `None`, multi-currency normalization, 16-domain classification, fraud screening) and `app/services/discovery_service.py` (SSRF-guarded URL verification, stale listing refresh & expiry, cross-source deduplication preferring official ATS sources, fault isolation).
  - Schemas & API: `app/schemas/discovery.py`, `app/api/v1/discovery.py` (`POST /api/v1/discovery/run`, `GET /api/v1/discovery/sources`).
- **Verification Gate:** `tests/test_connectors_and_discovery.py` — **7/7 passed**.

---

## Phase 3 (M3): Hybrid AI Matching Engine & Embeddings Abstraction — **COMPLETE**
- **Implemented Modules & Files:**
  - AI & embeddings layer: `app/ai/embeddings.py` (`EMBEDDING_BACKEND=auto|hf|tfidf` with local Hugging Face `all-MiniLM-L6-v2` and deterministic `numpy` TF-IDF offline fallback) and `app/ai/llm_gateway.py` (local RAG + optional user-key Gemini/OpenAI/Anthropic gateway with PII minimization).
  - Eligibility & hybrid scoring: `app/services/eligibility_service.py` (independent hard eligibility rules never hidden by high weighted scores) and `app/services/matching_service.py` (exact 25/20/15/15/10/5/5/5 weights, 85–100 / 75–84 / 55–74 / <55 bands, 8 required explanation fields, non-blocking preferred skills, lazy-ensure helper).
  - Schemas & API: `app/schemas/matching.py`, `app/api/v1/matching.py` (`POST /api/v1/matching/recompute`, `GET /api/v1/matching/{job_id}`).
- **Verification Gate:** `tests/test_hybrid_matching.py` — **4/4 passed**.

---

## Phase 4 (M4): Dashboard, Job Feed, Saved Jobs, Application Tracking & FastAPI Entrypoint — **COMPLETE**
- **Implemented Modules & Files:**
  - Schemas: `app/schemas/{jobs,applications}.py`.
  - Services: `app/services/job_feed_service.py` (dashboard summary counts, multi-facet filters, portable `NULLS LAST` sorting across SQLite/PostgreSQL, lazy-ensure matching, save/dismiss state) and `app/services/application_service.py` (`saved_jobs`/`applications` sync, all 8 statuses, manual notes, approved-tailored-resume attachment gate, zero auto-submission).
  - API & Web Entrypoint: `app/api/v1/{jobs,dashboard,applications,router}.py` and `app/web.py` (`uvicorn app.web:app`, CORS, lifespan DB init + scheduler hooks, `/health`).
- **Verification Gate:** `tests/test_feed_and_applications.py` — **5/5 passed**.

---

## Phase 5 (M5): Resume Intelligence, User API Keys, Notifications & Scheduler — **COMPLETE**
- **Implemented Modules & Files:**
  - Schemas: `app/schemas/{resumes,notifications}.py`.
  - Resume Intelligence & BYOK Services: `app/services/{resume_parser_service,resume_tailor_service,resume_export_service,api_key_service}.py` (PDF/DOCX upload with `consent_accepted=true` gate, magic-byte & zip-bomb validation, profile comparison diff, local HF/TF-IDF RAG & optional BYOK external LLM tailoring with PII stripping, anti-fabrication verifier, mandatory `pending_review` -> explicit approval gate, `reportlab` PDF & `python-docx` export, Fernet-encrypted user API keys).
  - Notifications & Automation: `app/services/{notification_service,scheduler_service}.py` (configurable frequencies, deterministic `dedup_key` deduplication, in-app notification center, optional SMTP hooks, `APScheduler` `BackgroundScheduler` + expired `revoked_tokens` pruning).
  - API: `app/api/v1/{resumes,settings,notifications}.py`.
- **Verification Gate:** `tests/test_resume_intelligence.py` (**3/3 passed**) and `tests/test_notifications_and_scheduler.py` (**2/2 passed**) — **5/5 passed**.
- **Combined Phases 1–5 + Legacy Suite Status:** `.\.venv\Scripts\python.exe -m pytest tests/ -k "not test_real_latex_compilation_and_pdf_validation" -v` — **44 passed, 1 deselected**.

---

## Phase 6 (M6): Next.js Frontend, Containerization, Security/E2E Verification & Final Docs — **COMPLETE**
- **Deliverables:**
  - Responsive Next.js App Router (`TypeScript` + Tailwind CSS) frontend under `frontend/`, including auth, onboarding, profile, dashboard, job feed/detail, applications, resumes, notifications, preferences, and account settings.
  - FastAPI and Next.js Dockerfiles plus `docker-compose.yml` with PostgreSQL and optional Redis.
  - Security and live API journey verification in `tests/test_security_and_e2e.py` plus final setup documentation.
- **Verification Gate:** `npm run build` passed; `47 passed, 1 deselected` for the non-LaTeX suite; live FastAPI `/health` and Next.js `/login` routes were verified on ports 8000 and 3000.
- **Post-M6 onboarding/OAuth follow-up:** OAuth callback uses signed provider-bound state and hands sessions back to the frontend; onboarding now uses India/INR defaults, working-professional-only experience fields, listing-backed searchable locations, consent-gated resume autofill, and searchable NIRF 2024/JoSAA 2026 institutions with manual entry. Portfolio URL was removed from step 9. Verification: focused auth/onboarding tests **10 passed**, full non-LaTeX suite **48 passed, 1 deselected**, frontend production build **passed**. OAuth provider credentials remain operator-configured.
