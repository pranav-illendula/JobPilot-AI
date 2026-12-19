# AI CAREER MATCH — External API & Cost Analysis (`docs/API_COST_ANALYSIS.md`)

## 1. Zero-Cost ($0/month) Default Architecture
AI CAREER MATCH is designed so an individual developer or small deployment can run **100% free of paid API subscriptions**:

| Layer | Default Free Solution | Paid / Managed Alternative | Monthly Cost (Default) | Trade-offs & Notes |
|---|---|---|---|---|
| **Database** | SQLite (`sqlite:///./data/aicm.db` in WAL mode) or self-hosted PostgreSQL | Managed PostgreSQL (RDS / Supabase / Neon) | **$0** | SQLite handles single-node multi-user workloads cleanly; switch `DATABASE_URL` to `postgresql+psycopg://...` for multi-worker horizontal scaling. |
| **Embeddings & Semantic Matching** | Local Hugging Face (`sentence-transformers/all-MiniLM-L6-v2`) with deterministic `numpy` TF-IDF fallback | OpenAI `text-embedding-3-small` ($0.02 / 1M tokens) or Cohere Embed | **$0** | Local `all-MiniLM-L6-v2` (~90 MB) runs on CPU with zero API cost; TF-IDF fallback guarantees deterministic operation offline without `torch`. |
| **Resume Tailoring (RAG)** | Local chunked retrieval + deterministic factual tailoring / optional local HF seq2seq model | User-supplied LLM API key (Gemini / OpenAI / Anthropic) | **$0** | Users can optionally paste their own API key in Settings; platform pays $0 for LLM inference. |
| **Job Discovery** | Public unauthenticated JSON/ATS/RSS feeds (`Remotive`, `Himalayas`, `Greenhouse`, `Lever`, `Ashby`, public RSS) | Adzuna, JSearch (RapidAPI), SerpAPI | **$0** | Public ATS/remote boards are completely free and legal to query; key-gated aggregators remain disabled unless keys are configured. |
| **Caching** | In-memory TTL cache fallback | Redis (`REDIS_URL`) | **$0** | Redis is optional and free when self-hosted via Docker. |
| **Notifications** | In-app notification center (DB-backed) + optional user SMTP | SendGrid / Postmark / SES | **$0** | In-app center requires no external email provider; standard SMTP works with any existing mailbox. |

---

## 2. Optional User-Supplied LLM API Comparison
When a user enables the optional external LLM tailoring toggle with their own API key:

| Provider | Typical Model | Pricing (Reference Estimate) | Free Tier Availability | Rate / Quota Notes |
|---|---|---|---|---|
| **Google Gemini** | `gemini-2.5-flash` | Low per-1M token cost on paid tier | Yes (Google AI Studio free tier with RPM/RPD caps) | Rate-limited per project; ideal for personal optional key. |
| **OpenAI** | `gpt-4o-mini` | Usage-based prepaid credits | No free API tier | Requires billing setup by the user. |
| **Anthropic** | `claude-3-5-haiku` / `sonnet` | Usage-based prepaid credits | No free API tier | Requires billing setup by the user. |

---

## 3. Optional Key-Gated Job Aggregators (Disabled by Default)
- **Adzuna API:** Free developer tier with strict monthly/daily call caps; requires `ADZUNA_APP_ID` and `ADZUNA_APP_KEY`.
- **JSearch (RapidAPI):** Freemium tier (~200–500 requests/month free, paid plans $10–$50+/mo); requires `JSEARCH_API_KEY`.
- **USAJobs API:** Free US federal job API requiring registration (`USAJOBS_API_KEY` + `USAJOBS_USER_AGENT`), restricted to US federal opportunities.

---

## 4. Token, Rate-Limit & PII Minimization Controls
1. **Strict PII Stripping:** Before any external LLM API call, `candidate_profiles` identity fields and header contact lines (email, phone, street address, personal URLs) are stripped from resume text.
2. **Bounded Prompt Context:** Only top-K retrieved resume chunks (via local embeddings/TF-IDF) and sanitized JD excerpts (`sanitize_untrusted_text`) are sent to external LLMs, minimizing token usage and cost.
3. **API Key Protection:** User keys are encrypted at rest with Fernet (`ENCRYPTION_KEY`), decrypted only in memory during the request, never logged (redacted by `app/core/logging.py`), and masked (`key_hint`) in all API responses.
4. **Connector Rate Limits & Bounds:** `CONNECTOR_RATE_LIMIT_SECONDS` (default `0.5s`), `MAX_JOBS_PER_CONNECTOR` (`25`), and `MAX_VERIFY_URLS_PER_RUN` (`50`) prevent excessive outbound traffic.
