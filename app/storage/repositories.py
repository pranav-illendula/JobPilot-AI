"""Repository classes for jobs, exclusions, resume history, LLM cache, and runs."""

from __future__ import annotations

import json
from typing import Any

from app.storage.database import Database
from app.storage.models import JobRecord, ListingStatus, utc_now_iso


class JobRepository:
    """Persistence operations for master job records."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def get_job(self, job_id: str) -> JobRecord | None:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
            return JobRecord(**dict(row)) if row else None

    def list_all(self) -> list[JobRecord]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM jobs ORDER BY overall_score DESC, date_discovered DESC"
            ).fetchall()
            return [JobRecord(**dict(r)) for r in rows]

    def list_by_status(self, status: ListingStatus | str) -> list[JobRecord]:
        val = status.value if isinstance(status, ListingStatus) else status
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM jobs WHERE listing_status = ? ORDER BY overall_score DESC",
                (val,),
            ).fetchall()
            return [JobRecord(**dict(r)) for r in rows]

    def upsert_job(self, job: JobRecord, preserve_manual_status: bool = True) -> bool:
        """Insert or update a job record. Returns True if newly inserted."""
        existing = self.get_job(job.job_id)
        is_new = existing is None
        if existing and preserve_manual_status:
            # Never overwrite manually updated application status or discovery timestamp
            if existing.application_status and existing.application_status != "Not Reviewed":
                job.application_status = existing.application_status
            job.date_discovered = existing.date_discovered
            if not job.resume_pdf_link and existing.resume_pdf_link:
                job.resume_pdf_link = existing.resume_pdf_link
            if not job.resume_latex_source_link and existing.resume_latex_source_link:
                job.resume_latex_source_link = existing.resume_latex_source_link

        data = job.model_dump()
        cols = list(data.keys())
        placeholders = ", ".join(["?"] * len(cols))
        col_list = ", ".join(cols)
        updates = ", ".join(f"{c}=excluded.{c}" for c in cols if c != "job_id")
        sql = f"""
            INSERT INTO jobs ({col_list}) VALUES ({placeholders})
            ON CONFLICT(job_id) DO UPDATE SET {updates}
        """
        with self.db.connect() as conn:
            conn.execute(sql, tuple(data[c] for c in cols))
        return is_new

    def update_application_status(self, job_id: str, status: str) -> None:
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE jobs SET application_status = ? WHERE job_id = ?",
                (status, job_id),
            )

    def update_resume_links(self, job_id: str, pdf_link: str, tex_link: str) -> None:
        with self.db.connect() as conn:
            conn.execute(
                """
                UPDATE jobs
                SET resume_pdf_link = ?, resume_latex_source_link = ?
                WHERE job_id = ?
                """,
                (pdf_link, tex_link, job_id),
            )

    def mark_expired(self, job_id: str, status: ListingStatus = ListingStatus.EXPIRED) -> None:
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE jobs SET listing_status = ?, last_verified_date = ? WHERE job_id = ?",
                (status.value, utc_now_iso(), job_id),
            )


class ExclusionRepository:
    """Tracks fraudulent/ineligible URLs to prevent repeated processing."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def is_excluded(self, url: str) -> bool:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM excluded_listings WHERE url = ?", (url,)
            ).fetchone()
            return row is not None

    def add_exclusion(
        self, url: str, reason: str, organization: str = "", title: str = ""
    ) -> None:
        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO excluded_listings (url, organization, title, reason, date_checked)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(url) DO UPDATE SET
                    reason = excluded.reason,
                    date_checked = excluded.date_checked
                """,
                (url, organization, title, reason, utc_now_iso()),
            )

    def list_exclusions(self) -> list[dict[str, Any]]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM excluded_listings ORDER BY date_checked DESC"
            ).fetchall()
            return [dict(r) for r in rows]


class ResumeRepository:
    """Tracks generated tailored resumes and modification logs."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def has_resume_for_job(self, job_id: str) -> bool:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM resume_history WHERE job_id = ? AND compiled_ok = 1",
                (job_id,),
            ).fetchone()
            return row is not None

    def record_resume(
        self,
        job_id: str,
        pdf_filename: str,
        tex_filename: str,
        local_pdf_path: str,
        local_tex_path: str,
        drive_pdf_link: str,
        drive_tex_link: str,
        change_log: dict[str, Any],
        compiled_ok: bool,
    ) -> None:
        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO resume_history (
                    job_id, pdf_filename, tex_filename, local_pdf_path,
                    local_tex_path, drive_pdf_link, drive_tex_link,
                    change_log_json, compiled_ok, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    job_id,
                    pdf_filename,
                    tex_filename,
                    local_pdf_path,
                    local_tex_path,
                    drive_pdf_link,
                    drive_tex_link,
                    json.dumps(change_log),
                    1 if compiled_ok else 0,
                    utc_now_iso(),
                ),
            )


class LLMCacheRepository:
    """Caches parsed JD JSON by description SHA-256 hash to save Gemini tokens."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def get(self, description_hash: str) -> dict[str, Any] | None:
        if not description_hash:
            return None
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT parsed_json FROM llm_cache WHERE description_hash = ?",
                (description_hash,),
            ).fetchone()
            return json.loads(row["parsed_json"]) if row else None

    def put(self, description_hash: str, parsed_data: dict[str, Any]) -> None:
        if not description_hash:
            return
        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO llm_cache (description_hash, parsed_json, created_at)
                VALUES (?, ?, ?)
                ON CONFLICT(description_hash) DO UPDATE SET
                    parsed_json = excluded.parsed_json,
                    created_at = excluded.created_at
                """,
                (description_hash, json.dumps(parsed_data), utc_now_iso()),
            )


class ExecutionRunRepository:
    """Tracks daily execution run metrics and errors."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def start_run(self, run_id: str) -> None:
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO execution_runs (run_id, started_at, status) VALUES (?, ?, ?)",
                (run_id, utc_now_iso(), "RUNNING"),
            )

    def finish_run(
        self,
        run_id: str,
        status: str,
        total_discovered: int,
        newly_discovered: int,
        verified_open: int,
        strong_matches: int,
        stretch_opportunities: int,
        errors: list[str],
        summary_text: str,
    ) -> None:
        with self.db.connect() as conn:
            conn.execute(
                """
                UPDATE execution_runs
                SET finished_at = ?, status = ?, total_discovered = ?,
                    newly_discovered = ?, verified_open = ?, strong_matches = ?,
                    stretch_opportunities = ?, errors_json = ?, summary_text = ?
                WHERE run_id = ?
                """,
                (
                    utc_now_iso(),
                    status,
                    total_discovered,
                    newly_discovered,
                    verified_open,
                    strong_matches,
                    stretch_opportunities,
                    json.dumps(errors),
                    summary_text,
                    run_id,
                ),
            )
