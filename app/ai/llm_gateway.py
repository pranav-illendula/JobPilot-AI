"""PII-minimizing LLM gateway with local RAG tailoring and optional user-key external calls."""

from __future__ import annotations

import json
import re
from typing import Any

import httpx

from app.ai.embeddings import EmbeddingProvider, get_embedding_provider
from app.core.config import get_web_settings
from app.core.logging import get_logger

logger = get_logger("ai.llm_gateway")

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(
    r"(?<!\d)(?:\+?\d{1,3}[\s.\-]?)?(?:\(?\d{2,4}\)?[\s.\-]?)?\d{3,5}[\s.\-]?\d{4,5}(?!\d)"
)
_URL_RE = re.compile(r"(?i)\b(?:https?://|www\.)[^\s,;<>()\"']+")
_PROFILE_HANDLE_RE = re.compile(
    r"(?i)\b(?:linkedin\.com/in/|github\.com/|gitlab\.com/)[^\s,;<>()\"']+"
)
_HEADER_CONTACT_HINT_RE = re.compile(
    r"(?i)\b(email|e-mail|phone|mobile|tel|contact|address|linkedin|github|portfolio)\b"
)


def strip_pii(text: str, user_pii: dict[str, Any] | None = None) -> str:
    """Strip candidate PII (name, email, phone, URLs, top contact header lines) from text."""
    if not text:
        return ""

    lines = text.splitlines()
    # Strip top header contact lines (first 6 lines) if they carry contact/PII indicators
    cleaned_lines: list[str] = []
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if idx < 6 and stripped:
            has_contact_pattern = bool(
                _EMAIL_RE.search(stripped)
                or _URL_RE.search(stripped)
                or _PROFILE_HANDLE_RE.search(stripped)
                or _PHONE_RE.search(stripped)
                or _HEADER_CONTACT_HINT_RE.search(stripped)
            )
            if has_contact_pattern:
                continue
            # Also drop standalone name header line if matching user_pii full_name
            if user_pii and user_pii.get("full_name"):
                full_name = str(user_pii["full_name"]).strip()
                if full_name and stripped.lower() == full_name.lower():
                    continue
        cleaned_lines.append(line)

    redacted = "\n".join(cleaned_lines)

    # Mask explicit user PII fields first (longest first to avoid partial leaves)
    if user_pii:
        pii_values: list[tuple[str, str]] = []
        full_name = str(user_pii.get("full_name") or "").strip()
        if len(full_name) >= 2:
            pii_values.append((full_name, "[CANDIDATE_NAME]"))
            for part in full_name.split():
                if len(part) >= 3:
                    pii_values.append((part, "[CANDIDATE_NAME]"))
        for key, tag in (
            ("email", "[REDACTED_EMAIL]"),
            ("phone", "[REDACTED_PHONE]"),
            ("location", "[REDACTED_LOCATION]"),
            ("city", "[REDACTED_CITY]"),
            ("address", "[REDACTED_ADDRESS]"),
            ("github_url", "[REDACTED_URL]"),
            ("linkedin_url", "[REDACTED_URL]"),
            ("portfolio_url", "[REDACTED_URL]"),
            ("website_url", "[REDACTED_URL]"),
        ):
            val = user_pii.get(key)
            if isinstance(val, str) and len(val.strip()) >= 3:
                pii_values.append((val.strip(), tag))

        pii_values.sort(key=lambda item: len(item[0]), reverse=True)
        for val, tag in pii_values:
            redacted = re.sub(re.escape(val), tag, redacted, flags=re.IGNORECASE)

    # Regex scrubbing for emails, URLs, profile handles, and phone numbers
    redacted = _EMAIL_RE.sub("[REDACTED_EMAIL]", redacted)
    redacted = _URL_RE.sub("[REDACTED_URL]", redacted)
    redacted = _PROFILE_HANDLE_RE.sub("[REDACTED_URL]", redacted)
    redacted = _PHONE_RE.sub("[REDACTED_PHONE]", redacted)

    # Collapse excessive blank lines left after header removal
    redacted = re.sub(r"\n{3,}", "\n\n", redacted).strip()
    return redacted


def _collect_resume_chunks(resume_sections: dict[str, Any]) -> list[dict[str, str]]:
    """Build structured retrievable chunks from parsed resume sections."""
    chunks: list[dict[str, str]] = []
    for exp in resume_sections.get("experience", []) or []:
        if isinstance(exp, dict):
            title = str(exp.get("title") or exp.get("role") or "").strip()
            org = str(exp.get("organization") or exp.get("company") or "").strip()
            desc = str(exp.get("description") or "").strip()
            bullets = exp.get("bullets") or []
            bullet_text = " ".join(str(b).strip() for b in bullets if str(b).strip())
            text = " | ".join(p for p in (title, org, desc, bullet_text) if p)
            if text:
                chunks.append({"section": "experience", "label": title or org or "Experience", "text": text})
        elif isinstance(exp, str) and exp.strip():
            chunks.append({"section": "experience", "label": "Experience", "text": exp.strip()})

    for proj in resume_sections.get("projects", []) or []:
        if isinstance(proj, dict):
            title = str(proj.get("title") or proj.get("name") or "").strip()
            desc = str(proj.get("description") or "").strip()
            tech = " ".join(str(t).strip() for t in (proj.get("tech_stack") or []) if str(t).strip())
            text = " | ".join(p for p in (title, tech, desc) if p)
            if text:
                chunks.append({"section": "projects", "label": title or "Project", "text": text})
        elif isinstance(proj, str) and proj.strip():
            chunks.append({"section": "projects", "label": "Project", "text": proj.strip()})

    for cert in resume_sections.get("certifications", []) or []:
        text = str(cert).strip() if not isinstance(cert, dict) else str(cert.get("name") or cert).strip()
        if text:
            chunks.append({"section": "certifications", "label": text[:80], "text": text})

    for ach in resume_sections.get("achievements", []) or []:
        text = str(ach).strip() if not isinstance(ach, dict) else str(ach.get("title") or ach).strip()
        if text:
            chunks.append({"section": "achievements", "label": text[:80], "text": text})

    return chunks


def _try_local_hf_summary(prompt: str) -> str | None:
    """Optionally generate a short summary using local HF_TAILOR_MODEL if configured & cached."""
    settings = get_web_settings()
    model_id = (settings.hf_tailor_model or "").strip()
    if not model_id:
        return None
    try:
        from transformers import pipeline  # type: ignore[import-not-found]

        pipe = pipeline(
            "text2text-generation",
            model=model_id,
            local_files_only=settings.hf_local_files_only,
        )
        out = pipe(prompt[:1024], max_new_tokens=160, do_sample=False)
        if out and isinstance(out, list) and isinstance(out[0], dict):
            text = str(out[0].get("generated_text") or "").strip()
            return text or None
    except Exception as exc:
        logger.info("Local HF tailor model unavailable (%s); using deterministic RAG.", type(exc).__name__)
    return None


def generate_local_rag_tailoring(
    job_title: str,
    job_description: str,
    job_skills: list[str],
    resume_sections: dict[str, Any],
    profile_summary: dict[str, Any] | None = None,
    embedding_provider: EmbeddingProvider | None = None,
) -> dict[str, Any]:
    """Retrieve relevant resume items via embeddings and build a factual-only tailored draft."""
    provider = embedding_provider or get_embedding_provider()
    query = f"{job_title}\n{' '.join(job_skills)}\n{job_description[:1500]}".strip()

    chunks = _collect_resume_chunks(resume_sections)
    chunk_texts = [c["text"] for c in chunks]
    ranked = provider.rank_chunks(query, chunk_texts, top_k=min(6, len(chunk_texts) or 1))

    prioritized_experience: list[str] = []
    prioritized_projects: list[str] = []
    retrieved_highlights: list[dict[str, Any]] = []

    for idx, score, text in ranked:
        meta = chunks[idx]
        retrieved_highlights.append(
            {"section": meta["section"], "label": meta["label"], "score": score, "text": text}
        )
        if meta["section"] == "experience":
            prioritized_experience.append(text)
        elif meta["section"] == "projects":
            prioritized_projects.append(text)

    resume_skills = [
        str(s).strip()
        for s in (resume_sections.get("skills") or [])
        if str(s).strip()
    ]
    jd_skills_lower = {s.strip().lower() for s in job_skills if s and s.strip()}
    matched_skills = [s for s in resume_skills if s.lower() in jd_skills_lower]
    other_skills = [s for s in resume_skills if s.lower() not in jd_skills_lower]
    ordered_skills = matched_skills + other_skills
    missing_skills = [
        s for s in job_skills if s.strip() and s.strip().lower() not in {r.lower() for r in resume_skills}
    ]

    # Deterministic factual summary grounded strictly in candidate's own skills/domains
    domains = []
    if profile_summary:
        domains = list(profile_summary.get("primary_domains") or []) + list(
            profile_summary.get("secondary_domains") or []
        )
    focus_skills = ", ".join(ordered_skills[:6]) if ordered_skills else "software engineering"
    domain_phrase = f" specializing in {', '.join(domains[:2])}" if domains else ""
    summary_text = (
        f"Candidate targeting {job_title}{domain_phrase}, with verified hands-on experience in "
        f"{focus_skills}."
    )

    hf_prompt = (
        f"Summarize candidate fit factually for {job_title} using only these verified skills "
        f"({focus_skills}) and highlights: {' ; '.join(prioritized_projects[:2] + prioritized_experience[:2])}"
    )
    hf_summary = _try_local_hf_summary(hf_prompt)
    mode = "local_hf_rag" if provider.active_backend == "hf" or hf_summary else "local_tfidf_rag"
    if hf_summary:
        summary_text = hf_summary

    recommendations: list[str] = []
    if matched_skills:
        recommendations.append(
            f"Lead your skills and summary sections with verified matching skills: {', '.join(matched_skills[:6])}."
        )
    if retrieved_highlights:
        top_labels = [h["label"] for h in retrieved_highlights[:3]]
        recommendations.append(
            f"Feature your most relevant existing items near the top: {', '.join(top_labels)}."
        )
    if missing_skills:
        recommendations.append(
            f"Do not fabricate missing JD skills ({', '.join(missing_skills[:5])}); prepare or build verifiable projects if needed."
        )

    return {
        "generation_mode": mode,
        "summary": summary_text,
        "prioritized_skills": ordered_skills,
        "prioritized_experience": prioritized_experience,
        "prioritized_projects": prioritized_projects,
        "education": list(resume_sections.get("education") or []),
        "certifications": list(resume_sections.get("certifications") or []),
        "achievements": list(resume_sections.get("achievements") or []),
        "retrieved_highlights": retrieved_highlights,
        "recommendations": recommendations,
    }


def call_external_llm(
    provider: str,
    api_key: str,
    prompt: str,
    system_prompt: str | None = None,
    temperature: float = 0.2,
    timeout_seconds: float = 30.0,
    transport: httpx.BaseTransport | None = None,
) -> str:
    """Invoke an external user-keyed LLM provider (`gemini`, `openai`, `anthropic`) safely.

    Never logs API keys or PII.
    """
    clean_provider = (provider or "").strip().lower()
    clean_key = (api_key or "").strip()
    if not clean_key:
        raise ValueError("API key is required for external LLM call.")

    sys_msg = system_prompt or (
        "You are a factual career assistant. Only use facts explicitly present in the provided "
        "candidate context. Never invent skills, companies, roles, dates, or metrics."
    )

    if clean_provider == "gemini":
        if transport is None:
            try:
                from google import genai  # type: ignore[import-not-found]
                from google.genai import types  # type: ignore[import-not-found]

                client = genai.Client(api_key=clean_key)
                response = client.models.generate_content(
                    model="gemini-2.5-flash",
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=sys_msg,
                        temperature=temperature,
                    ),
                )
                return (response.text or "").strip()
            except Exception as exc:
                logger.warning("Gemini SDK call failed (%s)", type(exc).__name__)
                raise RuntimeError(f"Gemini request failed: {type(exc).__name__}") from exc

        url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"
        payload = {
            "systemInstruction": {"parts": [{"text": sys_msg}]},
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": temperature},
        }
        with httpx.Client(timeout=timeout_seconds, transport=transport) as client:
            resp = client.post(url, headers={"x-goog-api-key": clean_key}, json=payload)
            resp.raise_for_status()
            data = resp.json()
        candidates = data.get("candidates") or []
        if not candidates:
            return ""
        parts = candidates[0].get("content", {}).get("parts") or []
        return "".join(str(p.get("text") or "") for p in parts).strip()

    if clean_provider == "openai":
        url = "https://api.openai.com/v1/chat/completions"
        payload = {
            "model": "gpt-4o-mini",
            "temperature": temperature,
            "messages": [
                {"role": "system", "content": sys_msg},
                {"role": "user", "content": prompt},
            ],
        }
        with httpx.Client(timeout=timeout_seconds, transport=transport) as client:
            resp = client.post(
                url,
                headers={"Authorization": f"Bearer {clean_key}"},
                json=payload,
            )
            resp.raise_for_status()
            data = resp.json()
        choices = data.get("choices") or []
        if not choices:
            return ""
        return str(choices[0].get("message", {}).get("content") or "").strip()

    if clean_provider == "anthropic":
        url = "https://api.anthropic.com/v1/messages"
        payload = {
            "model": "claude-3-5-haiku-latest",
            "max_tokens": 1200,
            "temperature": temperature,
            "system": sys_msg,
            "messages": [{"role": "user", "content": prompt}],
        }
        with httpx.Client(timeout=timeout_seconds, transport=transport) as client:
            resp = client.post(
                url,
                headers={
                    "x-api-key": clean_key,
                    "anthropic-version": "2023-06-01",
                },
                json=payload,
            )
            resp.raise_for_status()
            data = resp.json()
        content = data.get("content") or []
        if not content:
            return ""
        return "".join(str(block.get("text") or "") for block in content if isinstance(block, dict)).strip()

    raise ValueError(f"Unsupported LLM provider: {provider}")


def parse_json_response(raw_text: str) -> dict[str, Any] | None:
    """Safely parse a JSON object from an LLM response string."""
    if not raw_text:
        return None
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.IGNORECASE | re.DOTALL).strip()
    try:
        parsed = json.loads(cleaned)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if not m:
            return None
        try:
            parsed = json.loads(m.group(0))
            return parsed if isinstance(parsed, dict) else None
        except json.JSONDecodeError:
            return None
