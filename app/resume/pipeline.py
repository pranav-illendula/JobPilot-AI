"""End-to-end resume generation pipeline with validation and retry."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.integrations.llm_provider import LLMProvider
from app.resume.change_logger import build_resume_basename, save_change_log
from app.resume.latex_compiler import LatexCompilationError, compile_tex_to_pdf
from app.resume.latex_parser import parse_master_tex
from app.resume.pdf_validator import PdfValidationResult, validate_resume_pdf
from app.resume.resume_tailor import tailor_resume_tex
from app.storage.models import JobRecord, MatchClassification
from app.utils.logging import get_logger

logger = get_logger("resume.pipeline")


@dataclass
class GeneratedResumeArtifacts:
    job_id: str
    basename: str
    tex_path: Path
    pdf_path: Path | None
    changelog_path: Path
    validation: PdfValidationResult | None
    change_log: dict[str, Any]
    success: bool
    error: str = ""


class ResumePipeline:
    """Generates, compiles, and validates tailored resumes for qualifying opportunities."""

    def __init__(
        self,
        master_tex_path: Path,
        output_root: Path,
        llm_provider: LLMProvider | None = None,
        pdflatex_binary: str = "pdflatex",
        timeout_seconds: int = 45,
    ) -> None:
        self.master_tex_path = master_tex_path
        self.output_root = output_root
        self.llm_provider = llm_provider
        self.pdflatex_binary = pdflatex_binary
        self.timeout_seconds = timeout_seconds
        self.template = parse_master_tex(master_tex_path)

    @staticmethod
    def is_eligible_for_resume(job: JobRecord) -> bool:
        """Generate PDFs ONLY for Strong Matches and Stretch Opportunities."""
        return job.match_classification in {
            MatchClassification.STRONG_MATCH.value,
            MatchClassification.STRETCH_OPPORTUNITY.value,
        }

    def generate_for_job(self, job: JobRecord) -> GeneratedResumeArtifacts:
        basename = build_resume_basename(job.organization, job.internship_title)
        job_dir = self.output_root / job.job_id
        job_dir.mkdir(parents=True, exist_ok=True)
        tex_path = job_dir / f"{basename}.tex"

        # Attempt 1: Full conservative tailoring
        tex_content, change_log = tailor_resume_tex(
            self.template, job, llm_provider=self.llm_provider, keep_original_summary=False
        )
        tex_path.write_text(tex_content, encoding="utf-8")
        changelog_path = save_change_log(change_log, job_dir, basename)

        try:
            pdf_path = compile_tex_to_pdf(
                tex_path, job_dir, self.pdflatex_binary, self.timeout_seconds
            )
            validation = validate_resume_pdf(pdf_path)
            if validation.valid:
                return GeneratedResumeArtifacts(
                    job_id=job.job_id,
                    basename=basename,
                    tex_path=tex_path,
                    pdf_path=pdf_path,
                    changelog_path=changelog_path,
                    validation=validation,
                    change_log=change_log,
                    success=True,
                )
            logger.warning(
                "PDF validation issues for %s (%s); retrying with original summary.",
                job.job_id,
                validation.issues,
            )
        except LatexCompilationError as exc:
            logger.warning(
                "LaTeX compilation failed for %s: %s; retrying with deterministic template.",
                job.job_id,
                exc,
            )

        # Attempt 2: Deterministic fallback keeping original summary verbatim
        tex_content, change_log = tailor_resume_tex(
            self.template, job, llm_provider=None, keep_original_summary=True
        )
        tex_path.write_text(tex_content, encoding="utf-8")
        changelog_path = save_change_log(change_log, job_dir, basename)
        try:
            pdf_path = compile_tex_to_pdf(
                tex_path, job_dir, self.pdflatex_binary, self.timeout_seconds
            )
            validation = validate_resume_pdf(pdf_path)
            if not validation.valid:
                # Never publish a broken/invalid PDF
                if pdf_path.exists():
                    pdf_path.unlink()
                return GeneratedResumeArtifacts(
                    job_id=job.job_id,
                    basename=basename,
                    tex_path=tex_path,
                    pdf_path=None,
                    changelog_path=changelog_path,
                    validation=validation,
                    change_log=change_log,
                    success=False,
                    error=f"PDF validation failed: {validation.issues}",
                )
            return GeneratedResumeArtifacts(
                job_id=job.job_id,
                basename=basename,
                tex_path=tex_path,
                pdf_path=pdf_path,
                changelog_path=changelog_path,
                validation=validation,
                change_log=change_log,
                success=True,
            )
        except LatexCompilationError as exc:
            return GeneratedResumeArtifacts(
                job_id=job.job_id,
                basename=basename,
                tex_path=tex_path,
                pdf_path=None,
                changelog_path=changelog_path,
                validation=None,
                change_log=change_log,
                success=False,
                error=str(exc),
            )
