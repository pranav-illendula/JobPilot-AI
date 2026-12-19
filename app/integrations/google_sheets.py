"""Google Sheets 6-tab Master Internship Tracker with manual status preservation."""

from __future__ import annotations

from typing import Any

from app.integrations.google_drive import GoogleDriveManager, SPREADSHEET_MIME
from app.storage.models import (
    JobRecord,
    ListingStatus,
    SHEET_HEADERS,
)
from app.utils.logging import get_logger
from app.utils.retry import retry_with_backoff

logger = get_logger("integrations.google_sheets")

TAB_ACTIVE = "Active Opportunities"
TAB_TOP10 = "Top 10 Matches"
TAB_RESEARCH_GOV = "Research and Government Opportunities"
TAB_NEEDS_VERIFICATION = "Needs Verification"
TAB_HISTORICAL = "Historical Opportunities"
TAB_CONFIG = "Configuration"

ALL_TABS = [
    TAB_ACTIVE,
    TAB_TOP10,
    TAB_RESEARCH_GOV,
    TAB_NEEDS_VERIFICATION,
    TAB_HISTORICAL,
    TAB_CONFIG,
]


class GoogleSheetsManager:
    """Maintains the 6-tab Master_Internship_Tracker spreadsheet."""

    def __init__(
        self,
        sheets_service: Any,
        drive_manager: GoogleDriveManager,
        sheet_name: str = "Master_Internship_Tracker",
        spreadsheet_id: str = "",
    ) -> None:
        self.sheets = sheets_service
        self.drive = drive_manager
        self.sheet_name = sheet_name
        self.spreadsheet_id = spreadsheet_id.strip()

    @property
    def spreadsheet_url(self) -> str:
        return (
            f"https://docs.google.com/spreadsheets/d/{self.spreadsheet_id}/edit"
            if self.spreadsheet_id
            else ""
        )

    def ensure_spreadsheet(self) -> str:
        """Locate or create Master_Internship_Tracker inside AI_JobAgent/Job_Tracker."""
        folders = self.drive.ensure_folder_structure()
        tracker_folder_id = folders["Job_Tracker"]

        if not self.spreadsheet_id:
            existing = self.drive.find_file_in_folder(self.sheet_name, tracker_folder_id)
            if existing:
                self.spreadsheet_id = existing["id"]
            else:
                file_meta = {
                    "name": self.sheet_name,
                    "mimeType": SPREADSHEET_MIME,
                    "parents": [tracker_folder_id],
                }
                created = (
                    self.drive.drive.files()
                    .create(body=file_meta, fields="id")
                    .execute()
                )
                self.spreadsheet_id = created["id"]
                logger.info("Created Master Google Sheet ID: %s", self.spreadsheet_id)

        self._ensure_tabs_exist()
        return self.spreadsheet_id

    @retry_with_backoff(max_attempts=3, base_delay=1.5)
    def _ensure_tabs_exist(self) -> None:
        meta = self.sheets.spreadsheets().get(spreadsheetId=self.spreadsheet_id).execute()
        existing_sheets = {s["properties"]["title"]: s["properties"]["sheetId"] for s in meta.get("sheets", [])}

        requests: list[dict[str, Any]] = []
        for tab in ALL_TABS:
            if tab not in existing_sheets:
                requests.append({"addSheet": {"properties": {"title": tab, "gridProperties": {"frozenRowCount": 1}}}})

        if requests:
            self.sheets.spreadsheets().batchUpdate(
                spreadsheetId=self.spreadsheet_id,
                body={"requests": requests},
            ).execute()

        # Remove default Sheet1 if all our tabs exist
        if "Sheet1" in existing_sheets and len(existing_sheets) >= 1:
            meta = self.sheets.spreadsheets().get(spreadsheetId=self.spreadsheet_id).execute()
            titles = [s["properties"]["title"] for s in meta.get("sheets", [])]
            if "Sheet1" in titles and len(titles) > 1:
                sheet1_id = next(s["properties"]["sheetId"] for s in meta["sheets"] if s["properties"]["title"] == "Sheet1")
                self.sheets.spreadsheets().batchUpdate(
                    spreadsheetId=self.spreadsheet_id,
                    body={"requests": [{"deleteSheet": {"sheetId": sheet1_id}}]},
                ).execute()

    @retry_with_backoff(max_attempts=3, base_delay=1.5)
    def read_manual_statuses(self) -> dict[str, str]:
        """Read manually entered Application Status values keyed by Job ID."""
        if not self.spreadsheet_id:
            self.ensure_spreadsheet()
        statuses: dict[str, str] = {}
        for tab in (TAB_ACTIVE, TAB_RESEARCH_GOV, TAB_NEEDS_VERIFICATION, TAB_HISTORICAL):
            try:
                resp = (
                    self.sheets.spreadsheets()
                    .values()
                    .get(spreadsheetId=self.spreadsheet_id, range=f"'{tab}'!A2:P")
                    .execute()
                )
                for row in resp.get("values", []):
                    if len(row) >= 16 and row[0]:
                        job_id = str(row[0]).strip()
                        app_status = str(row[15]).strip()
                        if app_status and app_status != "Not Reviewed":
                            statuses[job_id] = app_status
            except Exception as exc:
                logger.debug("Could not read manual statuses from %s: %s", tab, exc)
        return statuses

    def sync_all_tabs(
        self,
        all_jobs: list[JobRecord],
        preferences: dict[str, Any],
    ) -> dict[str, int]:
        """Synchronize all 6 tabs idempotently without losing manual status edits."""
        self.ensure_spreadsheet()

        # Preserve manual edits from Sheet before writing
        manual_statuses = self.read_manual_statuses()
        for job in all_jobs:
            if job.job_id in manual_statuses:
                job.application_status = manual_statuses[job.job_id]

        active_jobs = sorted(
            [j for j in all_jobs if j.listing_status == ListingStatus.ACTIVE.value],
            key=lambda x: x.overall_score,
            reverse=True,
        )
        top_10 = active_jobs[:10]
        research_gov = [
            j
            for j in active_jobs
            if j.organization_category.lower() in {"government", "academic"}
            or "research" in j.opportunity_type.lower()
            or "fellow" in j.opportunity_type.lower()
        ]
        needs_verification = [
            j for j in all_jobs if j.listing_status == ListingStatus.NEEDS_VERIFICATION.value
        ]
        historical = [
            j
            for j in all_jobs
            if j.listing_status in {ListingStatus.EXPIRED.value, ListingStatus.CLOSED.value}
        ]

        self._write_job_tab(TAB_ACTIVE, active_jobs)
        self._write_job_tab(TAB_TOP10, top_10)
        self._write_job_tab(TAB_RESEARCH_GOV, research_gov)
        self._write_job_tab(TAB_NEEDS_VERIFICATION, needs_verification)
        self._write_job_tab(TAB_HISTORICAL, historical)
        self._write_config_tab(preferences)

        counts = {
            "active": len(active_jobs),
            "top10": len(top_10),
            "research_gov": len(research_gov),
            "needs_verification": len(needs_verification),
            "historical": len(historical),
        }
        logger.info("Synchronized Google Sheet tabs: %s", counts)
        return counts

    @retry_with_backoff(max_attempts=3, base_delay=1.5)
    def _write_job_tab(self, tab_name: str, jobs: list[JobRecord]) -> None:
        self.sheets.spreadsheets().values().clear(
            spreadsheetId=self.spreadsheet_id,
            range=f"'{tab_name}'!A:AT",
        ).execute()
        rows = [SHEET_HEADERS] + [j.to_sheet_row() for j in jobs]
        self.sheets.spreadsheets().values().update(
            spreadsheetId=self.spreadsheet_id,
            range=f"'{tab_name}'!A1",
            valueInputOption="USER_ENTERED",
            body={"values": rows},
        ).execute()

    @retry_with_backoff(max_attempts=3, base_delay=1.5)
    def _write_config_tab(self, preferences: dict[str, Any]) -> None:
        weights = preferences.get("scoring", {}).get("weights", {})
        thresholds = preferences.get("scoring", {}).get("thresholds", {})
        notif = preferences.get("notifications", {})
        prefs = preferences.get("preferences", {})

        rows = [
            ["Setting Key", "Value", "Description"],
            ["weight.technical_skill_alignment", weights.get("technical_skill_alignment", 0.30), "Technical skill match weight"],
            ["weight.eligibility_match", weights.get("eligibility_match", 0.20), "Eligibility alignment weight"],
            ["weight.role_relevance", weights.get("role_relevance", 0.15), "Domain/role relevance weight"],
            ["weight.organization_quality", weights.get("organization_quality", 0.15), "Organization & research value weight"],
            ["weight.stipend_preference", weights.get("stipend_preference", 0.10), "Stipend preference weight"],
            ["weight.deadline_availability", weights.get("deadline_availability", 0.10), "Deadline urgency & availability weight"],
            ["threshold.strong_match_min", thresholds.get("strong_match_min", 75.0), "Minimum score for Strong Match"],
            ["threshold.stretch_opportunity_min", thresholds.get("stretch_opportunity_min", 55.0), "Minimum score for Stretch Opportunity"],
            ["preferences.remote_only_india", str(prefs.get("remote_only_india", True)), "Strict Remote India requirement"],
            ["preferences.prefer_paid", str(prefs.get("prefer_paid", True)), "Prioritize paid internships"],
            ["notifications.schedule_time_ist", notif.get("schedule_time_ist", "10:00"), "Daily schedule time (IST)"],
            ["notifications.timezone", notif.get("timezone", "Asia/Kolkata"), "Schedule timezone"],
        ]
        self.sheets.spreadsheets().values().clear(
            spreadsheetId=self.spreadsheet_id,
            range=f"'{TAB_CONFIG}'!A:C",
        ).execute()
        self.sheets.spreadsheets().values().update(
            spreadsheetId=self.spreadsheet_id,
            range=f"'{TAB_CONFIG}'!A1",
            valueInputOption="USER_ENTERED",
            body={"values": rows},
        ).execute()
