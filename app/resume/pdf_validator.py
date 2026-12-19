"""PDF validation using PyMuPDF: one-page check, text integrity, and hyperlink check."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pymupdf


@dataclass
class PdfValidationResult:
    valid: bool
    page_count: int
    link_count: int
    links: list[str]
    issues: list[str]


_REQUIRED_TEXT_MARKERS = [
    "Pranav Illendula",
    "Professional Summary",
    "Education",
    "Technical Skills",
    "Experience",
    "Projects",
    "SafeSliceSQL",
    "VisiLite",
    "Cold-Start",
]

_REQUIRED_LINKS = [
    "https://linkedin.com/in/pranav-illendula2006",
    "https://github.com/pranav-illendula",
]


def validate_resume_pdf(pdf_path: Path) -> PdfValidationResult:
    """Verify compiled PDF meets 1-page, text completeness, and hyperlink requirements."""
    issues: list[str] = []
    if not pdf_path.exists() or pdf_path.stat().st_size == 0:
        return PdfValidationResult(False, 0, 0, [], ["PDF file missing or empty"])

    doc = pymupdf.open(str(pdf_path))
    try:
        page_count = len(doc)
        if page_count != 1:
            issues.append(f"Expected 1 page, found {page_count} pages (layout overflow)")

        full_text = "\n".join(page.get_text("text") for page in doc)
        for marker in _REQUIRED_TEXT_MARKERS:
            if marker not in full_text:
                issues.append(f"Missing expected resume content: '{marker}'")

        links: list[str] = []
        for page in doc:
            for link in page.get_links():
                uri = link.get("uri")
                if uri:
                    links.append(uri)

        for req_link in _REQUIRED_LINKS:
            if req_link not in links:
                issues.append(f"Missing expected hyperlink: {req_link}")
        if len(links) < 5:
            issues.append(f"Expected at least 5 hyperlinks (header + projects), found {len(links)}")

        return PdfValidationResult(
            valid=len(issues) == 0,
            page_count=page_count,
            link_count=len(links),
            links=links,
            issues=issues,
        )
    finally:
        doc.close()
