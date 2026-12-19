"""Google Drive folder hierarchy management, verified uploads, and DB snapshot persistence."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

from googleapiclient.http import MediaFileUpload, MediaIoBaseDownload

from app.utils.logging import get_logger
from app.utils.retry import retry_with_backoff

logger = get_logger("integrations.google_drive")

FOLDER_MIME = "application/vnd.google-apps.folder"
SPREADSHEET_MIME = "application/vnd.google-apps.spreadsheet"


class GoogleDriveManager:
    """Manages the AI_JobAgent folder tree and private file uploads in Google Drive."""

    def __init__(self, drive_service: Any, root_folder_name: str = "AI_JobAgent", root_folder_id: str = "") -> None:
        self.drive = drive_service
        self.root_folder_name = root_folder_name
        self.root_folder_id = root_folder_id.strip()
        self.folder_ids: dict[str, str] = {}

    def ensure_folder_structure(self) -> dict[str, str]:
        """Create/locate the complete AI_JobAgent folder hierarchy."""
        if not self.root_folder_id:
            self.root_folder_id = self._get_or_create_folder(self.root_folder_name, parent_id=None)

        self.folder_ids["root"] = self.root_folder_id
        for top in (
            "Job_Tracker",
            "Tailored_Resumes",
            "Master_Resume",
            "Daily_Reports",
            "Research_Opportunities",
            "Logs",
            "Configuration",
        ):
            self.folder_ids[top] = self._get_or_create_folder(top, self.root_folder_id)

        tailored_id = self.folder_ids["Tailored_Resumes"]
        for sub in (
            "Strong_Matches",
            "Stretch_Opportunities",
            "Government_Research",
            "Academic_Research",
        ):
            self.folder_ids[sub] = self._get_or_create_folder(sub, tailored_id)

        logger.info("Verified Google Drive folder structure under root ID %s", self.root_folder_id)
        return self.folder_ids

    @retry_with_backoff(max_attempts=3, base_delay=1.5)
    def _get_or_create_folder(self, name: str, parent_id: str | None) -> str:
        safe_name = name.replace("'", "\\'")
        q = f"name = '{safe_name}' and mimeType = '{FOLDER_MIME}' and trashed = false"
        if parent_id:
            q += f" and '{parent_id}' in parents"
        resp = (
            self.drive.files()
            .list(q=q, spaces="drive", fields="files(id, name, webViewLink)", pageSize=10)
            .execute()
        )
        files = resp.get("files", [])
        if files:
            return files[0]["id"]

        metadata: dict[str, Any] = {"name": name, "mimeType": FOLDER_MIME}
        if parent_id:
            metadata["parents"] = [parent_id]
        created = self.drive.files().create(body=metadata, fields="id").execute()
        return created["id"]

    def get_folder_link(self, folder_key: str) -> str:
        fid = self.folder_ids.get(folder_key, self.root_folder_id)
        return f"https://drive.google.com/drive/folders/{fid}" if fid else ""

    @retry_with_backoff(max_attempts=3, base_delay=1.5)
    def find_file_in_folder(self, name: str, folder_id: str) -> dict[str, Any] | None:
        safe_name = name.replace("'", "\\'")
        q = f"name = '{safe_name}' and '{folder_id}' in parents and trashed = false"
        resp = (
            self.drive.files()
            .list(q=q, spaces="drive", fields="files(id, name, size, webViewLink, webContentLink)", pageSize=5)
            .execute()
        )
        files = resp.get("files", [])
        return files[0] if files else None

    @retry_with_backoff(max_attempts=3, base_delay=1.5)
    def upload_or_update_file(
        self,
        local_path: Path,
        folder_key: str,
        mime_type: str = "application/octet-stream",
        overwrite: bool = True,
    ) -> dict[str, str]:
        """Upload a private file to Drive and verify size + downloadable link."""
        if not self.folder_ids:
            self.ensure_folder_structure()
        folder_id = self.folder_ids[folder_key]
        existing = self.find_file_in_folder(local_path.name, folder_id)
        media = MediaFileUpload(str(local_path), mimetype=mime_type, resumable=True)

        if existing and not overwrite:
            file_id = existing["id"]
        elif existing and overwrite:
            updated = (
                self.drive.files()
                .update(
                    fileId=existing["id"],
                    media_body=media,
                    fields="id, name, size, webViewLink, webContentLink",
                )
                .execute()
            )
            file_id = updated["id"]
        else:
            meta = {"name": local_path.name, "parents": [folder_id]}
            created = (
                self.drive.files()
                .create(
                    body=meta,
                    media_body=media,
                    fields="id, name, size, webViewLink, webContentLink",
                )
                .execute()
            )
            file_id = created["id"]

        # Verify uploaded file exists and is non-empty
        verified = (
            self.drive.files()
            .get(fileId=file_id, fields="id, name, size, webViewLink, webContentLink")
            .execute()
        )
        remote_size = int(verified.get("size", 0) or 0)
        if remote_size <= 0:
            raise RuntimeError(f"Drive upload verification failed for {local_path.name}: size={remote_size}")

        download_link = verified.get("webContentLink") or f"https://drive.google.com/uc?export=download&id={file_id}"
        view_link = verified.get("webViewLink") or f"https://drive.google.com/file/d/{file_id}/view"
        return {
            "id": file_id,
            "download_link": download_link,
            "view_link": view_link,
        }

    def sync_master_resume(self, pdf_path: Path, tex_path: Path) -> None:
        """Upload original master resume files once without overwriting."""
        if pdf_path.exists():
            self.upload_or_update_file(pdf_path, "Master_Resume", "application/pdf", overwrite=False)
        if tex_path.exists():
            self.upload_or_update_file(tex_path, "Master_Resume", "application/x-tex", overwrite=False)

    def download_file_if_exists(self, filename: str, folder_key: str, dest_path: Path) -> bool:
        """Download a file from Drive (used to restore jobagent.db on ephemeral runners)."""
        if not self.folder_ids:
            self.ensure_folder_structure()
        folder_id = self.folder_ids[folder_key]
        existing = self.find_file_in_folder(filename, folder_id)
        if not existing:
            return False
        request = self.drive.files().get_media(fileId=existing["id"])
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        fh = io.FileIO(str(dest_path), "wb")
        downloader = MediaIoBaseDownload(fh, request)
        done = False
        while not done:
            _status, done = downloader.next_chunk()
        fh.close()
        logger.info("Restored %s from Google Drive (%s bytes)", filename, dest_path.stat().st_size)
        return True
