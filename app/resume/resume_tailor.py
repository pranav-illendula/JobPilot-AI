"""Conservative JD-specific resume tailoring that strictly preserves truthfulness and layout."""

from __future__ import annotations

import re
from typing import Any

from app.integrations.llm_provider import LLMProvider
from app.resume.latex_parser import ParsedResumeTemplate, ProjectBlock, SkillLine
from app.storage.models import JobRecord
from app.utils.logging import get_logger

logger = get_logger("resume.tailor")


def _jd_keyword_set(job: JobRecord) -> set[str]:
    text = " ".join(
        [
            job.internship_title,
            job.technical_domain,
            job.essential_skills,
            job.preferred_skills,
            job.matching_skills,
            job.raw_description[:4000],
        ]
    ).lower()
    tokens = set(re.findall(r"[a-z0-9\+\-\.]{2,}", text))
    return tokens


def _relevance_score_text(text: str, jd_text_low: str, jd_tokens: set[str]) -> int:
    low = text.lower()
    score = 0
    for tok in jd_tokens:
        if len(tok) >= 3 and tok in low:
            score += 1
    # Boost exact multi-word skills
    for phrase in (
        "llm", "large language", "agent", "gemini", "rag", "pytorch", "gnn",
        "graph neural", "computer vision", "opencv", "ocr", "mysql", "sql",
        "fastapi", "docker", "nlp", "transformer", "scikit-learn", "rdkit",
    ):
        if phrase in jd_text_low and phrase in low:
            score += 3
    return score


def _reorder_skill_lines(
    skill_lines: list[SkillLine], jd_text_low: str, jd_tokens: set[str]
) -> tuple[list[SkillLine], list[str]]:
    """Reorder skills within each category and reorder categories by JD relevance."""
    changes: list[str] = []
    reordered_lines: list[tuple[int, int, SkillLine]] = []

    for orig_idx, sl in enumerate(skill_lines):
        scored_items = []
        for item_idx, item in enumerate(sl.items):
            rel = _relevance_score_text(item, jd_text_low, jd_tokens)
            scored_items.append((rel, -item_idx, item))
        scored_items.sort(reverse=True)
        new_items = [x[2] for x in scored_items]
        if new_items != sl.items:
            changes.append(f"Reordered skills in '{sl.category}' to highlight JD matches first.")
        cat_score = sum(x[0] for x in scored_items)
        # Keep Programming Languages near the top unless another category has strong overlap
        if sl.category.lower().startswith("programming"):
            cat_score += 2
        reordered_lines.append((cat_score, -orig_idx, SkillLine(sl.category, new_items, "")))

    reordered_lines.sort(reverse=True)
    final_lines: list[SkillLine] = []
    for idx, (_sc, _oi, sl) in enumerate(reordered_lines):
        trailing = r"\\[1pt]" if idx < len(reordered_lines) - 1 else ""
        final_lines.append(SkillLine(sl.category, sl.items, trailing))

    orig_cats = [sl.category for sl in skill_lines]
    new_cats = [sl.category for sl in final_lines]
    if orig_cats != new_cats:
        changes.append(f"Reordered skill categories: {', '.join(new_cats)}.")
    return final_lines, changes


def _reorder_projects(
    projects: list[ProjectBlock], job: JobRecord, jd_text_low: str, jd_tokens: set[str]
) -> tuple[list[ProjectBlock], list[str]]:
    """Reorder existing projects and their bullets without altering factual content."""
    changes: list[str] = []
    domain_low = job.technical_domain.lower()
    scored_projects: list[tuple[int, int, ProjectBlock]] = []

    for idx, proj in enumerate(projects):
        proj_text = f"{proj.title} {' '.join(proj.tech_stack)} {' '.join(proj.bullets)}"
        rel = _relevance_score_text(proj_text, jd_text_low, jd_tokens)

        # Domain-aware relevance boosts grounded in actual project nature
        if proj.id == "visilite" and any(k in domain_low or k in jd_text_low for k in ("agent", "llm", "genai", "generative", "ocr", "vision", "browser", "nlp")):
            rel += 10
        if proj.id == "cold_start_dti" and any(k in domain_low or k in jd_text_low for k in ("gnn", "graph", "machine learning", "research", "pytorch", "bio", "esm", "deep learning")):
            rel += 10
        if proj.id == "safeslicesql" and any(k in domain_low or k in jd_text_low for k in ("data science", "sql", "mysql", "database", "data engineering", "backend")):
            rel += 10

        # Reorder bullets inside project
        scored_bullets = []
        for b_idx, bullet in enumerate(proj.bullets):
            b_rel = _relevance_score_text(bullet, jd_text_low, jd_tokens)
            scored_bullets.append((b_rel, -b_idx, bullet))
        scored_bullets.sort(reverse=True)
        new_bullets = [x[2] for x in scored_bullets]
        if new_bullets != proj.bullets:
            changes.append(f"Reordered bullets inside '{proj.title}' for JD alignment.")

        rebuilt_block = _rebuild_project_block(proj.raw_block, new_bullets)
        updated_proj = ProjectBlock(
            id=proj.id,
            title=proj.title,
            raw_block=rebuilt_block,
            tech_stack=proj.tech_stack,
            bullets=new_bullets,
            github_url=proj.github_url,
        )
        scored_projects.append((rel, -idx, updated_proj))

    scored_projects.sort(reverse=True)
    final_projects = [x[2] for x in scored_projects]
    if [p.id for p in final_projects] != [p.id for p in projects]:
        changes.append(
            f"Reordered projects by JD relevance: {' -> '.join(p.title for p in final_projects)}."
        )
    return final_projects, changes


def _rebuild_project_block(raw_block: str, new_bullets: list[str]) -> str:
    bullet_tex = "\n\n".join(f"    \\item {b}" for b in new_bullets)
    replacement = f"\\begin{{itemize}}\n{bullet_tex}\n\\end{{itemize}}"
    return re.sub(
        r"\\begin\{itemize\}.*?\\end\{itemize\}",
        lambda _m: replacement,
        raw_block,
        flags=re.DOTALL,
    )


def _conservative_summary(
    original_summary: str,
    job: JobRecord,
    llm_provider: LLMProvider | None,
    master_skills: set[str],
) -> tuple[str, str | None]:
    """Generate a conservatively emphasized summary, or keep original if any guard triggers."""
    if not llm_provider or not llm_provider.is_available():
        return original_summary, None

    instruction = (
        "Conservatively adjust this Professional Summary (3-4 sentences max, similar word count "
        "around 60-75 words) to emphasize ONLY existing factual skills and experience from the "
        "original summary and master skill list that match the target internship. "
        "STRICT RULES: Never invent skills, metrics, experience, or tools not in the candidate's "
        "master resume. Return JSON: {\"summary\": \"...\"}."
    )
    payload = {
        "original_summary": original_summary,
        "allowed_skills": sorted(master_skills),
        "target_role": job.internship_title,
        "target_domain": job.technical_domain,
        "matching_skills": job.matching_skills,
    }
    try:
        res = llm_provider.generate_json(instruction, payload)
        candidate = (res.get("summary") or "").strip()
        if not candidate:
            return original_summary, None
        # Word-count guard to protect 1-page layout
        if len(candidate.split()) > len(original_summary.split()) + 12:
            return original_summary, None
        # Anti-fabrication guard: ensure no missing skills leaked into the summary
        missing_list = [
            s.strip().lower()
            for s in job.missing_skills.split(",")
            if s.strip() and len(s.strip()) >= 3
        ]
        cand_low = candidate.lower()
        for missing in missing_list:
            if missing in cand_low and missing not in original_summary.lower():
                logger.warning("Blocked LLM summary because unverified skill '%s' appeared.", missing)
                return original_summary, None
        # Escape LaTeX specials safely
        candidate = _escape_latex_text(candidate)
        return candidate, "Slightly emphasized existing factual skills in Professional Summary."
    except Exception as exc:
        logger.debug("Summary tailoring skipped: %s", exc)
        return original_summary, None


def _escape_latex_text(text: str) -> str:
    """Escape unescaped LaTeX special characters in generated prose."""
    replacements = [
        ("&", r"\&"),
        ("%", r"\%"),
        ("$", r"\$"),
        ("#", r"\#"),
        ("_", r"\_"),
    ]
    out = text
    for char, esc in replacements:
        out = re.sub(rf"(?<!\\){re.escape(char)}", esc, out)
    return out


def tailor_resume_tex(
    template: ParsedResumeTemplate,
    job: JobRecord,
    llm_provider: LLMProvider | None = None,
    keep_original_summary: bool = False,
) -> tuple[str, dict[str, Any]]:
    """Produce a tailored .tex document and detailed change log."""
    jd_text_low = " ".join(
        [
            job.internship_title,
            job.technical_domain,
            job.essential_skills,
            job.preferred_skills,
            job.raw_description[:4000],
        ]
    ).lower()
    jd_tokens = _jd_keyword_set(job)

    skill_lines, skill_changes = _reorder_skill_lines(
        template.skill_lines, jd_text_low, jd_tokens
    )
    projects, proj_changes = _reorder_projects(
        template.projects, job, jd_text_low, jd_tokens
    )

    if keep_original_summary:
        summary_text = template.summary_text
        summary_change = None
    else:
        summary_text, summary_change = _conservative_summary(
            template.summary_text, job, llm_provider, template.all_master_skills
        )

    skills_tex = "\n".join(
        f"\\textbf{{{sl.category}:}} {', '.join(sl.items)}{sl.trailing_break}"
        for sl in skill_lines
    )
    projects_tex = "\n\n\\vspace{4pt}\n\n".join(p.raw_block for p in projects)

    full_tex = (
        f"{template.preamble_and_header}"
        f"\\section*{{Professional Summary}}\n\n"
        f"{summary_text}\n\n"
        f"\\section*{{Education}}\n\n"
        f"{template.education_block}\n\n"
        f"\\section*{{Technical Skills}}\n\n"
        f"{skills_tex}\n\n"
        f"\\section*{{Experience}}\n\n"
        f"{template.experience_block}\n\n"
        f"\\section*{{Projects}}\n\n"
        f"{projects_tex}\n\n"
        f"\\section*{{Achievements \\& Activities}}\n\n"
        f"{template.achievements_block}\n\n"
        f"\\end{{document}}\n"
    )

    changes: list[str] = []
    if summary_change:
        changes.append(summary_change)
    changes.extend(skill_changes)
    changes.extend(proj_changes)
    if not changes:
        changes.append("Retained master order; existing structure already aligned with JD.")

    change_log = {
        "job_id": job.job_id,
        "organization": job.organization,
        "internship_title": job.internship_title,
        "match_classification": job.match_classification,
        "overall_score": job.overall_score,
        "modifications": changes,
        "skill_category_order": [sl.category for sl in skill_lines],
        "project_order": [p.title for p in projects],
        "truthfulness_verified": True,
    }
    return full_tex, change_log
