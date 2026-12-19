"""Acceptance tests for LaTeX parsing, conservative tailoring, anti-fabrication, and PDF validation."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from app.config.settings import PROJECT_ROOT
from app.resume.latex_parser import parse_master_tex
from app.resume.pipeline import ResumePipeline
from app.resume.resume_tailor import tailor_resume_tex
from app.storage.models import JobRecord, MatchClassification

MASTER_TEX = PROJECT_ROOT / "templates" / "Original_Resume.tex"


def _sample_job(domain: str, title: str, essential: str, missing: str = "") -> JobRecord:
    return JobRecord(
        job_id="JOB-TEST0001",
        organization="Sarvam AI",
        internship_title=title,
        technical_domain=domain,
        essential_skills=essential,
        matching_skills=essential,
        missing_skills=missing,
        overall_score=84.0,
        match_classification=MatchClassification.STRONG_MATCH.value,
        raw_description=f"Looking for {title} experienced in {essential}.",
    )


def test_master_tex_parsing_and_conservative_reordering() -> None:
    template = parse_master_tex(MASTER_TEX)
    assert len(template.skill_lines) == 6
    assert len(template.projects) == 3
    assert "Python" in template.all_master_skills
    assert "PyTorch Geometric" in template.all_master_skills

    # GNN / Research job should prioritize Cold-Start DTI project
    gnn_job = _sample_job(
        "Artificial Intelligence / Machine Learning",
        "GNN Drug Discovery Research Intern",
        "Python, PyTorch, PyTorch Geometric, RDKit, ESM-2",
        missing="Kubernetes, AWS",
    )
    tex_gnn, log_gnn = tailor_resume_tex(template, gnn_job, llm_provider=None)
    assert "Cold-Start" in log_gnn["project_order"][0]
    assert "Feb 2026 -- Jun 2026" in tex_gnn
    assert "Kubernetes" not in tex_gnn
    assert "AWS" not in tex_gnn

    # GenAI / Agent job should prioritize VisiLite project
    agent_job = _sample_job(
        "AI Agents",
        "AI Browser Agent Intern",
        "Python, FastAPI, LLMs, AI Agents, OCR, Docker Compose",
        missing="LangChain",
    )
    tex_agent, log_agent = tailor_resume_tex(template, agent_job, llm_provider=None)
    assert "VisiLite" in log_agent["project_order"][0]
    assert "LangChain" not in tex_agent


def test_resume_eligibility_gating(tmp_path: Path) -> None:
    pipe = ResumePipeline(MASTER_TEX, tmp_path)
    low_job = JobRecord(
        job_id="JOB-LOW",
        organization="Foo",
        internship_title="Intern",
        overall_score=40.0,
        match_classification=MatchClassification.LOW_MATCH.value,
    )
    inelig_job = JobRecord(
        job_id="JOB-INELIG",
        organization="Bar",
        internship_title="Intern",
        overall_score=90.0,
        match_classification=MatchClassification.INELIGIBLE.value,
    )
    strong_job = _sample_job("Generative AI / LLMs", "GenAI Intern", "Python, Gemini API")
    assert pipe.is_eligible_for_resume(low_job) is False
    assert pipe.is_eligible_for_resume(inelig_job) is False
    assert pipe.is_eligible_for_resume(strong_job) is True


def test_real_latex_compilation_and_pdf_validation(tmp_path: Path) -> None:
    if not shutil.which("pdflatex"):
        pytest.skip("pdflatex not installed in PATH")

    pipe = ResumePipeline(MASTER_TEX, tmp_path)
    job = _sample_job(
        "Generative AI / LLMs",
        "Generative AI Intern",
        "Python, FastAPI, Large Language Models, Gemini API, RAG",
    )
    artifacts = pipe.generate_for_job(job)
    assert artifacts.success is True, f"Compilation/validation failed: {artifacts.error}"
    assert artifacts.pdf_path is not None and artifacts.pdf_path.exists()
    assert artifacts.tex_path.exists()
    assert artifacts.changelog_path.exists()
    assert artifacts.validation is not None
    assert artifacts.validation.valid is True
    assert artifacts.validation.page_count == 1
    assert artifacts.validation.link_count >= 5
