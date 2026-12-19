"""Skill and project alignment matcher grounded strictly in the candidate's profile."""

from __future__ import annotations

from typing import Any

# Canonical alias mapping so synonyms (e.g. "LLMs" vs "Large Language Models") match accurately
# without ever claiming skills the candidate does not possess.
_SKILL_ALIASES: dict[str, set[str]] = {
    "large language models (llms)": {"llm", "llms", "large language model", "large language models"},
    "graph neural networks (gnns)": {"gnn", "gnns", "graph neural network", "graph neural networks"},
    "vision transformers (vit)": {"vit", "vision transformer", "vision transformers"},
    "tensorflow/keras": {"tensorflow", "keras", "tensorflow/keras"},
    "rest apis": {"rest", "rest api", "rest apis", "restful api"},
    "hugging face transformers": {"hugging face", "huggingface", "hugging face transformers"},
    "natural language processing": {"nlp", "natural language processing"},
    "nlp": {"nlp", "natural language processing"},
    "rag": {"rag", "retrieval augmented generation", "retrieval-augmented generation"},
    "data structures and algorithms": {"dsa", "data structures", "algorithms", "data structures and algorithms"},
    "object-oriented programming": {"oop", "object oriented programming", "object-oriented programming"},
    "dbms": {"dbms", "database management system", "database management"},
}


def build_candidate_skill_index(profile: dict[str, Any]) -> dict[str, str]:
    """Build normalized alias -> canonical profile skill mapping."""
    index: dict[str, str] = {}
    skills_dict = profile.get("skills", {})
    for _cat, items in skills_dict.items():
        for skill in items:
            norm = skill.strip().lower()
            index[norm] = skill
            for alias in _SKILL_ALIASES.get(norm, set()):
                index[alias] = skill
    return index


def match_skills(
    essential_skills: list[str],
    preferred_skills: list[str],
    profile: dict[str, Any],
) -> tuple[list[str], list[str], list[str], float]:
    """Compare JD essential/preferred skills against candidate profile skills.

    Returns (matching_skills, missing_essential, missing_preferred, score_0_to_100).
    """
    skill_index = build_candidate_skill_index(profile)
    matching: list[str] = []
    missing_essential: list[str] = []
    missing_preferred: list[str] = []

    def _is_known(jd_skill: str) -> str | None:
        norm = jd_skill.strip().lower()
        if norm in skill_index:
            return skill_index[norm]
        for alias_key, canonical in skill_index.items():
            if len(alias_key) >= 3 and (alias_key == norm or f" {alias_key} " in f" {norm} "):
                return canonical
        return None

    for s in essential_skills:
        matched = _is_known(s)
        if matched:
            if matched not in matching:
                matching.append(matched)
        else:
            if s not in missing_essential:
                missing_essential.append(s)

    for s in preferred_skills:
        matched = _is_known(s)
        if matched:
            if matched not in matching:
                matching.append(matched)
        else:
            if s not in missing_preferred:
                missing_preferred.append(s)

    # Calculate weighted alignment score (essential counts 2x preferred)
    ess_total = len(essential_skills)
    pref_total = len(preferred_skills)
    if ess_total == 0 and pref_total == 0:
        return matching, missing_essential, missing_preferred, 60.0

    ess_matched = ess_total - len(missing_essential)
    pref_matched = pref_total - len(missing_preferred)

    total_weight = (2.0 * ess_total) + (1.0 * pref_total)
    earned_weight = (2.0 * ess_matched) + (1.0 * pref_matched)
    raw_ratio = earned_weight / total_weight if total_weight > 0 else 0.0
    score = round(min(100.0, max(0.0, raw_ratio * 100.0)), 2)
    return matching, missing_essential, missing_preferred, score


def select_relevant_projects(
    title: str,
    domain: str,
    jd_skills: list[str],
    profile: dict[str, Any],
) -> list[str]:
    """Rank candidate's existing documented projects by relevance to the JD."""
    combined = f"{title} {domain} {' '.join(jd_skills)}".lower()
    scored: list[tuple[int, str]] = []
    for proj in profile.get("projects", []):
        hits = 0
        for tech in proj.get("tech_stack", []):
            if tech.lower() in combined:
                hits += 2
        for dom in proj.get("domains", []):
            if dom.lower() in combined:
                hits += 3
        if "gnn" in combined or "graph" in combined or "drug" in combined or "bio" in combined:
            if proj["id"] == "cold_start_dti":
                hits += 4
        if "agent" in combined or "llm" in combined or "genai" in combined or "browser" in combined or "privacy" in combined or "ocr" in combined:
            if proj["id"] == "visilite":
                hits += 4
        if "sql" in combined or "mysql" in combined or "database" in combined or "data" in combined:
            if proj["id"] == "safeslicesql":
                hits += 4
        scored.append((hits, proj["title"]))

    scored.sort(key=lambda x: x[0], reverse=True)
    return [title for _hits, title in scored]
