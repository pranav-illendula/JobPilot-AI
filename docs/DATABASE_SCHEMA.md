# AI CAREER MATCH — Relational Database Schema (`docs/DATABASE_SCHEMA.md`)

## 1. Portability & Conventions
- **ORM:** SQLAlchemy 2.x (`app/db/base.py`, `app/db/session.py`, `app/db/models.py`).
- **Backends:** SQLite (`sqlite:///./data/aicm.db`) for local development/tests and PostgreSQL (`postgresql+psycopg://...`) for production.
- **Timezone Safety:** `UTCDateTime(TypeDecorator)` stores timezone-aware UTC `datetime` values and normalizes naive reads to UTC on both SQLite and PostgreSQL.
- **SQLite Pragmas:** `@event.listens_for(Engine, "connect")` sets `PRAGMA foreign_keys=ON; PRAGMA journal_mode=WAL; PRAGMA busy_timeout=5000;`.
- **JSON Defaults:** Python callables (`default=list`, `default=dict`) are used for portable JSON columns.

---

## 2. Entity-Relationship Overview

```text
users (1) ----< (N) revoked_tokens
  |
  +---- (1) onboarding_responses
  +---- (1) candidate_profiles
  +---- (1) preferences
  +---- (1) notification_preferences
  +----< (N) candidate_skills >---- (1) skills
  +----< (N) education
  +----< (N) experience
  +----< (N) user_api_keys
  +----< (N) uploaded_resumes ----< (N) tailored_resumes >---- (1) job_listings
  +----< (N) match_results >---------------------------------- (1) job_listings
  +----< (N) saved_jobs >------------------------------------- (1) job_listings
  +----< (N) applications >----------------------------------- (1) job_listings
  |            `---- (0..1) tailored_resumes (ON DELETE SET NULL)
  +----< (N) notifications >---- (0..1) job_listings (ON DELETE SET NULL)

companies (1) ----< (N) job_listings >---- (1) job_sources
                          |
                          +----< (N) job_skills >---- (1) skills
```

---

## 3. Table Specifications (21 Tables)

### 3.1 Identity, Session & Onboarding

#### 1. `users`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `String(36)` | PK | UUIDv4 |
| `email` | `String(255)` | NOT NULL, UNIQUE, INDEX | Stored lowercase |
| `password_hash` | `String(255)` | NULLABLE | Argon2id hash; `NULL` only for OAuth accounts |
| `full_name` | `String(255)` | NOT NULL, default `""` | |
| `is_active` | `Boolean` | NOT NULL, default `True` | |
| `onboarding_completed` | `Boolean` | NOT NULL, default `False` | Set `True` on completed 15Q onboarding |
| `oauth_provider` | `String(50)` | NULLABLE | e.g. `google`, `github` |
| `oauth_subject` | `String(255)` | NULLABLE | Provider subject ID |
| `created_at` | `UTCDateTime` | NOT NULL | |
| `updated_at` | `UTCDateTime` | NOT NULL | |

#### 2. `revoked_tokens`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `jti` | `String(64)` | PK | JWT token ID |
| `user_id` | `String(36)` | FK -> `users.id` ON DELETE CASCADE, NOT NULL, INDEX | |
| `expires_at` | `UTCDateTime` | NOT NULL, INDEX | Pruned after expiry |

#### 3. `onboarding_responses`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `String(36)` | PK | |
| `user_id` | `String(36)` | FK -> `users.id` ON DELETE CASCADE, NOT NULL, UNIQUE | One response record per user |
| `answers_json` | `JSON` | NOT NULL, default `dict` | Raw Q1–Q15 + conditional answers |
| `current_step` | `Integer` | NOT NULL, default `1` | Supports partial draft resume |
| `is_completed` | `Boolean` | NOT NULL, default `False` | |
| `completed_at` | `UTCDateTime` | NULLABLE | |
| `updated_at` | `UTCDateTime` | NOT NULL | |

### 3.2 Candidate Profile, Skills, Education, Experience & Preferences

#### 4. `candidate_profiles`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `String(36)` | PK | |
| `user_id` | `String(36)` | FK -> `users.id` ON DELETE CASCADE, NOT NULL, UNIQUE | |
| `headline` | `String(255)` | NOT NULL, default `""` | |
| `current_status` | `String(64)` | NOT NULL, default `""` | Q2 professional status |
| `experience_years` | `Integer` | NOT NULL, default `0` | Q2 conditional |
| `experience_months` | `Integer` | NOT NULL, default `0` | Q2 conditional |
| `preferred_opportunity_level` | `String(64)` | NOT NULL, default `"No preference"` | Q10 |
| `country` | `String(120)` | NOT NULL, default `""` | |
| `city` | `String(120)` | NOT NULL, default `""` | |
| `work_authorizations_json` | `JSON` | NOT NULL, default `list` | Q4 |
| `primary_domains_json` | `JSON` | NOT NULL, default `list` | Q6 primary domains |
| `secondary_domains_json` | `JSON` | NOT NULL, default `list` | Q6 secondary domains |
| `custom_domains_json` | `JSON` | NOT NULL, default `list` | Q6 custom domains |
| `searchable_representation` | `Text` | NOT NULL, default `""` | Materialized search text |
| `search_configuration_json` | `JSON` | NOT NULL, default `dict` | Materialized connector query config |
| `eligibility_constraints_json` | `JSON` | NOT NULL, default `dict` | Materialized hard/soft rules |
| `github_url` | `String(512)` | NOT NULL, default `""` | Q9 |
| `linkedin_url` | `String(512)` | NOT NULL, default `""` | Q9 |
| `portfolio_url` | `String(512)` | NOT NULL, default `""` | Q9 |
| `website_url` | `String(512)` | NOT NULL, default `""` | Q9 |
| `availability` | `String(64)` | NOT NULL, default `""` | Q11 |
| `availability_custom_date` | `String(32)` | NULLABLE | Q11 custom date |
| `updated_at` | `UTCDateTime` | NOT NULL | |

#### 5. `skills`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `Integer` | PK AUTOINCREMENT | Canonical skill catalog |
| `name` | `String(120)` | NOT NULL, UNIQUE | Display name |
| `normalized_name` | `String(120)` | NOT NULL, UNIQUE, INDEX | Lowercase canonical key |
| `category` | `String(64)` | NOT NULL, default `"other"` | `language`, `framework`, `library`, `database`, `cloud`, `tool`, `other` |

#### 6. `candidate_skills`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `String(36)` | PK | |
| `user_id` | `String(36)` | FK -> `users.id` ON DELETE CASCADE, NOT NULL, INDEX | |
| `skill_id` | `Integer` | FK -> `skills.id` ON DELETE CASCADE, NOT NULL | |
| `proficiency` | `String(32)` | NOT NULL, default `"Intermediate"` | `Beginner`, `Intermediate`, `Advanced`, `Expert` |
| `source` | `String(32)` | NOT NULL, default `"onboarding"` | `onboarding`, `profile`, `resume` |
| **Unique** | `(user_id, skill_id)` | | |

#### 7. `education`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `String(36)` | PK | |
| `user_id` | `String(36)` | FK -> `users.id` ON DELETE CASCADE, NOT NULL, INDEX | |
| `highest_qualification` | `String(120)` | NOT NULL, default `""` | |
| `degree` | `String(150)` | NOT NULL, default `""` | |
| `specialization` | `String(150)` | NOT NULL, default `""` | |
| `institution` | `String(255)` | NOT NULL, default `""` | |
| `graduation_year` | `Integer` | NULLABLE | |
| `current_academic_year` | `String(64)` | NULLABLE | |
| `gpa_or_percentage` | `Float` | NULLABLE | Optional |
| `gpa_scale` | `Float` | NULLABLE | `10.0`, `4.0`, `100.0` |
| `is_primary` | `Boolean` | NOT NULL, default `True` | |

#### 8. `experience`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `String(36)` | PK | |
| `user_id` | `String(36)` | FK -> `users.id` ON DELETE CASCADE, NOT NULL, INDEX | |
| `entry_type` | `String(48)` | NOT NULL | `work`, `internship`, `academic_project`, `personal_project`, `open_source`, `research` |
| `title` | `String(255)` | NOT NULL | |
| `organization` | `String(255)` | NOT NULL, default `""` | |
| `start_date` | `String(32)` | NOT NULL, default `""` | |
| `end_date` | `String(32)` | NOT NULL, default `""` | |
| `is_current` | `Boolean` | NOT NULL, default `False` | |
| `description` | `Text` | NOT NULL, default `""` | |
| `tech_stack_json` | `JSON` | NOT NULL, default `list` | |
| `url` | `String(512)` | NOT NULL, default `""` | |

#### 9. `preferences`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `String(36)` | PK | |
| `user_id` | `String(36)` | FK -> `users.id` ON DELETE CASCADE, NOT NULL, UNIQUE | |
| `opportunity_types_json` | `JSON` | NOT NULL, default `list` | Q1 |
| `employment_preference` | `String(32)` | NOT NULL, default `"Flexible"` | Q3 |
| `work_modes_json` | `JSON` | NOT NULL, default `list` | Q4 |
| `remote_flexibility` | `String(64)` | NOT NULL, default `"any"` | Q4 remote distinction |
| `preferred_countries_json` | `JSON` | NOT NULL, default `list` | |
| `preferred_cities_json` | `JSON` | NOT NULL, default `list` | |
| `preferred_regions_json` | `JSON` | NOT NULL, default `list` | |
| `compensation_currency` | `String(12)` | NOT NULL, default `"USD"` | Q5 |
| `compensation_min` | `Float` | NULLABLE | |
| `compensation_preferred` | `Float` | NULLABLE | |
| `compensation_unit` | `String(32)` | NOT NULL, default `"annual"` | `monthly_stipend`, `annual`, `hourly`, `monthly`, `project` |
| `compensation_by_type_json` | `JSON` | NOT NULL, default `dict` | Conditional Q5 per opportunity type |
| `compensation_negotiable` | `Boolean` | NOT NULL, default `True` | |
| `internship_durations_json` | `JSON` | NOT NULL, default `list` | Conditional Q12 |
| `organization_preferences_json` | `JSON` | NOT NULL, default `list` | Q13 |
| `preferred_sources_json` | `JSON` | NOT NULL, default `list` | Q14 |
| `additional_flags_json` | `JSON` | NOT NULL, default `list` | Q15 |
| `custom_preferences_json` | `JSON` | NOT NULL, default `list` | Q15 custom |

### 3.3 Shared Job Discovery & Catalog Tables

#### 10. `companies`
- `id` (String 36 PK), `name` (String 255 NOT NULL), `normalized_name` (String 255 UNIQUE INDEX), `website` (String 512 default `"Unavailable"`), `organization_type` (String 64 default `"Unavailable"`).

#### 11. `job_sources`
- `id` (String 36 PK), `source_key` (String 64 UNIQUE), `display_name` (String 128), `source_type` (String 32), `is_enabled` (Boolean default `True`), `requires_api_key` (Boolean default `False`), `last_run_at` (UTCDateTime NULLABLE), `last_status` (String 32 default `"never"`), `last_error` (Text default `""`).

#### 12. `job_listings`
- `id` (String 36 PK), `external_job_id` (String 64 UNIQUE INDEX), `company_id` (FK -> `companies.id` ON DELETE RESTRICT, INDEX), `source_id` (FK -> `job_sources.id` ON DELETE RESTRICT, INDEX), `title` (String 255 INDEX), `company_name`, `company_website`, `description`, `description_hash` (INDEX), `technical_domain` (INDEX), `opportunity_type` (INDEX), `employment_arrangement`, `experience_level` (INDEX), `experience_requirement`, `min_experience_years`, `education_requirement`, `location`, `country`, `work_mode`, `remote_scope`, `work_authorization_required`, `cgpa_cutoff`, `compensation_text`, `compensation_min_normalized`, `compensation_max_normalized`, `currency`, `internship_duration`, `duration_months`, `application_deadline` (UTCDateTime INDEX), `deadline_text`, `posting_date` (UTCDateTime INDEX), `posting_date_text`, `source_platform`, `original_application_url`, `canonical_url` (INDEX), `alternative_urls_json`, `is_verified`, `verification_notes`, `last_verified_at` (UTCDateTime), `listing_status` (INDEX), `created_at`, `updated_at`.

#### 13. `job_skills`
- `id` (String 36 PK), `job_id` (FK -> `job_listings.id` ON DELETE CASCADE, INDEX), `skill_id` (FK -> `skills.id` ON DELETE CASCADE), `requirement_type` (`required` | `preferred`), UNIQUE `(job_id, skill_id, requirement_type)`.

### 3.4 User-Scoped Matching, Tracking, Resume & Notification Tables

#### 14. `match_results`
- `id` (String 36 PK), `user_id` (FK -> `users.id` ON DELETE CASCADE, INDEX), `job_id` (FK -> `job_listings.id` ON DELETE CASCADE, INDEX), `overall_score` (Float INDEX), `match_band`, 8 component score columns (`skills_score`, `domain_score`, `experience_eligibility_score`, `location_work_mode_score`, `compensation_score`, `education_score`, `availability_duration_score`, `organization_score`), `semantic_similarity_score`, `hard_eligibility_passed`, `eligibility_status`, `eligibility_assessment_json`, `match_explanation`, `matching_skills_json`, `missing_required_skills_json`, `missing_preferred_skills_json`, `fresher_suitability`, `potential_concerns_json`, `recommended_preparation_json`, `is_dismissed`, `computed_at`, UNIQUE `(user_id, job_id)`.

#### 15. `saved_jobs`
- `id` (String 36 PK), `user_id` (FK -> `users.id` ON DELETE CASCADE, INDEX), `job_id` (FK -> `job_listings.id` ON DELETE CASCADE), `created_at` (UTCDateTime), UNIQUE `(user_id, job_id)`.

#### 16. `applications`
- `id` (String 36 PK), `user_id` (FK -> `users.id` ON DELETE CASCADE, INDEX), `job_id` (FK -> `job_listings.id` ON DELETE CASCADE), `status` (default `"Saved"` across 8 allowed statuses), `notes` (Text), `tailored_resume_id` (FK -> `tailored_resumes.id` ON DELETE SET NULL), `applied_at`, `next_follow_up_at`, `updated_at`, `created_at`, UNIQUE `(user_id, job_id)`.

#### 17. `uploaded_resumes`
- `id` (String 36 PK), `user_id` (FK -> `users.id` ON DELETE CASCADE, INDEX), `original_filename`, `file_type` (`pdf`|`docx`), `file_size_bytes`, `storage_path`, `sha256_hash`, `consent_accepted`, `consent_accepted_at`, `raw_text`, `extracted_data_json`, `is_primary`, `created_at`.

#### 18. `tailored_resumes`
- `id` (String 36 PK), `user_id` (FK -> `users.id` ON DELETE CASCADE, INDEX), `uploaded_resume_id` (FK -> `uploaded_resumes.id` ON DELETE CASCADE), `job_id` (FK -> `job_listings.id` ON DELETE CASCADE), `generation_mode`, `recommendations_json`, `tailored_content_json`, `diff_summary_json`, `truthfulness_verified`, `review_status` (`pending_review`|`approved`|`rejected`), `approved_at`, `pdf_path`, `docx_path`, `created_at`.

#### 19. `user_api_keys`
- `id` (String 36 PK), `user_id` (FK -> `users.id` ON DELETE CASCADE, INDEX), `provider` (`gemini`|`openai`|`anthropic`), `encrypted_key` (Fernet ciphertext), `key_hint`, `use_for_tailoring`, `created_at`, `updated_at`, UNIQUE `(user_id, provider)`.

#### 20. `notifications`
- `id` (String 36 PK), `user_id` (FK -> `users.id` ON DELETE CASCADE, INDEX), `category`, `title`, `message`, `job_id` (FK -> `job_listings.id` ON DELETE SET NULL), `dedup_key`, `is_read` (INDEX), `email_sent`, `created_at`, UNIQUE `(user_id, dedup_key)`.

#### 21. `notification_preferences`
- `id` (String 36 PK), `user_id` (FK -> `users.id` ON DELETE CASCADE, UNIQUE), `daily_discovery_freq`, `weekly_summary_freq`, `high_match_freq`, `deadline_reminder_freq`, `application_followup_freq`, `email_enabled`, `high_match_min_score`, `updated_at`.
