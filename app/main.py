"""Main CLI and end-to-end orchestrator for AI JobAgent."""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from app.config.settings import get_settings, load_preferences, load_profile
from app.discovery.manager import DiscoveryManager, build_adapters_from_preferences
from app.extraction.job_parser import JobParser, compute_deadline_urgency, compute_description_hash
from app.extraction.source_verifier import SourceVerifier
from app.integrations.gemini_client import build_llm_provider
from app.integrations.gmail import GmailSender
from app.integrations.google_auth import (
    build_google_services,
    load_google_credentials,
    run_local_oauth_flow,
)
from app.integrations.google_drive import GoogleDriveManager
from app.integrations.google_sheets import GoogleSheetsManager
from app.matching.scoring_engine import ScoringEngine
from app.reporting.daily_report import build_daily_report
from app.reporting.email_report import render_daily_email, render_failure_email
from app.resume.pipeline import ResumePipeline
from app.scheduler.daily_scheduler import ist_to_utc_cron, next_scheduled_run_ist
from app.storage.database import Database
from app.storage.models import (
    EligibilityStatus,
    JobRecord,
    ListingStatus,
    MatchClassification,
    RemoteEligibility,
    utc_now_iso,
)
from app.storage.repositories import (
    ExclusionRepository,
    ExecutionRunRepository,
    JobRepository,
    LLMCacheRepository,
    ResumeRepository,
)
from app.utils.logging import get_logger, setup_logging

logger = get_logger("main")


def _select_drive_resume_folder(job: JobRecord) -> str:
    cat = job.organization_category.lower()
    if cat == "government":
        return "Government_Research"
    if cat == "academic":
        return "Academic_Research"
    if job.match_classification == MatchClassification.STRONG_MATCH.value:
        return "Strong_Matches"
    return "Stretch_Opportunities"


def run_daily_pipeline(dry_run: bool = False, skip_discovery: bool = False) -> int:
    """Execute the complete daily discovery, matching, resume, Google sync, and email pipeline."""
    settings = get_settings()
    setup_logging(settings.log_level, settings.logs_dir)
    effective_dry_run = dry_run or settings.dry_run

    profile = load_profile()
    preferences = load_preferences()

    run_id = f"RUN-{uuid.uuid4().hex[:10].upper()}"
    logger.info("Starting AI JobAgent pipeline %s (dry_run=%s)", run_id, effective_dry_run)

    # Google services setup (optional in dry-run or before OAuth consent)
    drive_mgr: GoogleDriveManager | None = None
    sheets_mgr: GoogleSheetsManager | None = None
    gmail_sender: GmailSender | None = None

    if not effective_dry_run:
        creds = load_google_credentials(
            settings.project_root / settings.google_token_file,
            settings.google_token_json,
        )
        if creds:
            services = build_google_services(creds)
            gw_cfg = preferences.get("google_workspace", {})
            drive_mgr = GoogleDriveManager(
                services["drive"],
                root_folder_name=gw_cfg.get("drive_root_folder", "AI_JobAgent"),
                root_folder_id=settings.google_drive_root_folder_id,
            )
            drive_mgr.ensure_folder_structure()
            drive_mgr.sync_master_resume(settings.master_pdf_path, settings.master_tex_path)

            # Restore persisted SQLite snapshot if running on ephemeral cloud runner
            if not settings.db_path.exists() and settings.backup_db_to_drive:
                drive_mgr.download_file_if_exists("jobagent.db", "Logs", settings.db_path)

            sheets_mgr = GoogleSheetsManager(
                services["sheets"],
                drive_mgr,
                sheet_name=gw_cfg.get("master_sheet_name", "Master_Internship_Tracker"),
                spreadsheet_id=settings.google_sheets_spreadsheet_id,
            )
            sheets_mgr.ensure_spreadsheet()
            gmail_sender = GmailSender(services["gmail"])
        else:
            logger.warning(
                "Google OAuth credentials not found; running locally without Drive/Sheets/Gmail sync."
            )

    db = Database(settings.db_path)
    job_repo = JobRepository(db)
    excl_repo = ExclusionRepository(db)
    resume_repo = ResumeRepository(db)
    cache_repo = LLMCacheRepository(db)
    run_repo = ExecutionRunRepository(db)

    run_repo.start_run(run_id)
    errors: list[str] = []

    try:
        # 1. Sync any manual Application Status edits from Google Sheets into SQLite
        if sheets_mgr:
            manual_statuses = sheets_mgr.read_manual_statuses()
            for jid, app_status in manual_statuses.items():
                job_repo.update_application_status(jid, app_status)

        # 2. Recheck existing active & pending-verification listings
        verifier = SourceVerifier(
            timeout_seconds=int(preferences.get("discovery", {}).get("request_timeout_seconds", 15))
        )
        urgent_days = int(preferences.get("preferences", {}).get("urgent_deadline_days", 7))
        for existing in job_repo.list_by_status(ListingStatus.ACTIVE) + job_repo.list_by_status(ListingStatus.NEEDS_VERIFICATION):
            _urg, is_open = compute_deadline_urgency(existing.application_deadline, urgent_days)
            if not is_open:
                job_repo.mark_expired(existing.job_id, ListingStatus.EXPIRED)
                continue
            if existing.direct_application_link:
                live_status = verifier.check_url_status(existing.direct_application_link)
                if live_status == ListingStatus.CLOSED:
                    job_repo.mark_expired(existing.job_id, ListingStatus.CLOSED)

        # 3. Discover new listings across all configured sources
        llm_provider = build_llm_provider(
            settings.llm_provider,
            settings.gemini_api_key,
            settings.gemini_model,
            settings.antigravity_api_endpoint,
            settings.antigravity_api_key,
        )
        parser = JobParser(llm_provider=llm_provider, cache_repo=cache_repo, urgent_days=urgent_days)
        scorer = ScoringEngine(profile=profile, preferences=preferences)

        discovered_items = []
        if not skip_discovery:
            adapters = build_adapters_from_preferences(preferences)
            disc_mgr = DiscoveryManager(adapters=adapters, exclusion_repo=excl_repo)
            queries = preferences.get("discovery", {}).get("search_queries", [])
            discovered_items, disc_errors = disc_mgr.discover_all(queries)
            errors.extend(disc_errors)

        newly_discovered_count = 0
        for job_id, raw, alt_urls in discovered_items:
            parsed = parser.parse(raw, use_llm=llm_provider.is_available())
            # Strictly exclude onsite, hybrid, and foreign-restricted roles
            if parsed.remote_eligibility == RemoteEligibility.INELIGIBLE:
                logger.debug("Filtered non-remote/location-restricted listing: %s - %s", raw.organization, raw.title)
                continue

            breakdown = scorer.score(raw, parsed)
            apply_link, official_link = verifier.resolve_links(raw)

            if not parsed.is_open:
                listing_status = ListingStatus.EXPIRED.value
            elif (
                parsed.remote_eligibility == RemoteEligibility.UNCLEAR
                or breakdown.overall_eligibility == EligibilityStatus.UNCLEAR
                or not apply_link
            ):
                listing_status = ListingStatus.NEEDS_VERIFICATION.value
            else:
                listing_status = ListingStatus.ACTIVE.value

            notes_parts = []
            if parsed.remote_evidence:
                notes_parts.append(f"Remote check: {parsed.remote_evidence}")
            if breakdown.eligibility_warnings:
                notes_parts.append(f"Warnings: {'; '.join(breakdown.eligibility_warnings)}")

            record = JobRecord(
                job_id=job_id,
                organization=raw.organization,
                internship_title=raw.title,
                opportunity_type=parsed.opportunity_type,
                technical_domain=parsed.technical_domain,
                organization_category=parsed.organization_category,
                country=parsed.country,
                remote_eligibility=parsed.remote_eligibility.value,
                work_mode=parsed.work_mode,
                stipend=parsed.stipend_amount,
                duration=parsed.duration,
                part_time_full_time=parsed.part_time_full_time,
                date_posted=parsed.date_posted,
                application_deadline=parsed.application_deadline,
                deadline_urgency=parsed.deadline_urgency,
                required_academic_year=parsed.required_academic_year,
                required_degree_branch=parsed.required_degree_branch,
                cgpa_cutoff=str(parsed.cgpa_cutoff) if parsed.cgpa_cutoff is not None else "Not specified",
                my_cgpa_eligibility=breakdown.cgpa_eligibility.value,
                nationality_eligibility=breakdown.nationality_eligibility.value,
                document_requirements=", ".join(parsed.document_requirements) if parsed.document_requirements else "None specified",
                essential_skills=", ".join(parsed.essential_skills),
                preferred_skills=", ".join(parsed.preferred_skills),
                matching_skills=", ".join(breakdown.matching_skills),
                missing_skills=", ".join(breakdown.missing_essential_skills + breakdown.missing_preferred_skills),
                relevant_projects=", ".join(breakdown.relevant_projects),
                technical_match_score=breakdown.technical_match_score,
                eligibility_score=breakdown.eligibility_score,
                role_relevance_score=breakdown.role_relevance_score,
                organization_score=breakdown.organization_score,
                stipend_score=breakdown.stipend_score,
                deadline_score=breakdown.deadline_score,
                overall_score=breakdown.overall_score,
                match_classification=breakdown.classification.value,
                match_explanation=breakdown.explanation,
                direct_application_link=apply_link,
                official_source_link=official_link,
                alternative_source_links=", ".join(alt_urls),
                last_verified_date=utc_now_iso(),
                listing_status=listing_status,
                additional_notes=" | ".join(notes_parts),
                description_hash=compute_description_hash(raw.description),
                raw_description=raw.description[:8000],
            )
            if job_repo.upsert_job(record, preserve_manual_status=True):
                newly_discovered_count += 1

        # 4. Generate tailored resumes for qualifying Strong Matches & Stretch Opportunities
        resume_pipe = ResumePipeline(
            master_tex_path=settings.master_tex_path,
            output_root=settings.generated_resumes_dir,
            llm_provider=llm_provider,
            pdflatex_binary=settings.pdflatex_binary,
            timeout_seconds=settings.latex_timeout_seconds,
        )

        active_jobs = job_repo.list_by_status(ListingStatus.ACTIVE)
        for job in active_jobs:
            if not resume_pipe.is_eligible_for_resume(job):
                continue
            if resume_repo.has_resume_for_job(job.job_id) and job.resume_pdf_link:
                continue

            artifacts = resume_pipe.generate_for_job(job)
            pdf_link = str(artifacts.pdf_path) if artifacts.pdf_path else ""
            tex_link = str(artifacts.tex_path)
            if artifacts.success and artifacts.pdf_path and drive_mgr:
                folder_key = _select_drive_resume_folder(job)
                pdf_up = drive_mgr.upload_or_update_file(
                    artifacts.pdf_path, folder_key, "application/pdf", overwrite=True
                )
                tex_up = drive_mgr.upload_or_update_file(
                    artifacts.tex_path, folder_key, "application/x-tex", overwrite=True
                )
                drive_mgr.upload_or_update_file(
                    artifacts.changelog_path, folder_key, "application/json", overwrite=True
                )
                pdf_link = pdf_up["download_link"]
                tex_link = tex_up["view_link"]

            if artifacts.success:
                job_repo.update_resume_links(job.job_id, pdf_link, tex_link)
            else:
                errors.append(f"Resume generation failed for {job.job_id}: {artifacts.error}")

            resume_repo.record_resume(
                job_id=job.job_id,
                pdf_filename=artifacts.pdf_path.name if artifacts.pdf_path else "",
                tex_filename=artifacts.tex_path.name,
                local_pdf_path=str(artifacts.pdf_path or ""),
                local_tex_path=str(artifacts.tex_path),
                drive_pdf_link=pdf_link,
                drive_tex_link=tex_link,
                change_log=artifacts.change_log,
                compiled_ok=artifacts.success,
            )

        # 5. Sync Google Sheets 6 tabs
        all_jobs = job_repo.list_all()
        sheets_url = ""
        drive_resumes_url = ""
        if sheets_mgr and drive_mgr:
            sheets_mgr.sync_all_tabs(all_jobs, preferences)
            sheets_url = sheets_mgr.spreadsheet_url
            drive_resumes_url = drive_mgr.get_folder_link("Tailored_Resumes")

        # 6. Build and send daily report
        report = build_daily_report(
            all_jobs=all_jobs,
            total_discovered_today=len(discovered_items),
            newly_discovered_today=newly_discovered_count,
            sheets_url=sheets_url,
            drive_resumes_url=drive_resumes_url,
            errors=errors,
            timezone_name=settings.timezone,
        )
        subject, plain_body, html_body = render_daily_email(report)

        report_file = settings.logs_dir / f"daily_report_{datetime.now(ZoneInfo(settings.timezone)).strftime('%Y%m%d')}.txt"
        report_file.parent.mkdir(parents=True, exist_ok=True)
        report_file.write_text(plain_body, encoding="utf-8")

        if drive_mgr:
            drive_mgr.upload_or_update_file(report_file, "Daily_Reports", "text/plain", overwrite=True)

        if gmail_sender and settings.report_recipient_email:
            gmail_sender.send_email(
                recipient=settings.report_recipient_email,
                subject=subject,
                plain_body=plain_body,
                html_body=html_body,
            )
        else:
            logger.info("Daily report saved locally at %s (email skipped in local/dry-run mode)", report_file)

        # 7. Back up SQLite DB to Google Drive for ephemeral cloud persistence
        if drive_mgr and settings.backup_db_to_drive and settings.db_path.exists():
            drive_mgr.upload_or_update_file(
                settings.db_path, "Logs", "application/x-sqlite3", overwrite=True
            )

        run_repo.finish_run(
            run_id=run_id,
            status="SUCCESS" if not errors else "PARTIAL_SUCCESS",
            total_discovered=len(discovered_items),
            newly_discovered=newly_discovered_count,
            verified_open=report.verified_open,
            strong_matches=report.strong_matches,
            stretch_opportunities=report.stretch_opportunities,
            errors=errors,
            summary_text=subject,
        )
        logger.info("Completed %s: discovered=%d, new=%d, open=%d, strong=%d, stretch=%d",
                    run_id, len(discovered_items), newly_discovered_count,
                    report.verified_open, report.strong_matches, report.stretch_opportunities)
        return 0

    except Exception as exc:
        logger.exception("Pipeline %s failed: %s", run_id, exc)
        errors.append(str(exc))
        run_repo.finish_run(
            run_id=run_id,
            status="FAILED",
            total_discovered=0,
            newly_discovered=0,
            verified_open=0,
            strong_matches=0,
            stretch_opportunities=0,
            errors=errors,
            summary_text=f"Run failed: {exc}",
        )
        if gmail_sender and settings.report_recipient_email:
            try:
                date_str = datetime.now(ZoneInfo(settings.timezone)).strftime("%d %B %Y")
                subj, plain, html_b = render_failure_email(date_str, str(exc))
                gmail_sender.send_email(settings.report_recipient_email, subj, plain, html_b)
            except Exception as mail_exc:
                logger.error("Could not send failure email: %s", mail_exc)
        return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AI JobAgent CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    run_p = sub.add_parser("run", help="Run the full daily JobAgent pipeline")
    run_p.add_argument("--dry-run", action="store_true", help="Run locally without Google Workspace API calls")
    run_p.add_argument("--skip-discovery", action="store_true", help="Skip external HTTP discovery")

    sub.add_parser("setup-google-auth", help="Run interactive Google OAuth setup")
    sub.add_parser("check-schedule", help="Display IST/UTC schedule details")
    sub.add_parser("verify-env", help="Verify config, templates, and dependencies")

    args = parser.parse_args(argv)
    settings = get_settings()

    if args.command == "run":
        return run_daily_pipeline(dry_run=args.dry_run, skip_discovery=args.skip_discovery)

    if args.command == "setup-google-auth":
        creds = run_local_oauth_flow(
            settings.project_root / settings.google_client_secrets_file,
            settings.project_root / settings.google_token_file,
        )
        print("Google OAuth setup succeeded. Scopes:", creds.scopes)
        print(f"Token saved to: {settings.project_root / settings.google_token_file}")
        print("For GitHub Actions, copy the contents of token.json into the GOOGLE_TOKEN_JSON secret.")
        return 0

    if args.command == "check-schedule":
        nxt = next_scheduled_run_ist(10, 0)
        cron = ist_to_utc_cron(10, 0)
        print(json.dumps({
            "timezone": settings.timezone,
            "target_time_ist": "10:00",
            "utc_cron": cron,
            "next_run_ist": nxt.isoformat(),
        }, indent=2))
        return 0

    if args.command == "verify-env":
        print(json.dumps({
            "master_tex_exists": settings.master_tex_path.exists(),
            "master_pdf_exists": settings.master_pdf_path.exists(),
            "gemini_key_configured": bool(settings.gemini_api_key and settings.gemini_api_key != "your_gemini_api_key_here"),
            "google_token_configured": bool(settings.google_token_json or (settings.project_root / settings.google_token_file).exists()),
            "timezone": settings.timezone,
        }, indent=2))
        return 0

    return 0


if __name__ == "__main__":
    sys.exit(main())
