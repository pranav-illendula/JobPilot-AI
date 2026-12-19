"""LaTeX compilation runner with error capture and safe retry."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from app.utils.logging import get_logger

logger = get_logger("resume.compiler")


class LatexCompilationError(RuntimeError):
    """Raised when pdflatex fails to compile a .tex file."""


def compile_tex_to_pdf(
    tex_path: Path,
    output_dir: Path,
    pdflatex_bin: str = "pdflatex",
    timeout_seconds: int = 45,
) -> Path:
    """Compile tex_path into a PDF in output_dir using pdflatex."""
    output_dir.mkdir(parents=True, exist_ok=True)
    exe = shutil.which(pdflatex_bin) or pdflatex_bin
    cmd = [exe]
    if "miktex" in exe.lower():
        cmd.append("--enable-installer")
    cmd.extend([
        "-interaction=nonstopmode",
        "-halt-on-error",
        f"-output-directory={output_dir}",
        str(tex_path),
    ])

    last_log = ""
    for pass_num in (1, 2):
        try:
            proc = subprocess.run(
                cmd,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
                check=False,
            )
            last_log = (proc.stdout or "") + "\n" + (proc.stderr or "")
            if proc.returncode != 0:
                raise LatexCompilationError(
                    f"pdflatex pass {pass_num} failed (exit {proc.returncode}): {last_log[-1000:]}"
                )
        except subprocess.TimeoutExpired as exc:
            raise LatexCompilationError(
                f"pdflatex timed out after {timeout_seconds}s"
            ) from exc
        except FileNotFoundError as exc:
            raise LatexCompilationError(
                f"pdflatex binary not found: {pdflatex_bin}"
            ) from exc

    pdf_path = output_dir / f"{tex_path.stem}.pdf"
    if not pdf_path.exists() or pdf_path.stat().st_size == 0:
        raise LatexCompilationError(f"Expected PDF missing or empty: {pdf_path}")

    # Clean auxiliary files (.aux, .out, .log) while keeping .tex and .pdf
    for ext in (".aux", ".out", ".log"):
        aux = output_dir / f"{tex_path.stem}{ext}"
        if aux.exists():
            try:
                aux.unlink()
            except OSError:
                pass

    return pdf_path
