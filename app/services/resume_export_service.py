"""PDF (reportlab) and DOCX (python-docx) export for candidate-approved tailored resumes."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

import docx
from docx.shared import Pt
from fastapi import HTTPException, status
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_web_settings
from app.core.logging import get_logger
from app.core.security import sanitize_filename
from app.db.models import CandidateProfile, JobListing, TailoredResume, User
from app.services.resume_tailor_service import get_tailored_for_user

logger = get_logger("services.resume_export")

_MEDIA_TYPES = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


def _format_entry(item: Any) -> str:
    if isinstance(item, str):
        return item.strip()
    if isinstance(item, dict):
        if item.get("raw"):
            return str(item["raw"]).strip()
        parts: list[str] = []
        title = str(item.get("title") or item.get("role") or item.get("degree") or "").strip()
        org = str(item.get("organization") or item.get("company") or item.get("institution") or "").strip()
        dates = str(item.get("dates") or item.get("year") or "").strip()
        header = " — ".join(p for p in (title, org, dates) if p)
        if header:
            parts.append(header)
        desc = str(item.get("description") or item.get("specialization") or "").strip()
        if desc:
            parts.append(desc)
        bullets = item.get("bullets") or []
        if isinstance(bullets, list) and bullets:
            for b in bullets:
                if str(b).strip():
                    parts.append(f"• {str(b).strip()}")
        return "\n".join(parts)
    return str(item).strip()


def _render_pdf(
    output_path: Path,
    candidate_name: str,
    candidate_meta: str,
    target_role: str,
    content: dict[str, Any],
) -> None:
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "ResumeName",
        parent=styles["Heading1"],
        fontSize=16,
        leading=20,
        spaceAfter=4,
    )
    meta_style = ParagraphStyle(
        "ResumeMeta",
        parent=styles["Normal"],
        fontSize=9.5,
        leading=12,
        spaceAfter=8,
    )
    section_style = ParagraphStyle(
        "ResumeSection",
        parent=styles["Heading2"],
        fontSize=11.5,
        leading=14,
        spaceBefore=8,
        spaceAfter=4,
    )
    body_style = ParagraphStyle(
        "ResumeBody",
        parent=styles["Normal"],
        fontSize=10,
        leading=13.5,
        spaceAfter=4,
    )

    story: list[Any] = []
    story.append(Paragraph(escape(candidate_name or "Candidate Resume"), title_style))
    if candidate_meta:
        story.append(Paragraph(escape(candidate_meta), meta_style))
    if target_role:
        story.append(Paragraph(escape(f"Target Role: {target_role}"), meta_style))

    summary = str(content.get("summary") or "").strip()
    if summary:
        story.append(Paragraph("PROFESSIONAL SUMMARY", section_style))
        story.append(Paragraph(escape(summary), body_style))

    skills = [str(s).strip() for s in (content.get("prioritized_skills") or []) if str(s).strip()]
    if skills:
        story.append(Paragraph("TECHNICAL SKILLS", section_style))
        story.append(Paragraph(escape(", ".join(skills)), body_style))

    for header, key in (
        ("EXPERIENCE", "prioritized_experience"),
        ("PROJECTS", "prioritized_projects"),
        ("EDUCATION", "education"),
        ("CERTIFICATIONS", "certifications"),
        ("ACHIEVEMENTS", "achievements"),
    ):
        items = content.get(key) or []
        formatted = [_format_entry(item) for item in items if _format_entry(item)]
        if formatted:
            story.append(Paragraph(header, section_style))
            for entry in formatted:
                for line in entry.splitlines():
                    story.append(Paragraph(escape(line), body_style))
            story.append(Spacer(1, 4))

    doc = SimpleDocTemplate(
        str(output_path),
        pagesize=LETTER,
        leftMargin=0.65 * inch,
        rightMargin=0.65 * inch,
        topMargin=0.6 * inch,
        bottomMargin=0.6 * inch,
        title=f"{candidate_name} - Tailored Resume",
    )
    doc.build(story)


def _render_docx(
    output_path: Path,
    candidate_name: str,
    candidate_meta: str,
    target_role: str,
    content: dict[str, Any],
) -> None:
    document = docx.Document()
    heading = document.add_heading(candidate_name or "Candidate Resume", level=0)
    for run in heading.runs:
        run.font.size = Pt(18)

    if candidate_meta:
        p = document.add_paragraph(candidate_meta)
        p.paragraph_format.space_after = Pt(2)
    if target_role:
        p = document.add_paragraph(f"Target Role: {target_role}")
        p.paragraph_format.space_after = Pt(6)

    summary = str(content.get("summary") or "").strip()
    if summary:
        document.add_heading("Professional Summary", level=1)
        document.add_paragraph(summary)

    skills = [str(s).strip() for s in (content.get("prioritized_skills") or []) if str(s).strip()]
    if skills:
        document.add_heading("Technical Skills", level=1)
        document.add_paragraph(", ".join(skills))

    for header, key in (
        ("Experience", "prioritized_experience"),
        ("Projects", "prioritized_projects"),
        ("Education", "education"),
        ("Certifications", "certifications"),
        ("Achievements", "achievements"),
    ):
        items = content.get(key) or []
        formatted = [_format_entry(item) for item in items if _format_entry(item)]
        if formatted:
            document.add_heading(header, level=1)
            for entry in formatted:
                for line in entry.splitlines():
                    document.add_paragraph(line)

    document.save(str(output_path))


def export_tailored_resume(
    db: Session,
    user: User,
    tailored_id: str,
    fmt: str,
) -> tuple[Path, str, str]:
    """Export an approved tailored resume as PDF or DOCX.

    Strictly enforces ownership (`user_id`) and candidate approval (`review_status == 'approved'`).
    """
    clean_fmt = (fmt or "").strip().lower()
    if clean_fmt not in {"pdf", "docx"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "INVALID_EXPORT_FORMAT",
                "message": "Export format must be 'pdf' or 'docx'.",
            },
        )

    tailored: TailoredResume = get_tailored_for_user(db, user, tailored_id)
    if tailored.review_status != "approved":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "APPROVAL_REQUIRED",
                "message": "Tailored resume requires candidate review and approval before download",
            },
        )

    profile = db.scalar(select(CandidateProfile).where(CandidateProfile.user_id == user.id))
    job = db.scalar(select(JobListing).where(JobListing.id == tailored.job_id))

    candidate_name = (user.full_name or "").strip() or user.email
    meta_parts = [user.email]
    if profile is not None:
        loc = ", ".join(p for p in (profile.city, profile.country) if p)
        if loc:
            meta_parts.append(loc)
    candidate_meta = " | ".join(p for p in meta_parts if p)
    target_role = f"{job.title} ({job.company_name})" if job is not None else ""

    settings = get_web_settings()
    user_dir = settings.tailored_dir_path / user.id
    user_dir.mkdir(parents=True, exist_ok=True)
    output_path = (user_dir / f"{tailored.id}.{clean_fmt}").resolve()
    if user_dir.resolve() not in output_path.parents:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "INVALID_STORAGE_PATH", "message": "Invalid export path."},
        )

    content = dict(tailored.tailored_content_json or {})
    if clean_fmt == "pdf":
        _render_pdf(output_path, candidate_name, candidate_meta, target_role, content)
        tailored.pdf_path = str(output_path)
    else:
        _render_docx(output_path, candidate_name, candidate_meta, target_role, content)
        tailored.docx_path = str(output_path)

    db.commit()
    safe_base = sanitize_filename(
        f"tailored_{job.title if job else 'resume'}_{tailored.id[:8]}".replace(" ", "_")
    )
    download_filename = f"{safe_base}.{clean_fmt}"
    logger.info("Exported tailored resume id=%s fmt=%s user_id=%s", tailored.id, clean_fmt, user.id)
    return output_path, _MEDIA_TYPES[clean_fmt], download_filename
