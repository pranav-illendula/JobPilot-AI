"""Acceptance tests for Google Drive/Sheets sync, manual status preservation, reporting, and scheduling."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from app.config.settings import load_preferences
from app.integrations.google_drive import GoogleDriveManager
from app.integrations.google_sheets import GoogleSheetsManager, TAB_ACTIVE
from app.main import run_daily_pipeline
from app.reporting.daily_report import build_daily_report
from app.reporting.email_report import render_daily_email, render_failure_email
from app.scheduler.daily_scheduler import ist_to_utc_cron, next_scheduled_run_ist
from app.storage.models import (
    JobRecord,
    ListingStatus,
    MatchClassification,
    SHEET_HEADERS,
)


class _FakeExecute:
    def __init__(self, payload: Any) -> None:
        self._payload = payload

    def execute(self) -> Any:
        return self._payload


class _FakeDriveFiles:
    def __init__(self) -> None:
        self.counter = 0
        self.items: dict[str, dict[str, Any]] = {}

    def list(self, q: str = "", **kwargs: Any) -> _FakeExecute:
        matches = []
        for item in self.items.values():
            if f"name = '{item['name']}'" in q:
                parents = item.get("parents", [])
                if "in parents" not in q or any(f"'{p}' in parents" in q for p in parents):
                    matches.append(item)
        return _FakeExecute({"files": matches})

    def create(self, body: dict[str, Any], media_body: Any = None, **kwargs: Any) -> _FakeExecute:
        self.counter += 1
        fid = f"file_{self.counter}"
        entry = {
            "id": fid,
            "name": body["name"],
            "mimeType": body.get("mimeType", "application/octet-stream"),
            "parents": body.get("parents", []),
            "size": "2048",
            "webViewLink": f"https://drive.google.com/file/d/{fid}/view",
            "webContentLink": f"https://drive.google.com/uc?export=download&id={fid}",
        }
        self.items[fid] = entry
        return _FakeExecute(entry)

    def update(self, fileId: str, media_body: Any = None, **kwargs: Any) -> _FakeExecute:
        entry = self.items[fileId]
        entry["size"] = "2048"
        return _FakeExecute(entry)

    def get(self, fileId: str, **kwargs: Any) -> _FakeExecute:
        return _FakeExecute(self.items[fileId])


class _FakeDriveService:
    def __init__(self) -> None:
        self._files = _FakeDriveFiles()

    def files(self) -> _FakeDriveFiles:
        return self._files


class _FakeSheetsValues:
    def __init__(self) -> None:
        self.data: dict[str, list[list[Any]]] = {}

    def get(self, spreadsheetId: str, range: str) -> _FakeExecute:
        tab = range.split("!")[0].strip("'")
        rows = self.data.get(tab, [])
        return _FakeExecute({"values": rows[1:] if len(rows) > 1 else []})

    def clear(self, spreadsheetId: str, range: str) -> _FakeExecute:
        tab = range.split("!")[0].strip("'")
        self.data[tab] = []
        return _FakeExecute({})

    def update(self, spreadsheetId: str, range: str, valueInputOption: str, body: dict[str, Any]) -> _FakeExecute:
        tab = range.split("!")[0].strip("'")
        self.data[tab] = body.get("values", [])
        return _FakeExecute({"updatedRows": len(self.data[tab])})


class _FakeSpreadsheetsResource:
    def __init__(self) -> None:
        self._values = _FakeSheetsValues()
        self.sheets_meta = [{"properties": {"title": "Sheet1", "sheetId": 0}}]
        self.sid_counter = 1

    def get(self, spreadsheetId: str) -> _FakeExecute:
        return _FakeExecute({"sheets": self.sheets_meta})

    def batchUpdate(self, spreadsheetId: str, body: dict[str, Any]) -> _FakeExecute:
        for req in body.get("requests", []):
            if "addSheet" in req:
                self.sid_counter += 1
                self.sheets_meta.append({
                    "properties": {
                        "title": req["addSheet"]["properties"]["title"],
                        "sheetId": self.sid_counter,
                    }
                })
            elif "deleteSheet" in req:
                del_id = req["deleteSheet"]["sheetId"]
                self.sheets_meta = [s for s in self.sheets_meta if s["properties"]["sheetId"] != del_id]
        return _FakeExecute({})

    def values(self) -> _FakeSheetsValues:
        return self._values


class _FakeSheetsService:
    def __init__(self) -> None:
        self._ss = _FakeSpreadsheetsResource()

    def spreadsheets(self) -> _FakeSpreadsheetsResource:
        return self._ss


def test_drive_folder_hierarchy_and_upload(tmp_path: Path) -> None:
    fake_drive = _FakeDriveService()
    mgr = GoogleDriveManager(fake_drive)
    folders = mgr.ensure_folder_structure()

    for expected in (
        "root", "Job_Tracker", "Tailored_Resumes", "Strong_Matches",
        "Stretch_Opportunities", "Government_Research", "Academic_Research",
        "Master_Resume", "Daily_Reports", "Research_Opportunities", "Logs", "Configuration",
    ):
        assert expected in folders

    pdf_file = tmp_path / "Test_Resume.pdf"
    pdf_file.write_bytes(b"%PDF-1.4 sample")
    res = mgr.upload_or_update_file(pdf_file, "Strong_Matches", "application/pdf")
    assert "export=download" in res["download_link"]


def test_sheets_sync_and_manual_status_preservation() -> None:
    fake_drive = _FakeDriveService()
    drive_mgr = GoogleDriveManager(fake_drive)
    fake_sheets = _FakeSheetsService()
    sheets_mgr = GoogleSheetsManager(fake_sheets, drive_mgr)
    sheets_mgr.ensure_spreadsheet()

    # Pre-seed an existing row in Sheets where user manually changed status to "Applied"
    existing_job = JobRecord(
        job_id="JOB-1111",
        organization="Sarvam AI",
        internship_title="AI Intern",
        application_status="Applied",
        overall_score=88.0,
        match_classification=MatchClassification.STRONG_MATCH.value,
        listing_status=ListingStatus.ACTIVE.value,
    )
    fake_sheets.spreadsheets().values().data[TAB_ACTIVE] = [
        SHEET_HEADERS,
        existing_job.to_sheet_row(),
    ]

    # Daily sync produces fresh JobRecord defaulting to "Not Reviewed"
    fresh_job = JobRecord(
        job_id="JOB-1111",
        organization="Sarvam AI",
        internship_title="AI Intern",
        application_status="Not Reviewed",
        overall_score=89.0,
        match_classification=MatchClassification.STRONG_MATCH.value,
        listing_status=ListingStatus.ACTIVE.value,
    )
    prefs = load_preferences()
    counts = sheets_mgr.sync_all_tabs([fresh_job], prefs)
    assert counts["active"] == 1
    assert fresh_job.application_status == "Applied"
    written_rows = fake_sheets.spreadsheets().values().data[TAB_ACTIVE]
    assert len(written_rows) == 2
    assert len(written_rows[0]) == 45
    assert written_rows[1][15] == "Applied"


def test_schedule_ist_conversion_and_email_rendering() -> None:
    assert ist_to_utc_cron(10, 0) == "30 4 * * *"
    now = datetime(2026, 12, 4, 9, 30, tzinfo=ZoneInfo("Asia/Kolkata"))
    nxt = next_scheduled_run_ist(10, 0, now=now)
    assert nxt.hour == 10 and nxt.minute == 0 and nxt.day == 4

    job = JobRecord(
        job_id="JOB-2222",
        organization="IISc",
        internship_title="ML Research Intern",
        organization_category="Academic",
        opportunity_type="Research Internship",
        stipend="₹12,000/month",
        duration="2 months",
        deadline_urgency="Urgent (3d left)",
        overall_score=86.0,
        match_classification=MatchClassification.STRONG_MATCH.value,
        direct_application_link="https://iisc.ac.in/apply",
        resume_pdf_link="https://drive.google.com/uc?export=download&id=1",
        listing_status=ListingStatus.ACTIVE.value,
    )
    report = build_daily_report([job], total_discovered_today=1, newly_discovered_today=1)
    subj, plain, html_body = render_daily_email(report)
    assert "AI JobAgent Daily Internship Report" in subj
    assert "IISc" in plain and "ML Research Intern" in html_body

    f_subj, f_plain, _ = render_failure_email("04 December 2026", "Quota exceeded")
    assert "[FAILED]" in f_subj
    assert "preserved" in f_plain.lower()


def test_end_to_end_dry_run_pipeline(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "e2e.db"))
    monkeypatch.setenv("DRY_RUN", "true")
    from app.config.settings import get_settings

    get_settings.cache_clear()
    exit_code = run_daily_pipeline(dry_run=True, skip_discovery=True)
    assert exit_code == 0
    assert (tmp_path / "e2e.db").exists()
    get_settings.cache_clear()
