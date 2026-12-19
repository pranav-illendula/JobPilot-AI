# AI CAREER MATCH — System Architecture (`docs/ARCHITECTURE.md`)

## 1. Overview & Vision
**AI CAREER MATCH** is a multi-user, privacy-preserving AI job and internship discovery, hybrid matching, resume intelligence, and application tracking platform serving software engineering and technology candidates globally (students, freshers, recent graduates, experienced professionals, career switchers, part-time, and freelance talent).

> **Human-in-the-Loop Guarantee:** AI CAREER MATCH never auto-submits applications, never bypasses CAPTCHAs/authentication walls, and never fabricates resume claims or job data. Tailored resumes always require explicit candidate review and approval prior to export or attachment.

---

## 2. High-Level Architecture

```text
+-------------------------------------------------------------------------+
|                    Next.js App Router Frontend (TypeScript)              |
|  Auth/OAuth | 15Q Onboarding | Dashboard & Feed | Match Breakdown       |
|  Profile    | Resume Upload/Compare/Tailor/Approve | Apps | Notifs/Keys |
+------------------------------------+------------------------------------+
                                     | HTTPS / JSON (Authorization: Bearer JWT)
                                     v
+-------------------------------------------------------------------------+
|                        FastAPI Backend (app/web.py)                      |
|  CORS Middleware  |  Sliding-Window Rate Limiter  |  Redacting Logger   |
|  Auth & Deps (get_current_user, require_onboarded)                      |
+-------+-------------------------+-------------------------+-------------+
        |                         |                         |
        v                         v                         v
+---------------+       +------------------+      +-----------------------+
| Core Services |       | Discovery Engine |      | Hybrid AI & Resume    |
| - Auth/OAuth  |       | - Remotive       |      | - Local HF Embeddings |
| - 15Q Onboard |       | - Himalayas      |      |   (all-MiniLM-L6-v2)  |
| - Profile     |       | - Greenhouse/ATS |      | - TF-IDF/numpy fallback|
| - Applications|       | - Lever / Ashby  |      | - RAG Tailor + Verify |
| - Notifs/SMTP |       | - Public RSS     |      | - Optional User Key   |
+-------+-------+       | - Key-gated stub |      |   LLM Gateway (PII-   |
        |               | - SourceVerifier |      |   minimized, Fernet)  |
        |               +--------+---------+      +-----------+-----------+
        |                        |                            |
        +------------------------+----------------------------+
                                 |
                                 v
+-------------------------------------------------------------------------+
|              SQLAlchemy 2.x Relational Persistence Layer                 |
|     SQLite (WAL + FK + busy_timeout)  |  PostgreSQL (psycopg v3)         |
|  21 Multi-User Tables (Strict user_id Isolation & Cascade Deletion)     |
+-------------------------------------------------------------------------+
```

---

## 3. Component Boundaries & Legacy Compatibility

### 3.1 Existing Legacy CLI Preservation
The repository originally housed a single-user CLI internship agent (`app/main.py`, `app/config/profile.yaml`, `app/config/preferences.yaml`, `app/storage/database.py`, `app/integrations/google_*`, `app/resume/latex_*`).
- The legacy CLI remains intact for existing CLI workflows and regression tests.
- **Strict Boundary:** The multi-user web platform (`app/core/*`, `app/db/*`, `app/api/v1/*`, `app/services/*`, `app/connectors/*`, `app/ai/*`) **never** reads `profile.yaml`, `preferences.yaml`, or `templates/Original_Resume.tex`.

### 3.2 Reusable Foundations Adopted into Web Platform
- **Security & Validation (`app/core/security.py`):** Builds on `app/security/validation.py` (`is_safe_http_url`, `sanitize_untrusted_text`) with Argon2id password hashing (`argon2-cffi`), HS256 JWT (`PyJWT`) with `jti` revocation, Fernet encryption for user-supplied API keys (`cryptography`), hardened SSRF IP/hostname filtering, and PDF/DOCX magic-byte + corrupt/zip-bomb upload validation.
- **Logging (`app/core/logging.py`):** Builds on `app/utils/logging.py` with redaction filters covering `sk-*`, `hf_*`, `gsk_*`, `AIza*`, `ya29.*`, `ghp_*`, Bearer tokens, and secret key-value pairs.
- **Discovery & Extraction (`app/connectors/*`, `app/services/job_normalizer.py`):** Refactors `app/discovery/*`, `app/extraction/fraud_filter.py`, `app/extraction/source_verifier.py`, and `app/utils/deduplication.py` into fault-isolated, multi-domain, multi-currency connectors.

---

## 4. Security & Multi-User Isolation Model (R2)
1. **Authentication:**
   - Passwords hashed with Argon2id (`PasswordHasher`). Minimum 8 characters enforced.
   - Optional OAuth2 login (`GET /api/v1/auth/oauth/{provider}/login|callback`) returns `501 OAUTH_NOT_CONFIGURED` unless provider credentials are configured; OAuth users have `password_hash = NULL`.
   - Stateless JWTs (`Authorization: Bearer <token>`) include `sub`, `jti`, and `exp`.
   - Logout inserts `jti` into `revoked_tokens`. `get_current_user` verifies signature, expiry, non-revocation, user existence, and `is_active`.
2. **Data Isolation:**
   - Every user-owned table (`onboarding_responses`, `candidate_profiles`, `candidate_skills`, `education`, `experience`, `preferences`, `match_results`, `saved_jobs`, `applications`, `uploaded_resumes`, `tailored_resumes`, `user_api_keys`, `notifications`, `notification_preferences`) is scoped by `user_id` with `ON DELETE CASCADE`.
   - All API endpoints bind queries to `current_user.id`; cross-user access returns `403` or `404`.
3. **Onboarding Gate (`require_onboarded`):**
   - Discovery, matching, job feed, dashboard, applications, and resume tailoring endpoints require `current_user.onboarding_completed == True` (returning `403 ONBOARDING_REQUIRED` otherwise).
4. **Upload Consent & File Safety:**
   - `consent_accepted=true` is enforced before reading/storing uploaded bytes.
   - Files are stored strictly under `data/uploads/{user_id}/{uuid}.{ext}` with sanitized filenames, magic-byte validation (`%PDF-` or `PK\x03\x04` + `[Content_Types].xml`), corrupt/encrypted PDF rejection, and DOCX uncompressed-size zip-bomb bounds.
5. **Account Deletion:**
   - `DELETE /api/v1/auth/delete-account` verifies password (or `confirm_phrase="DELETE"` for passwordless OAuth accounts), commits DB cascade deletion first, and purges `data/uploads/{user_id}` and `data/tailored/{user_id}` on disk.
6. **Rate Limiting & SSRF:**
   - Thread-safe sliding-window rate limiter (`20/min` auth, `120/min` API) returning `429 Retry-After`; ignores spoofed `X-Forwarded-For` unless `TRUST_PROXY_HEADERS=true`.
   - `is_safe_http_url` blocks non-HTTP(S) schemes, credentials in URLs, `.local`/`.internal`, loopback, RFC1918 (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`), link-local (`169.254.0.0/16`), and IPv6 ULA/link-local/loopback ranges.

---

## 5. AI, Embeddings, Caching & Scheduling
- **Local-First Free Embeddings (`EMBEDDING_BACKEND=auto|hf|tfidf`):**
  - Default `auto` attempts local Hugging Face `sentence-transformers` (`all-MiniLM-L6-v2`) with offline fallback to deterministic `numpy` TF-IDF + cosine similarity so matching and RAG work at `$0/month` even offline.
- **RAG Resume Tailoring + Anti-Fabrication Gate:**
  - Retrieves relevant resume chunks against the target JD using local embeddings (or optional user-supplied LLM key decrypted only in-memory after PII removal).
  - Every tailored resume passes an automated truthfulness verifier against the uploaded resume and DB profile and stays `pending_review` until the candidate explicitly approves it.
- **Caching & Scheduler:**
  - Optional `REDIS_URL` cache with automatic in-memory TTL fallback.
  - `APScheduler` (`BackgroundScheduler`) gated by `SCHEDULER_ENABLED` prunes expired `revoked_tokens`, runs periodic stale-listing verification and discovery, recomputes matches, and creates deduplicated in-app notifications (plus optional SMTP hooks).
