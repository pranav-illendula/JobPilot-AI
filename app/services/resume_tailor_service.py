"""Factual-only resume tailoring (local HF/TF-IDF RAG + optional user-key LLM) & anti-fabrication gate."""

from __future__ import annotations

import json
import re
from typing import Any

import httpx
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.ai.embeddings import EmbeddingProvider, get_embedding_provider
from app.ai.llm_gateway import (
    call_external_llm,
    generate_local_rag_tailoring,
    parse_json_response,
    strip_pii,
)
from app.core.logging import get_logger
from app.db.base import utc_now
from app.db.models import (
    CandidateProfile,
    CandidateSkill,
    Education,
    Experience,
    JobListing,
    JobSkill,
    TailoredResume,
    UploadedResume,
    User,
)
from app.schemas.resumes import TailoredResumeOut, TailorResumeRequest
from app.services.api_key_service import get_active_api_key_for_tailoring
from app.services.resume_parser_service import (
    _DATE_RANGE_RE,
    _METRIC_RE,
    canonicalize_skill_name,
    extract_skills_from_text,
    get_resume_for_user,
)

logger = get_logger("services.resume_tailor")

_YEARS_CLAIM_RE = re.compile(r"\b(\d+(?:\.\d+)?)\s*\+?\s*years?\b", re.IGNORECASE)
_AT_COMPANY_RE = re.compile(r"\b(?:at|@)\s+([A-Z][A-Za-z0-9&.\- ]{1,40})")


def to_tailored_resume_out(row: TailoredResume) -> TailoredResumeOut:
    return TailoredResumeOut(
        id=row.id,
        user_id=row.user_id,
        uploaded_resume_id=row.uploaded_resume_id,
        job_id=row.job_id,
        generation_mode=row.generation_mode,
        recommendations=list(row.recommendations_json or []),
        tailored_content=dict(row.tailored_content_json or {}),
        diff_summary=list(row.diff_summary_json or []),
        truthfulness_verified=row.truthfulness_verified,
        review_status=row.review_status,
        approved_at=row.approved_at,
        has_pdf=bool(row.pdf_path),
        has_docx=bool(row.docx_path),
        created_at=row.created_at,
    )


def _load_candidate_ground_truth(
    db: Session,
    user: User,
    uploaded_resume: UploadedResume,
) -> dict[str, Any]:
    """Assemble candidate ground-truth corpus from uploaded resume and verified DB profile."""
    profile = db.scalar(select(CandidateProfile).where(CandidateProfile.user_id == user.id))
    c_skills = list(
        db.scalars(
            select(CandidateSkill)
            .options(joinedload(CandidateSkill.skill))
            .where(CandidateSkill.user_id == user.id)
        ).all()
    )
    edu_rows = list(db.scalars(select(Education).where(Education.user_id == user.id)).all())
    exp_rows = list(db.scalars(select(Experience).where(Experience.user_id == user.id)).all())

    extracted = dict(uploaded_resume.extracted_data_json or {})
    raw_text = uploaded_resume.raw_text or ""

    # Grounded skills
    grounded_skills_lower: set[str] = set()
    grounded_skills_display: list[str] = []

    def _add_skill(name: str) -> None:
        cleaned = (name or "").strip()
        if not cleaned:
            return
        canon = canonicalize_skill_name(cleaned)
        for variant in (cleaned, canon):
            low = variant.lower()
            if low not in grounded_skills_lower:
                grounded_skills_lower.add(low)
        if canon not in grounded_skills_display:
            grounded_skills_display.append(canon)

    for sk in extracted.get("skills") or []:
        _add_skill(str(sk))
    for sk in extract_skills_from_text(raw_text):
        _add_skill(sk)
    for cs in c_skills:
        if cs.skill and cs.skill.name:
            _add_skill(cs.skill.name)
    for ex in exp_rows:
        for t in ex.tech_stack_json or []:
            _add_skill(str(t))

    # Grounded text fragments & entities
    text_parts: list[str] = [raw_text]
    companies_lower: set[str] = {str(c).strip().lower() for c in (extracted.get("companies") or []) if str(c).strip()}
    roles_lower: set[str] = {str(r).strip().lower() for r in (extracted.get("roles") or []) if str(r).strip()}
    institutions_lower: set[str] = {str(i).strip().lower() for i in (extracted.get("institutions") or []) if str(i).strip()}
    dates_lower: set[str] = {str(d).strip().lower() for d in (extracted.get("dates") or []) if str(d).strip()}

    for ex in exp_rows:
        text_parts.extend([ex.title, ex.organization, ex.start_date, ex.end_date, ex.description])
        if ex.organization and ex.organization.strip():
            companies_lower.add(ex.organization.strip().lower())
        if ex.title and ex.title.strip():
            roles_lower.add(ex.title.strip().lower())
        for d in (ex.start_date, ex.end_date):
            if d and d.strip():
                dates_lower.add(d.strip().lower())

    for ed in edu_rows:
        text_parts.extend([ed.highest_qualification, ed.degree, ed.specialization, ed.institution])
        if ed.institution and ed.institution.strip():
            institutions_lower.add(ed.institution.strip().lower())
        if ed.graduation_year:
            dates_lower.add(str(ed.graduation_year))

    if profile is not None:
        text_parts.append(profile.headline or "")
        text_parts.extend(profile.primary_domains_json or [])
        text_parts.extend(profile.secondary_domains_json or [])
        text_parts.extend(profile.custom_domains_json or [])

    ground_truth_blob = "\n".join(p for p in text_parts if p).lower()
    grounded_metrics = {m.lower() for m in _METRIC_RE.findall(ground_truth_blob)}
    for m in extracted.get("metrics") or []:
        grounded_metrics.add(str(m).strip().lower())

    grounded_years = {m.group(0).lower() for m in _YEARS_CLAIM_RE.finditer(ground_truth_blob)}
    if profile is not None and profile.experience_years > 0:
        grounded_years.add(f"{profile.experience_years} years")
        grounded_years.add(f"{profile.experience_years}+ years")

    # Build merged resume_sections for local RAG / fallback
    merged_experience = list(extracted.get("experience") or [])
    if not merged_experience:
        for ex in exp_rows:
            if ex.entry_type in {"work", "internship"}:
                merged_experience.append(
                    {
                        "title": ex.title,
                        "organization": ex.organization,
                        "dates": f"{ex.start_date} - {ex.end_date}".strip(" -"),
                        "description": ex.description,
                        "tech_stack": list(ex.tech_stack_json or []),
                    }
                )

    merged_projects = list(extracted.get("projects") or [])
    if not merged_projects:
        for ex in exp_rows:
            if ex.entry_type in {"academic_project", "personal_project", "open_source", "research"}:
                merged_projects.append(
                    {
                        "title": ex.title,
                        "description": ex.description,
                        "tech_stack": list(ex.tech_stack_json or []),
                    }
                )

    merged_education = list(extracted.get("education") or [])
    if not merged_education:
        for ed in edu_rows:
            merged_education.append(
                {
                    "degree": ed.degree or ed.highest_qualification,
                    "specialization": ed.specialization,
                    "institution": ed.institution,
                    "year": str(ed.graduation_year) if ed.graduation_year else "",
                }
            )

    resume_sections = {
        "skills": grounded_skills_display,
        "experience": merged_experience,
        "projects": merged_projects,
        "education": merged_education,
        "certifications": list(extracted.get("certifications") or []),
        "achievements": list(extracted.get("achievements") or []),
    }

    return {
        "profile": profile,
        "c_skills": c_skills,
        "edu_rows": edu_rows,
        "exp_rows": exp_rows,
        "extracted": extracted,
        "resume_sections": resume_sections,
        "grounded_skills_lower": grounded_skills_lower,
        "grounded_skills_display": grounded_skills_display,
        "ground_truth_blob": ground_truth_blob,
        "companies_lower": companies_lower,
        "roles_lower": roles_lower,
        "institutions_lower": institutions_lower,
        "dates_lower": dates_lower,
        "grounded_metrics": grounded_metrics,
        "grounded_years": grounded_years,
    }


def _item_to_text(item: Any) -> str:
    if isinstance(item, str):
        return item.strip()
    if isinstance(item, dict):
        parts: list[str] = []
        for k in ("title", "role", "organization", "company", "dates", "degree", "institution", "description", "raw"):
            val = item.get(k)
            if isinstance(val, str) and val.strip():
                parts.append(val.strip())
        bullets = item.get("bullets") or []
        if isinstance(bullets, list):
            parts.extend(str(b).strip() for b in bullets if str(b).strip())
        return " | ".join(parts)
    return str(item).strip()


def _has_ground_truth_overlap(text: str, ground_truth_blob: str) -> bool:
    """Return True if meaningful tokens/phrases from `text` exist in `ground_truth_blob`."""
    low = text.lower().strip()
    if not low:
        return False
    if low in ground_truth_blob:
        return True
    tokens = [t for t in re.findall(r"[a-z0-9]{3,}", low) if t not in {"and", "the", "for", "with", "from", "using"}]
    if not tokens:
        return False
    hits = sum(1 for t in set(tokens) if t in ground_truth_blob)
    return (hits / len(set(tokens))) >= 0.55


def verify_tailored_truthfulness(
    tailored_content: dict[str, Any],
    ground_truth: dict[str, Any],
    *,
    fallback_summary: str,
) -> tuple[dict[str, Any], list[dict[str, Any]], bool]:
    """Validate and sanitize tailored content strictly against candidate ground truth.

    Strips/reverts any ungrounded skills, companies, roles, dates, institutions,
    certifications, achievements, or numerical metrics.

    Returns `(sanitized_content, diff_violations, truthfulness_verified)`.
    """
    violations: list[dict[str, Any]] = []
    gt_blob: str = ground_truth["ground_truth_blob"]
    gt_skills: set[str] = ground_truth["grounded_skills_lower"]
    gt_metrics: set[str] = ground_truth["grounded_metrics"]
    gt_years: set[str] = ground_truth["grounded_years"]
    gt_companies: set[str] = ground_truth["companies_lower"]

    sanitized = dict(tailored_content)

    # 1. Verify prioritized_skills
    raw_skills = sanitized.get("prioritized_skills")
    if raw_skills is None:
        raw_skills = sanitized.get("skills") or []
    verified_skills: list[str] = []
    for sk in raw_skills:
        sk_str = str(sk).strip()
        if not sk_str:
            continue
        canon = canonicalize_skill_name(sk_str)
        if (
            sk_str.lower() in gt_skills
            or canon.lower() in gt_skills
            or re.search(rf"(?<![a-z0-9]){re.escape(sk_str.lower())}(?![a-z0-9])", gt_blob)
        ):
            if canon not in verified_skills:
                verified_skills.append(canon)
        else:
            violations.append(
                {
                    "field": "prioritized_skills",
                    "action": "stripped_ungrounded",
                    "value": sk_str,
                    "reason": "Skill not present in uploaded resume or verified profile.",
                }
            )
    sanitized["prioritized_skills"] = verified_skills

    # Helper to verify list entries (experience, projects, education, certifications, achievements)
    def _verify_list_field(field_name: str, items: Any, *, check_company_at: bool = True) -> list[Any]:
        if not isinstance(items, list):
            return []
        kept: list[Any] = []
        for entry in items:
            text = _item_to_text(entry)
            if not text:
                continue

            # Check explicit company mentions in dict or "@ Company"
            ungrounded_reason: str | None = None
            if isinstance(entry, dict):
                org = str(entry.get("organization") or entry.get("company") or "").strip()
                if org and org.lower() not in gt_companies and org.lower() not in gt_blob:
                    ungrounded_reason = f"Ungrounded organization '{org}'."
                role = str(entry.get("title") or entry.get("role") or "").strip()
                if not ungrounded_reason and role and not _has_ground_truth_overlap(role, gt_blob):
                    ungrounded_reason = f"Ungrounded role/title '{role}'."
                dt = str(entry.get("dates") or "").strip()
                if not ungrounded_reason and dt and dt.lower() not in gt_blob:
                    for yr in re.findall(r"\b(?:19|20)\d{2}\b", dt):
                        if yr not in gt_blob:
                            ungrounded_reason = f"Ungrounded date '{dt}'."
                            break

            if not ungrounded_reason and check_company_at:
                for m in _AT_COMPANY_RE.finditer(text):
                    cand_co = m.group(1).strip().rstrip(".,;:")
                    if cand_co.lower() not in gt_companies and cand_co.lower() not in gt_blob:
                        ungrounded_reason = f"Ungrounded company mention '{cand_co}'."
                        break

            # Check dates in free-text entry
            if not ungrounded_reason:
                for dr in _DATE_RANGE_RE.findall(text):
                    for yr in re.findall(r"\b(?:19|20)\d{2}\b", dr):
                        if yr not in gt_blob:
                            ungrounded_reason = f"Ungrounded date/year '{yr}'."
                            break
                    if ungrounded_reason:
                        break

            # Check metrics & year-of-experience claims
            if not ungrounded_reason:
                for met in _METRIC_RE.findall(text):
                    if met.lower() not in gt_metrics and met.lower() not in gt_blob:
                        ungrounded_reason = f"Ungrounded metric '{met}'."
                        break
            if not ungrounded_reason:
                for ym in _YEARS_CLAIM_RE.finditer(text):
                    if ym.group(0).lower() not in gt_years and ym.group(0).lower() not in gt_blob:
                        ungrounded_reason = f"Ungrounded experience duration '{ym.group(0)}'."
                        break

            # Check skills mentioned inside entry text
            if not ungrounded_reason:
                mentioned_skills = extract_skills_from_text(text)
                for ms in mentioned_skills:
                    if ms.lower() not in gt_skills and ms.lower() not in gt_blob:
                        ungrounded_reason = f"Ungrounded skill '{ms}' in {field_name}."
                        break

            # Check general text grounding against candidate corpus
            if not ungrounded_reason and not _has_ground_truth_overlap(text, gt_blob):
                ungrounded_reason = f"Entry in {field_name} not grounded in uploaded resume or profile."

            if ungrounded_reason:
                violations.append(
                    {
                        "field": field_name,
                        "action": "stripped_ungrounded",
                        "value": text[:200],
                        "reason": ungrounded_reason,
                    }
                )
            else:
                kept.append(entry)
        return kept

    sanitized["prioritized_experience"] = _verify_list_field(
        "prioritized_experience",
        sanitized.get("prioritized_experience")
        if sanitized.get("prioritized_experience") is not None
        else sanitized.get("experience", []),
    )
    sanitized["prioritized_projects"] = _verify_list_field(
        "prioritized_projects",
        sanitized.get("prioritized_projects")
        if sanitized.get("prioritized_projects") is not None
        else sanitized.get("projects", []),
        check_company_at=False,
    )
    sanitized["education"] = _verify_list_field(
        "education",
        sanitized.get("education", []),
        check_company_at=False,
    )
    sanitized["certifications"] = _verify_list_field(
        "certifications",
        sanitized.get("certifications", []),
        check_company_at=False,
    )
    sanitized["achievements"] = _verify_list_field(
        "achievements",
        sanitized.get("achievements", []),
        check_company_at=False,
    )

    # 2. Verify summary
    raw_summary = str(sanitized.get("summary") or "").strip()
    summary_violation_reason: str | None = None
    if raw_summary:
        for ms in extract_skills_from_text(raw_summary):
            if ms.lower() not in gt_skills and ms.lower() not in gt_blob:
                summary_violation_reason = f"Summary claimed ungrounded skill '{ms}'."
                break
        if not summary_violation_reason:
            for met in _METRIC_RE.findall(raw_summary):
                if met.lower() not in gt_metrics and met.lower() not in gt_blob:
                    summary_violation_reason = f"Summary claimed ungrounded metric '{met}'."
                    break
        if not summary_violation_reason:
            for ym in _YEARS_CLAIM_RE.finditer(raw_summary):
                if ym.group(0).lower() not in gt_years and ym.group(0).lower() not in gt_blob:
                    summary_violation_reason = f"Summary claimed ungrounded duration '{ym.group(0)}'."
                    break
        if not summary_violation_reason:
            for m in _AT_COMPANY_RE.finditer(raw_summary):
                cand_co = m.group(1).strip().rstrip(".,;:")
                if cand_co.lower() not in gt_companies and cand_co.lower() not in gt_blob:
                    summary_violation_reason = f"Summary claimed ungrounded company '{cand_co}'."
                    break

    if summary_violation_reason:
        violations.append(
            {
                "field": "summary",
                "action": "reverted_to_grounded",
                "value": raw_summary[:200],
                "reason": summary_violation_reason,
            }
        )
        sanitized["summary"] = fallback_summary
    elif not raw_summary:
        sanitized["summary"] = fallback_summary

    truthfulness_verified = len(violations) == 0
    return sanitized, violations, truthfulness_verified


def tailor_resume_for_job(
    db: Session,
    user: User,
    resume_id: str,
    req: TailorResumeRequest,
    *,
    transport: httpx.BaseTransport | None = None,
    embedding_provider: EmbeddingProvider | None = None,
) -> TailoredResumeOut:
    """Generate a factual-only tailored resume draft (`pending_review`) for a target job."""
    uploaded_resume = get_resume_for_user(db, user, resume_id)

    job = db.scalar(
        select(JobListing)
        .options(joinedload(JobListing.job_skills).joinedload(JobSkill.skill))
        .where(JobListing.id == req.job_id)
    )
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "JOB_NOT_FOUND", "message": "Target job listing not found."},
        )

    gt = _load_candidate_ground_truth(db, user, uploaded_resume)
    profile: CandidateProfile | None = gt["profile"]
    job_skills = [js.skill.name for js in job.job_skills if js.skill and js.skill.name]
    profile_summary = (
        {
            "primary_domains": list(profile.primary_domains_json or []),
            "secondary_domains": list(profile.secondary_domains_json or []),
            "headline": profile.headline,
        }
        if profile is not None
        else {}
    )

    # Always compute local RAG baseline for factual fallback summary & comparison
    local_rag = generate_local_rag_tailoring(
        job_title=job.title,
        job_description=job.description,
        job_skills=job_skills,
        resume_sections=gt["resume_sections"],
        profile_summary=profile_summary,
        embedding_provider=embedding_provider or get_embedding_provider(),
    )
    fallback_summary = local_rag["summary"]

    diff_summary: list[dict[str, Any]] = []
    recommendations: list[Any] = list(local_rag.get("recommendations") or [])

    if req.mode == "local":
        generation_mode = local_rag["generation_mode"]
        raw_tailored = {
            "summary": local_rag["summary"],
            "prioritized_skills": list(local_rag["prioritized_skills"]),
            "prioritized_experience": list(local_rag["prioritized_experience"]),
            "prioritized_projects": list(local_rag["prioritized_projects"]),
            "education": list(local_rag["education"]),
            "certifications": list(local_rag["certifications"]),
            "achievements": list(local_rag["achievements"]),
            "retrieved_highlights": list(local_rag["retrieved_highlights"]),
        }
        diff_summary.append(
            {
                "field": "prioritized_skills",
                "action": "reordered_by_jd",
                "count": len(raw_tailored["prioritized_skills"]),
                "reason": "Skills reordered to emphasize verified JD matches first.",
            }
        )
    else:
        resolved_provider, plaintext_key = get_active_api_key_for_tailoring(
            db, user.id, req.provider
        )
        generation_mode = "external_llm"

        user_pii = {
            "full_name": user.full_name,
            "email": user.email,
            "city": profile.city if profile else "",
            "location": f"{profile.city}, {profile.country}".strip(", ") if profile else "",
            "github_url": profile.github_url if profile else "",
            "linkedin_url": profile.linkedin_url if profile else "",
            "portfolio_url": profile.portfolio_url if profile else "",
            "website_url": profile.website_url if profile else "",
        }
        sanitized_resume_text = strip_pii(uploaded_resume.raw_text, user_pii=user_pii)
        sanitized_sections = json.loads(
            strip_pii(json.dumps(gt["resume_sections"], ensure_ascii=False), user_pii=user_pii)
            or "{}"
        )

        prompt = (
            "You are tailoring a candidate resume for the target job using ONLY verified facts from "
            "the PII-redacted candidate resume below. Never fabricate skills, companies, roles, "
            "dates, certifications, or metrics.\n\n"
            f"TARGET JOB TITLE: {job.title}\n"
            f"TARGET JOB SKILLS: {', '.join(job_skills)}\n"
            f"TARGET JOB DESCRIPTION:\n{job.description[:2000]}\n\n"
            f"CANDIDATE VERIFIED SKILLS: {', '.join(gt['grounded_skills_display'])}\n"
            f"CANDIDATE REDACTED RESUME:\n{sanitized_resume_text[:4500]}\n\n"
            f"STRUCTURED SECTIONS:\n{json.dumps(sanitized_sections, ensure_ascii=False)[:2500]}\n\n"
            "Return ONLY a JSON object with keys: summary (string), prioritized_skills (list of strings), "
            "prioritized_experience (list of strings), prioritized_projects (list of strings), "
            "education (list), certifications (list), achievements (list), recommendations (list of strings)."
        )

        raw_reply = call_external_llm(
            provider=resolved_provider,
            api_key=plaintext_key,
            prompt=prompt,
            transport=transport,
        )
        parsed = parse_json_response(raw_reply)
        if parsed is None:
            raw_tailored = {
                "summary": local_rag["summary"],
                "prioritized_skills": list(local_rag["prioritized_skills"]),
                "prioritized_experience": list(local_rag["prioritized_experience"]),
                "prioritized_projects": list(local_rag["prioritized_projects"]),
                "education": list(local_rag["education"]),
                "certifications": list(local_rag["certifications"]),
                "achievements": list(local_rag["achievements"]),
            }
            diff_summary.append(
                {
                    "field": "external_llm",
                    "action": "fallback_to_local_rag",
                    "reason": "External LLM did not return valid JSON; fell back to grounded local RAG.",
                }
            )
        else:
            raw_tailored = {
                "summary": str(parsed.get("summary") or local_rag["summary"]),
                "prioritized_skills": list(parsed.get("prioritized_skills") or parsed.get("skills") or local_rag["prioritized_skills"]),
                "prioritized_experience": list(parsed.get("prioritized_experience") or parsed.get("experience") or []),
                "prioritized_projects": list(parsed.get("prioritized_projects") or parsed.get("projects") or []),
                "education": list(parsed.get("education") or local_rag["education"]),
                "certifications": list(parsed.get("certifications") or local_rag["certifications"]),
                "achievements": list(parsed.get("achievements") or local_rag["achievements"]),
            }
            if isinstance(parsed.get("recommendations"), list) and parsed["recommendations"]:
                recommendations = list(parsed["recommendations"])

    sanitized_content, violations, truthfulness_verified = verify_tailored_truthfulness(
        raw_tailored,
        gt,
        fallback_summary=fallback_summary,
    )
    diff_summary.extend(violations)

    row = TailoredResume(
        user_id=user.id,
        uploaded_resume_id=uploaded_resume.id,
        job_id=job.id,
        generation_mode=generation_mode,
        recommendations_json=recommendations,
        tailored_content_json=sanitized_content,
        diff_summary_json=diff_summary,
        truthfulness_verified=truthfulness_verified,
        review_status="pending_review",
        approved_at=None,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    logger.info(
        "Created tailored resume id=%s user_id=%s job_id=%s mode=%s verified=%s",
        row.id,
        user.id,
        job.id,
        generation_mode,
        truthfulness_verified,
    )
    return to_tailored_resume_out(row)


def get_tailored_for_user(db: Session, user: User, tailored_id: str) -> TailoredResume:
    row = db.scalar(
        select(TailoredResume).where(
            TailoredResume.id == tailored_id,
            TailoredResume.user_id == user.id,
        )
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "TAILORED_RESUME_NOT_FOUND", "message": "Tailored resume not found."},
        )
    return row


def list_tailored_for_user(db: Session, user: User) -> list[TailoredResumeOut]:
    rows = list(
        db.scalars(
            select(TailoredResume)
            .where(TailoredResume.user_id == user.id)
            .order_by(TailoredResume.created_at.desc())
        ).all()
    )
    return [to_tailored_resume_out(r) for r in rows]


def review_tailored_resume(
    db: Session, user: User, tailored_id: str, action: str
) -> TailoredResumeOut:
    row = get_tailored_for_user(db, user, tailored_id)
    if action == "approve":
        row.review_status = "approved"
        row.approved_at = utc_now()
    elif action == "reject":
        row.review_status = "rejected"
        row.approved_at = None
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "INVALID_REVIEW_ACTION", "message": "Action must be 'approve' or 'reject'."},
        )
    db.commit()
    db.refresh(row)
    return to_tailored_resume_out(row)
