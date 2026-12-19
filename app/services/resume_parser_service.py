"""Resume upload, safety validation, PDF/DOCX text & section extraction, and profile comparison."""

from __future__ import annotations

import hashlib
import io
import re
import uuid
from pathlib import Path
from typing import Any

import docx
import pymupdf
from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session, joinedload

from app.core.config import get_web_settings
from app.core.logging import get_logger
from app.core.security import sanitize_filename, sanitize_untrusted_text, validate_upload_bytes
from app.db.base import utc_now
from app.db.models import (
    CandidateSkill,
    Education,
    Experience,
    TailoredResume,
    UploadedResume,
    User,
)
from app.extraction.job_parser import KNOWN_SKILLS
from app.matching.skill_matcher import _SKILL_ALIASES
from app.schemas.resumes import (
    ResumeComparisonOut,
    ResumeDeleteResponse,
    ResumeListResponse,
    UploadedResumeOut,
)
from app.services.job_normalizer import _COMPILED_SKILLS

logger = get_logger("services.resume_parser")

# Canonical alias normalization map built from _SKILL_ALIASES + common developer aliases
_ALIAS_TO_CANONICAL: dict[str, str] = {
    "python": "Python",
    "python3": "Python",
    "javascript": "JavaScript",
    "js": "JavaScript",
    "typescript": "TypeScript",
    "ts": "TypeScript",
    "react": "React",
    "reactjs": "React",
    "react.js": "React",
    "next.js": "Next.js",
    "nextjs": "Next.js",
    "node.js": "Node.js",
    "nodejs": "Node.js",
    "postgres": "PostgreSQL",
    "postgresql": "PostgreSQL",
    "psql": "PostgreSQL",
    "mongo": "MongoDB",
    "mongodb": "MongoDB",
    "k8s": "Kubernetes",
    "kubernetes": "Kubernetes",
    "sklearn": "Scikit-learn",
    "scikit-learn": "Scikit-learn",
    "pytorch": "PyTorch",
    "torch": "PyTorch",
    "tensorflow": "TensorFlow",
    "fastapi": "FastAPI",
    "aws": "AWS",
    "amazon web services": "AWS",
    "gcp": "GCP",
    "google cloud": "GCP",
    "azure": "Azure",
    "docker": "Docker",
    "sql": "SQL",
    "git": "Git",
    "github": "GitHub",
    "rag": "RAG",
    "retrieval augmented generation": "RAG",
    "retrieval-augmented generation": "RAG",
    "llm": "LLMs",
    "llms": "LLMs",
    "large language model": "LLMs",
    "large language models": "LLMs",
    "nlp": "NLP",
    "natural language processing": "NLP",
    "hugging face": "Hugging Face",
    "huggingface": "Hugging Face",
    "ci/cd": "CI/CD",
    "cicd": "CI/CD",
    "c++": "C++",
    "cpp": "C++",
    "c#": "C#",
    "csharp": "C#",
}

for _canon, _aliases in _SKILL_ALIASES.items():
    _display = _canon.title() if _canon.islower() and len(_canon) > 4 else _canon.upper()
    for _a in _aliases:
        _ALIAS_TO_CANONICAL.setdefault(_a.lower(), _display)

_EXTRA_KNOWN_PATTERNS: list[tuple[str, re.Pattern[str]]] = []
for _ks in KNOWN_SKILLS:
    _norm = _ks.strip().lower()
    if len(_norm) <= 2 and _norm not in {"go", "c#", "c++"}:
        continue
    _canon_name = _ALIAS_TO_CANONICAL.get(_norm, _ks.strip())
    if "+" in _norm or "#" in _norm:
        _pat = re.compile(rf"(?i)(?<![a-z0-9]){re.escape(_norm)}(?![a-z0-9+#])")
    else:
        _pat = re.compile(rf"(?i)(?<![a-z0-9]){re.escape(_norm)}(?![a-z0-9])")
    _EXTRA_KNOWN_PATTERNS.append((_canon_name, _pat))

_SECTION_HEADERS: dict[str, tuple[str, ...]] = {
    "education": ("education", "academic background", "academics", "qualifications"),
    "skills": ("skills", "technical skills", "core competencies", "technologies", "tech stack"),
    "experience": (
        "experience",
        "work experience",
        "professional experience",
        "employment",
        "internships",
    ),
    "projects": ("projects", "academic projects", "personal projects", "key projects"),
    "certifications": ("certifications", "certificates", "licenses", "licenses & certifications"),
    "achievements": ("achievements", "awards", "honors", "accomplishments"),
    "summary": ("summary", "professional summary", "objective", "profile", "about"),
}

_DATE_RANGE_RE = re.compile(
    r"(?:(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?\s+\d{4}|\b\d{4})"
    r"(?:\s*[-–to]+\s*(?:Present|Current|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?\s+\d{4}|\b\d{4}))?",
    re.IGNORECASE,
)
_METRIC_RE = re.compile(
    r"(?<!\w)(?:\d+(?:\.\d+)?%|\$\d[\d,]*(?:\.\d+)?[kKmMbB]?|\d+(?:\.\d+)?[xX]|\d[\d,]+\+?)(?!\w)"
)
_DEGREE_RE = re.compile(
    r"\b(B\.?Tech|B\.?E\.?|B\.?S\.?|B\.?Sc|Bachelor'?s|M\.?Tech|M\.?S\.?|M\.?Sc|Master'?s|Ph\.?D\.?|Doctorate|MBA|Diploma)\b",
    re.IGNORECASE,
)
_INSTITUTION_RE = re.compile(
    r"([A-Z][A-Za-z0-9&.,'\- ]+(?:University|Institute|College|School|Academy|IIT|NIT|IIIT|MIT|Stanford)[A-Za-z0-9&.,'\- ]*)"
)


def canonicalize_skill_name(raw_skill: str) -> str:
    """Map a skill string or alias to a canonical display name."""
    cleaned = (raw_skill or "").strip()
    if not cleaned:
        return ""
    low = cleaned.lower()
    if low in _ALIAS_TO_CANONICAL:
        return _ALIAS_TO_CANONICAL[low]
    for canon, _cat, patterns in _COMPILED_SKILLS:
        for pat in patterns:
            if pat.fullmatch(cleaned):
                return canon
    return cleaned


def extract_skills_from_text(text: str) -> list[str]:
    """Extract canonicalized technical skills found in resume text."""
    if not text:
        return []
    found: list[str] = []
    seen_lower: set[str] = set()

    for skill_name, _cat, patterns in _COMPILED_SKILLS:
        # Avoid false positives on bare single-letter C/R unless explicitly separated
        if skill_name in {"C", "R"}:
            if re.search(rf"(?<![A-Za-z0-9&/]){re.escape(skill_name)}(?=[,;/|\s]|$)", text):
                # Extra guard against "R&D" or middle initials like "C."
                if skill_name == "R" and re.search(r"\bR\s*&\s*D\b", text):
                    continue
                if skill_name == "C" and not re.search(r"(?:^|[,;\s/])C(?:[,;\s/]|$)", text):
                    continue
            else:
                continue
        else:
            if not any(pat.search(text) for pat in patterns):
                continue
        canon = canonicalize_skill_name(skill_name)
        if canon and canon.lower() not in seen_lower:
            seen_lower.add(canon.lower())
            found.append(canon)

    for canon_name, pat in _EXTRA_KNOWN_PATTERNS:
        if canon_name.lower() in seen_lower:
            continue
        if pat.search(text):
            seen_lower.add(canon_name.lower())
            found.append(canon_name)

    return found


def _detect_section_header(line: str) -> str | None:
    stripped = line.strip().rstrip(":").strip()
    if not stripped or len(stripped) > 48:
        return None
    low = stripped.lower()
    for section, headers in _SECTION_HEADERS.items():
        if low in headers:
            return section
    return None


def _split_into_sections(raw_text: str) -> dict[str, list[str]]:
    sections: dict[str, list[str]] = {k: [] for k in _SECTION_HEADERS}
    sections["other"] = []
    current = "other"
    for raw_line in raw_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        header = _detect_section_header(line)
        if header is not None:
            current = header
            continue
        sections[current].append(line)
    return sections


def _parse_experience_or_project_entries(lines: list[str], kind: str) -> list[dict[str, Any]]:
    """Convert raw section lines into structured experience/project dictionaries."""
    entries: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None

    for line in lines:
        is_bullet = line.startswith(("-", "*", "•", "–"))
        clean_line = line.lstrip("-*•– ").strip()
        if not clean_line:
            continue

        if is_bullet and current is not None:
            current["bullets"].append(clean_line)
            current["description"] = (
                f"{current['description']} {clean_line}".strip()
                if current["description"]
                else clean_line
            )
            continue

        # New entry header line (supports "Role | Company | Dates", "Role at Company", "Project - Tech")
        parts = [p.strip() for p in re.split(r"\s*[|—]\s*|\s+at\s+|\s+@\s+", clean_line, maxsplit=2) if p.strip()]
        dates_found = _DATE_RANGE_RE.findall(clean_line)
        date_str = dates_found[0].strip() if dates_found else ""

        if len(parts) >= 2 and len(clean_line) <= 140:
            if current is not None:
                entries.append(current)
            title = parts[0]
            org = parts[1] if kind == "experience" else ""
            if len(parts) >= 3 and not date_str:
                date_str = parts[2]
            current = {
                "title": title,
                "organization": org,
                "dates": date_str,
                "description": "" if kind == "experience" else (parts[1] if len(parts) > 1 else ""),
                "bullets": [],
                "tech_stack": extract_skills_from_text(clean_line),
            }
        elif current is None or (len(clean_line) <= 95 and not clean_line.endswith(".")):
            if current is not None:
                entries.append(current)
            current = {
                "title": clean_line,
                "organization": "",
                "dates": date_str,
                "description": "",
                "bullets": [],
                "tech_stack": extract_skills_from_text(clean_line),
            }
        else:
            current["bullets"].append(clean_line)
            current["description"] = (
                f"{current['description']} {clean_line}".strip()
                if current["description"]
                else clean_line
            )

    if current is not None:
        entries.append(current)

    for entry in entries:
        combined = f"{entry.get('title', '')} {entry.get('description', '')}"
        entry["tech_stack"] = extract_skills_from_text(combined)
    return entries


def extract_resume_structure(raw_text: str) -> dict[str, Any]:
    """Deterministically extract structured resume sections and ground-truth tokens."""
    sections = _split_into_sections(raw_text)

    skills = extract_skills_from_text(raw_text)
    if sections["skills"]:
        for line in sections["skills"]:
            for token in re.split(r"[,;|•/]", line.lstrip("-*• ")):
                tok = token.strip()
                if not tok or len(tok) > 40 or ":" in tok:
                    continue
                canon = canonicalize_skill_name(tok)
                if canon and canon.lower() not in {s.lower() for s in skills}:
                    # Only add explicit skill tokens listed in Skills section if plausible
                    if len(tok.split()) <= 3:
                        skills.append(canon)

    education_entries: list[dict[str, Any]] = []
    edu_lines = sections["education"]
    if not edu_lines:
        edu_lines = [ln for ln in raw_text.splitlines() if _DEGREE_RE.search(ln)]
    for ln in edu_lines:
        clean_ln = ln.lstrip("-*• ").strip()
        if not clean_ln:
            continue
        deg_m = _DEGREE_RE.search(clean_ln)
        inst_m = _INSTITUTION_RE.search(clean_ln)
        years = re.findall(r"\b(?:19|20)\d{2}\b", clean_ln)
        education_entries.append(
            {
                "raw": clean_ln,
                "degree": deg_m.group(0) if deg_m else "",
                "institution": inst_m.group(1).strip() if inst_m else "",
                "year": years[-1] if years else "",
            }
        )

    experience_entries = _parse_experience_or_project_entries(sections["experience"], "experience")
    project_entries = _parse_experience_or_project_entries(sections["projects"], "projects")
    certifications = [ln.lstrip("-*• ").strip() for ln in sections["certifications"] if ln.strip()]
    achievements = [ln.lstrip("-*• ").strip() for ln in sections["achievements"] if ln.strip()]

    # Ground-truth tokens for anti-fabrication verification
    companies = sorted(
        {
            str(e.get("organization") or "").strip()
            for e in experience_entries
            if str(e.get("organization") or "").strip()
        }
    )
    roles = sorted(
        {
            str(e.get("title") or "").strip()
            for e in experience_entries
            if str(e.get("title") or "").strip()
        }
    )
    institutions = sorted(
        {
            str(ed.get("institution") or "").strip()
            for ed in education_entries
            if str(ed.get("institution") or "").strip()
        }
    )
    dates = sorted(set(_DATE_RANGE_RE.findall(raw_text)))
    metrics = sorted(set(_METRIC_RE.findall(raw_text)))

    return {
        "education": education_entries,
        "skills": skills,
        "experience": experience_entries,
        "projects": project_entries,
        "certifications": certifications,
        "achievements": achievements,
        "companies": companies,
        "roles": roles,
        "institutions": institutions,
        "dates": dates,
        "metrics": metrics,
    }


def _extract_text_from_pdf(content: bytes) -> str:
    pages: list[str] = []
    with pymupdf.open(stream=content, filetype="pdf") as doc:
        for page in doc:
            txt = page.get_text("text") or ""
            if txt.strip():
                pages.append(txt.strip())
    return "\n".join(pages).strip()


def _extract_text_from_docx(content: bytes) -> str:
    document = docx.Document(io.BytesIO(content))
    chunks: list[str] = []
    for para in document.paragraphs:
        if para.text and para.text.strip():
            chunks.append(para.text.strip())
    for table in document.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells if cell.text and cell.text.strip()]
            if cells:
                chunks.append(" | ".join(cells))
    return "\n".join(chunks).strip()


def to_uploaded_resume_out(row: UploadedResume) -> UploadedResumeOut:
    return UploadedResumeOut(
        id=row.id,
        user_id=row.user_id,
        original_filename=row.original_filename,
        file_type=row.file_type,
        file_size_bytes=row.file_size_bytes,
        sha256_hash=row.sha256_hash,
        consent_accepted=row.consent_accepted,
        consent_accepted_at=row.consent_accepted_at,
        raw_text=row.raw_text,
        extracted_data=dict(row.extracted_data_json or {}),
        is_primary=row.is_primary,
        created_at=row.created_at,
    )


def parse_and_store_resume(
    db: Session,
    user: User,
    *,
    filename: str,
    content: bytes,
    consent_accepted: bool,
) -> UploadedResumeOut:
    """Validate consent and file safety, extract resume data, and store strictly under user_id."""
    if consent_accepted is not True:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "CONSENT_REQUIRED",
                "message": "Explicit candidate consent is required before uploading or parsing a resume.",
            },
        )

    safe_name, file_type = validate_upload_bytes(filename, content)
    sanitized_name = sanitize_filename(safe_name)

    try:
        raw_text = (
            _extract_text_from_pdf(content)
            if file_type == "pdf"
            else _extract_text_from_docx(content)
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "RESUME_PARSE_FAILED",
                "message": f"Failed to extract text from uploaded {file_type.upper()} file.",
            },
        ) from exc

    clean_text = sanitize_untrusted_text(raw_text, max_length=50000)
    # Preserve line structure for section extraction while sanitizing control chars
    structured_source = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", " ", raw_text).strip()
    if not structured_source:
        structured_source = clean_text
    extracted = extract_resume_structure(structured_source)

    resume_id = str(uuid.uuid4())
    settings = get_web_settings()
    user_upload_dir = settings.upload_dir_path / user.id
    user_upload_dir.mkdir(parents=True, exist_ok=True)
    disk_path = (user_upload_dir / f"{resume_id}.{file_type}").resolve()
    # Guard against path escape
    if user_upload_dir.resolve() not in disk_path.parents:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "INVALID_STORAGE_PATH", "message": "Invalid storage destination."},
        )
    disk_path.write_bytes(content)

    sha256_hex = hashlib.sha256(content).hexdigest()
    now = utc_now()

    db.execute(
        update(UploadedResume)
        .where(UploadedResume.user_id == user.id)
        .values(is_primary=False)
    )

    row = UploadedResume(
        id=resume_id,
        user_id=user.id,
        original_filename=sanitized_name,
        file_type=file_type,
        file_size_bytes=len(content),
        storage_path=str(disk_path),
        sha256_hash=sha256_hex,
        consent_accepted=True,
        consent_accepted_at=now,
        raw_text=structured_source,
        extracted_data_json=extracted,
        is_primary=True,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    logger.info("Stored uploaded resume id=%s for user_id=%s type=%s", row.id, user.id, file_type)
    return to_uploaded_resume_out(row)


def list_resumes(db: Session, user: User) -> ResumeListResponse:
    rows = list(
        db.scalars(
            select(UploadedResume)
            .where(UploadedResume.user_id == user.id)
            .order_by(UploadedResume.created_at.desc())
        ).all()
    )
    return ResumeListResponse(resumes=[to_uploaded_resume_out(r) for r in rows])


def get_resume_for_user(db: Session, user: User, resume_id: str) -> UploadedResume:
    row = db.scalar(
        select(UploadedResume).where(
            UploadedResume.id == resume_id,
            UploadedResume.user_id == user.id,
        )
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "RESUME_NOT_FOUND", "message": "Uploaded resume not found."},
        )
    return row


def delete_resume_for_user(db: Session, user: User, resume_id: str) -> ResumeDeleteResponse:
    row = get_resume_for_user(db, user, resume_id)
    storage_path = row.storage_path
    tailored_rows = list(
        db.scalars(
            select(TailoredResume).where(
                TailoredResume.uploaded_resume_id == row.id,
                TailoredResume.user_id == user.id,
            )
        ).all()
    )
    artifact_paths = [storage_path]
    for tr in tailored_rows:
        if tr.pdf_path:
            artifact_paths.append(tr.pdf_path)
        if tr.docx_path:
            artifact_paths.append(tr.docx_path)

    db.delete(row)
    db.commit()

    for path_str in artifact_paths:
        if path_str:
            p = Path(path_str)
            if p.exists() and p.is_file():
                try:
                    p.unlink()
                except OSError:
                    logger.warning("Failed to delete artifact file: %s", p)

    return ResumeDeleteResponse(deleted=True, resume_id=resume_id)


def compare_resume_with_profile(db: Session, user: User, resume_id: str) -> ResumeComparisonOut:
    """Compare an uploaded resume's skills, education, and experience against the DB profile."""
    resume = get_resume_for_user(db, user, resume_id)
    extracted = dict(resume.extracted_data_json or {})

    resume_skills_raw = [str(s).strip() for s in (extracted.get("skills") or []) if str(s).strip()]
    resume_skill_map: dict[str, str] = {}
    for sk in resume_skills_raw:
        canon = canonicalize_skill_name(sk)
        resume_skill_map.setdefault(canon.lower(), canon)

    c_skills = list(
        db.scalars(
            select(CandidateSkill)
            .options(joinedload(CandidateSkill.skill))
            .where(CandidateSkill.user_id == user.id)
        ).all()
    )
    profile_skill_map: dict[str, str] = {}
    for cs in c_skills:
        if cs.skill and cs.skill.name:
            canon = canonicalize_skill_name(cs.skill.name)
            profile_skill_map.setdefault(canon.lower(), canon)

    matched_keys = sorted(set(resume_skill_map) & set(profile_skill_map))
    resume_only_keys = sorted(set(resume_skill_map) - set(profile_skill_map))
    profile_only_keys = sorted(set(profile_skill_map) - set(resume_skill_map))

    matched_skills = [profile_skill_map[k] for k in matched_keys]
    resume_only_skills = [resume_skill_map[k] for k in resume_only_keys]
    profile_only_skills = [profile_skill_map[k] for k in profile_only_keys]

    # Education diff
    edu_rows = list(db.scalars(select(Education).where(Education.user_id == user.id)).all())
    profile_edu_strings = [
        " - ".join(p for p in (e.degree or e.highest_qualification, e.specialization, e.institution) if p)
        for e in edu_rows
    ]
    resume_edu_items = extracted.get("education") or []
    resume_edu_strings = [
        item.get("raw", "") if isinstance(item, dict) else str(item)
        for item in resume_edu_items
        if (item.get("raw") if isinstance(item, dict) else str(item))
    ]
    prof_edu_blob = " ".join(profile_edu_strings).lower()
    res_edu_blob = " ".join(resume_edu_strings).lower()

    edu_in_resume_only = [
        s for s in resume_edu_strings
        if not any(tok in prof_edu_blob for tok in re.findall(r"[a-z0-9]{4,}", s.lower())[:2])
    ]
    edu_in_profile_only = [
        s for s in profile_edu_strings
        if s and not any(tok in res_edu_blob for tok in re.findall(r"[a-z0-9]{4,}", s.lower())[:2])
    ]

    # Experience diff
    exp_rows = list(db.scalars(select(Experience).where(Experience.user_id == user.id)).all())
    profile_exp_titles = [
        f"{ex.title} ({ex.organization})".strip() if ex.organization else ex.title
        for ex in exp_rows
    ]
    resume_exp_items = list(extracted.get("experience") or []) + list(extracted.get("projects") or [])
    resume_exp_titles = [
        (
            f"{item.get('title', '')} ({item.get('organization', '')})".strip()
            if item.get("organization")
            else str(item.get("title") or "")
        )
        if isinstance(item, dict)
        else str(item)
        for item in resume_exp_items
    ]
    resume_exp_titles = [t for t in resume_exp_titles if t]

    prof_exp_norm = {t.lower() for t in profile_exp_titles}
    res_exp_norm = {t.lower() for t in resume_exp_titles}

    return ResumeComparisonOut(
        resume_id=resume.id,
        matched_skills=matched_skills,
        resume_only_skills=resume_only_skills,
        profile_only_skills=profile_only_skills,
        education_diff={
            "resume_education": resume_edu_strings,
            "profile_education": profile_edu_strings,
            "in_resume_only": edu_in_resume_only,
            "in_profile_only": edu_in_profile_only,
        },
        experience_diff={
            "resume_entries": resume_exp_titles,
            "profile_entries": profile_exp_titles,
            "in_resume_only": [t for t in resume_exp_titles if t.lower() not in prof_exp_norm],
            "in_profile_only": [t for t in profile_exp_titles if t.lower() not in res_exp_norm],
        },
    )
