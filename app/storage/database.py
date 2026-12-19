"""SQLite database initialization and connection management."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS jobs (
    job_id TEXT PRIMARY KEY,
    organization TEXT NOT NULL,
    internship_title TEXT NOT NULL,
    opportunity_type TEXT NOT NULL,
    technical_domain TEXT NOT NULL,
    organization_category TEXT NOT NULL,
    country TEXT NOT NULL,
    remote_eligibility TEXT NOT NULL,
    work_mode TEXT NOT NULL,
    stipend TEXT NOT NULL,
    duration TEXT NOT NULL,
    part_time_full_time TEXT NOT NULL,
    date_posted TEXT NOT NULL DEFAULT '',
    application_deadline TEXT NOT NULL DEFAULT '',
    deadline_urgency TEXT NOT NULL DEFAULT 'Normal',
    application_status TEXT NOT NULL DEFAULT 'Not Reviewed',
    required_academic_year TEXT NOT NULL DEFAULT 'Not specified',
    required_degree_branch TEXT NOT NULL DEFAULT 'Not specified',
    cgpa_cutoff TEXT NOT NULL DEFAULT 'Not specified',
    my_cgpa_eligibility TEXT NOT NULL DEFAULT 'Eligible',
    nationality_eligibility TEXT NOT NULL DEFAULT 'Eligible',
    document_requirements TEXT NOT NULL DEFAULT 'None specified',
    essential_skills TEXT NOT NULL DEFAULT '',
    preferred_skills TEXT NOT NULL DEFAULT '',
    matching_skills TEXT NOT NULL DEFAULT '',
    missing_skills TEXT NOT NULL DEFAULT '',
    relevant_projects TEXT NOT NULL DEFAULT '',
    technical_match_score REAL NOT NULL DEFAULT 0.0,
    eligibility_score REAL NOT NULL DEFAULT 0.0,
    role_relevance_score REAL NOT NULL DEFAULT 0.0,
    organization_score REAL NOT NULL DEFAULT 0.0,
    stipend_score REAL NOT NULL DEFAULT 0.0,
    deadline_score REAL NOT NULL DEFAULT 0.0,
    overall_score REAL NOT NULL DEFAULT 0.0,
    match_classification TEXT NOT NULL DEFAULT 'Low Match',
    match_explanation TEXT NOT NULL DEFAULT '',
    direct_application_link TEXT NOT NULL DEFAULT '',
    official_source_link TEXT NOT NULL DEFAULT '',
    alternative_source_links TEXT NOT NULL DEFAULT '',
    resume_pdf_link TEXT NOT NULL DEFAULT '',
    resume_latex_source_link TEXT NOT NULL DEFAULT '',
    date_discovered TEXT NOT NULL,
    last_verified_date TEXT NOT NULL,
    listing_status TEXT NOT NULL DEFAULT 'Active',
    additional_notes TEXT NOT NULL DEFAULT '',
    description_hash TEXT NOT NULL DEFAULT '',
    raw_description TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS excluded_listings (
    url TEXT PRIMARY KEY,
    organization TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    reason TEXT NOT NULL,
    date_checked TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS resume_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT NOT NULL,
    pdf_filename TEXT NOT NULL,
    tex_filename TEXT NOT NULL,
    local_pdf_path TEXT NOT NULL DEFAULT '',
    local_tex_path TEXT NOT NULL DEFAULT '',
    drive_pdf_link TEXT NOT NULL DEFAULT '',
    drive_tex_link TEXT NOT NULL DEFAULT '',
    change_log_json TEXT NOT NULL DEFAULT '{}',
    compiled_ok INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    FOREIGN KEY(job_id) REFERENCES jobs(job_id)
);

CREATE TABLE IF NOT EXISTS llm_cache (
    description_hash TEXT PRIMARY KEY,
    parsed_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS execution_runs (
    run_id TEXT PRIMARY KEY,
    started_at TEXT NOT NULL,
    finished_at TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL,
    total_discovered INTEGER NOT NULL DEFAULT 0,
    newly_discovered INTEGER NOT NULL DEFAULT 0,
    verified_open INTEGER NOT NULL DEFAULT 0,
    strong_matches INTEGER NOT NULL DEFAULT 0,
    stretch_opportunities INTEGER NOT NULL DEFAULT 0,
    errors_json TEXT NOT NULL DEFAULT '[]',
    summary_text TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_jobs_listing_status ON jobs(listing_status);
CREATE INDEX IF NOT EXISTS idx_jobs_overall_score ON jobs(overall_score DESC);
CREATE INDEX IF NOT EXISTS idx_jobs_desc_hash ON jobs(description_hash);
"""


class Database:
    """Thread-safe SQLite database helper."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(SCHEMA_SQL)
