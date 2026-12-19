# AI CAREER MATCH — Legal & Technical Job Source Assessment (`docs/JOB_SOURCE_ASSESSMENT.md`)

This assessment documents the legal (`robots.txt`, Terms of Service, authentication gates) and technical (structured API vs RSS vs anti-bot HTML, freshness, rate limits) posture of each job source referenced in R3 Q14 and R4.

> **Policy:** AI CAREER MATCH prefers official public APIs, ATS feeds, and authorized RSS feeds. It **never** bypasses login walls, CAPTCHAs, or `robots.txt` disallowances, and never fabricates listings for restricted sources.

---

## 1. Out-of-the-Box Free Public Sources (Enabled by Default)

| Source | Access Mechanism | Auth / Key | Legal & `robots.txt` Posture | Technical Reliability & Notes |
|---|---|---|---|---|
| **Greenhouse Boards** | `https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true` | None | Official public job-board JSON API exposed by companies for career embeds. | High reliability, structured title/location/HTML content, official apply URLs. |
| **Lever Postings** | `https://api.lever.co/v0/postings/{slug}?mode=json` | None | Official public postings JSON API. | High reliability, structured workplaceType (`remote`/`hybrid`/`onsite`), categories, and `applyUrl`. |
| **Ashby Boards** | `https://api.ashbyhq.com/posting-api/job-board/{slug}` | None | Official public job-board posting JSON API. | High reliability, structured `isRemote`, `publishedAt`, `jobUrl`, `applyUrl`. |
| **Remotive** | `https://remotive.com/api/remote-jobs` | None | Public remote jobs API (respect attribution & rate limits). | Structured JSON with `candidate_required_location`, `job_type`, `salary`, `publication_date`. |
| **Himalayas** | `https://himalayas.app/jobs/api` | None | Public remote jobs JSON API. | Structured `locationRestrictions`, `companyName`, `applicationLink`. |
| **Public RSS / Atom Feeds** | Configurable RSS/Atom URLs | None | Standard syndication feeds published explicitly for automated consumption. | Parsed via `feedparser`; `robots.txt` checked before fetch; metadata varies by publisher (unknown fields marked `"Unavailable"`). |

---

## 2. Key-Gated Aggregators (Pluggable Stubs, Inactive Without Keys)

| Source | Mechanism | Key Required | Notes |
|---|---|---|---|
| **Adzuna** | REST JSON API | `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` | Official partner/developer API covering US, UK, IN, EU, AU, CA. Inactive unless configured. |
| **JSearch (RapidAPI)** | REST JSON API | `JSEARCH_API_KEY` | Commercial aggregator API (quota-limited free tier). Inactive unless configured. |
| **USAJobs** | REST JSON API | `USAJOBS_API_KEY`, `USAJOBS_USER_AGENT` | Official US federal job API. Inactive unless configured. |

---

## 3. ToS-Sensitive / Auth-Walled / Anti-Bot Platforms (Restricted in Web Platform)

| Platform (R3 Q14 Option) | Legal / ToS & Technical Constraints | Platform Handling Strategy |
|---|---|---|
| **LinkedIn** | LinkedIn User Agreement prohibits automated scraping; public guest endpoints frequently return HTTP `999`/`429` or auth walls. | Retained in Q14 as a candidate preference label and manual external search link; **not** automatically scraped in the web discovery runner without an authorized partner API. |
| **Glassdoor** | Cloudflare protection + Terms of Service prohibit unauthorized scraping; requires account login for full views. | Included in `Q14_JOB_SOURCES`; no unauthorized scraper shipped. |
| **Indeed** | Public RSS feeds are frequently rate-limited (`403`/Cloudflare) or deprecated in many regions; Partner/Publisher APIs require approval. | Configurable via RSS connector with graceful 403 isolation; never bypasses anti-bot protections. |
| **Internshala / Naukri / Wellfound** | Dynamic JS rendering, Cloudflare/WAF protections, login walls, and ToS restrictions against automated scraping. | Supported in Q14 preference tracking & manual discovery links; legacy CLI adapters are **not** relied upon for automated web production scraping. |
| **Government & University/Research Portals** | Heterogeneous HTML pages; `robots.txt` varies by institution. | Supported via explicit configurable RSS/public feed URLs or opt-in official portal connectors that strictly obey `robots.txt`. |

---

## 4. Verification, Deduplication & Expiry Controls
1. **SSRF Guard:** Every listing URL is checked by `is_safe_http_url()` before any HTTP verification request.
2. **Official Source Priority:** Cross-source deduplication retains ATS/official company boards (`greenhouse`, `lever`, `ashby`) as primary records while keeping aggregator URLs in `alternative_urls_json`.
3. **Freshness & Expiry:** Active listings older than `STALE_LISTING_HOURS` (default `24h`) or past `application_deadline` are re-verified (bounded by `MAX_VERIFY_URLS_PER_RUN`) and transitioned to `Expired` / `Closed` on HTTP `404`/`410` or explicit closed indicators.
