"""Structural parser for the authoritative Original_Resume.tex template."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class SkillLine:
    category: str
    items: list[str]
    trailing_break: str = r"\\[1pt]"


@dataclass
class ProjectBlock:
    id: str
    title: str
    raw_block: str
    tech_stack: list[str]
    bullets: list[str]
    github_url: str


@dataclass
class ParsedResumeTemplate:
    preamble_and_header: str
    summary_text: str
    education_block: str
    skill_lines: list[SkillLine]
    experience_block: str
    projects: list[ProjectBlock]
    achievements_block: str
    raw_tex: str = ""
    all_master_skills: set[str] = field(default_factory=set)


def parse_master_tex(tex_path: Path) -> ParsedResumeTemplate:
    """Parse Original_Resume.tex into deterministic sections preserving exact formatting."""
    raw = tex_path.read_text(encoding="utf-8")

    # Split major sections by \section*{...}
    sec_summary = _extract_between(raw, r"\section*{Professional Summary}", r"% ==================================================" + "\n% EDUCATION")
    if not sec_summary:
        sec_summary = _extract_between(raw, r"\section*{Professional Summary}", r"\section*{Education}")

    sec_education = _extract_between(raw, r"\section*{Education}", r"\section*{Technical Skills}")
    sec_skills = _extract_between(raw, r"\section*{Technical Skills}", r"\section*{Experience}")
    sec_experience = _extract_between(raw, r"\section*{Experience}", r"\section*{Projects}")
    sec_projects = _extract_between(raw, r"\section*{Projects}", r"\section*{Achievements")
    sec_achievements = _extract_between(raw, r"\section*{Achievements \& Activities}", r"\end{document}")

    # Preamble + Header up to \section*{Professional Summary}
    idx_summary = raw.find(r"\section*{Professional Summary}")
    preamble_and_header = raw[:idx_summary]

    summary_text = _strip_comment_banners(sec_summary).strip()
    education_block = _strip_comment_banners(sec_education).strip()
    experience_block = _strip_comment_banners(sec_experience).strip()
    achievements_block = _strip_comment_banners(sec_achievements).strip()

    skill_lines = _parse_skill_lines(_strip_comment_banners(sec_skills))
    all_skills = {item.strip() for sl in skill_lines for item in sl.items}

    projects = _parse_projects(_strip_comment_banners(sec_projects))

    return ParsedResumeTemplate(
        preamble_and_header=preamble_and_header,
        summary_text=summary_text,
        education_block=education_block,
        skill_lines=skill_lines,
        experience_block=experience_block,
        projects=projects,
        achievements_block=achievements_block,
        raw_tex=raw,
        all_master_skills=all_skills,
    )


def _extract_between(text: str, start_marker: str, end_marker: str) -> str:
    s_idx = text.find(start_marker)
    if s_idx == -1:
        return ""
    s_idx += len(start_marker)
    e_idx = text.find(end_marker, s_idx)
    if e_idx == -1:
        return text[s_idx:]
    return text[s_idx:e_idx]


def _strip_comment_banners(block: str) -> str:
    lines = [
        ln for ln in block.splitlines()
        if not ln.strip().startswith("% ===") and not ln.strip() in {
            "% PROFESSIONAL SUMMARY", "% EDUCATION", "% TECHNICAL SKILLS",
            "% EXPERIENCE", "% PROJECTS", "% ACHIEVEMENTS",
        }
    ]
    return "\n".join(lines).strip()


def _parse_skill_lines(skills_block: str) -> list[SkillLine]:
    result: list[SkillLine] = []
    pattern = re.compile(
        r"\\textbf\{([^:}]+):\}\s*(.+?)(\\\\\[1pt\]|$)", re.MULTILINE
    )
    for m in pattern.finditer(skills_block):
        category = m.group(1).strip()
        items_str = m.group(2).strip()
        trailing = m.group(3).strip()
        items = [x.strip() for x in items_str.split(",") if x.strip()]
        result.append(SkillLine(category=category, items=items, trailing_break=trailing))
    return result


def _parse_projects(projects_block: str) -> list[ProjectBlock]:
    chunks = re.split(r"\\vspace\{4pt\}", projects_block)
    projects: list[ProjectBlock] = []
    for chunk in chunks:
        cleaned = re.sub(r"% ---------- PROJECT \d+ ----------", "", chunk).strip()
        if not cleaned:
            continue
        url_match = re.search(r"\\href\{([^}]+)\}\s*\{([^}]+)\}", cleaned)
        github_url = url_match.group(1).strip() if url_match else ""
        title = url_match.group(2).strip() if url_match else "Project"
        tech_match = re.search(r"\\textit\{([^}]+)\}", cleaned, re.DOTALL)
        tech_stack = (
            [t.strip() for t in tech_match.group(1).replace("\n", " ").split(",") if t.strip()]
            if tech_match
            else []
        )
        bullets = _extract_itemize_bullets(cleaned)
        pid = _slugify_project_id(title)
        projects.append(
            ProjectBlock(
                id=pid,
                title=title,
                raw_block=cleaned,
                tech_stack=tech_stack,
                bullets=bullets,
                github_url=github_url,
            )
        )
    return projects


def _extract_itemize_bullets(block: str) -> list[str]:
    m = re.search(r"\\begin\{itemize\}(.*?)\\end\{itemize\}", block, re.DOTALL)
    if not m:
        return []
    inner = m.group(1).strip()
    parts = re.split(r"(?:^|\n)\s*\\item\s+", inner)
    return [p.strip() for p in parts if p.strip()]


def _slugify_project_id(title: str) -> str:
    low = title.lower()
    if "safeslicesql" in low:
        return "safeslicesql"
    if "visilite" in low:
        return "visilite"
    if "drug" in low:
        return "cold_start_dti"
    return re.sub(r"[^a-z0-9]+", "_", low).strip("_")
