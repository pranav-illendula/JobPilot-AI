"""Resume upload, profile comparison, factual tailoring, review/approval, and PDF/DOCX export endpoints."""

from __future__ import annotations

import httpx
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api.v1.deps import get_current_user, require_onboarded
from app.core.rate_limit import rate_limit_api
from app.db.models import User
from app.db.session import get_db
from app.schemas.resumes import (
    ResumeComparisonOut,
    ResumeDeleteResponse,
    ResumeListResponse,
    TailoredResumeOut,
    TailorResumeRequest,
    TailorReviewRequest,
    UploadedResumeOut,
)
from app.services.resume_export_service import export_tailored_resume
from app.services.resume_parser_service import (
    compare_resume_with_profile,
    delete_resume_for_user,
    get_resume_for_user,
    list_resumes,
    parse_and_store_resume,
    to_uploaded_resume_out,
)
from app.services.resume_tailor_service import (
    list_tailored_for_user,
    review_tailored_resume,
    tailor_resume_for_job,
)

router = APIRouter(prefix="/resumes", tags=["resumes"], dependencies=[Depends(rate_limit_api)])


def get_llm_transport() -> httpx.BaseTransport | None:
    """Optional httpx transport provider for deterministic external LLM testing."""
    return None


@router.post("/upload", response_model=UploadedResumeOut, status_code=status.HTTP_201_CREATED)
def upload_resume(
    consent_accepted: bool = Form(...),
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UploadedResumeOut:
    # Enforce explicit consent BEFORE reading, storing, or parsing file bytes
    if consent_accepted is not True:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "CONSENT_REQUIRED",
                "message": "Explicit candidate consent is required before uploading or parsing a resume.",
            },
        )
    content = file.file.read()
    return parse_and_store_resume(
        db,
        current_user,
        filename=file.filename or "resume",
        content=content,
        consent_accepted=consent_accepted,
    )


@router.get("", response_model=ResumeListResponse)
def get_my_resumes(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ResumeListResponse:
    return list_resumes(db, current_user)


@router.get("/tailored", response_model=list[TailoredResumeOut])
def get_my_tailored_resumes(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[TailoredResumeOut]:
    return list_tailored_for_user(db, current_user)


@router.get("/{resume_id}", response_model=UploadedResumeOut)
def get_my_resume(
    resume_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UploadedResumeOut:
    row = get_resume_for_user(db, current_user, resume_id)
    return to_uploaded_resume_out(row)


@router.delete("/{resume_id}", response_model=ResumeDeleteResponse)
def delete_my_resume(
    resume_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ResumeDeleteResponse:
    return delete_resume_for_user(db, current_user, resume_id)


@router.get("/{resume_id}/compare", response_model=ResumeComparisonOut)
def compare_my_resume(
    resume_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ResumeComparisonOut:
    return compare_resume_with_profile(db, current_user, resume_id)


@router.post("/{resume_id}/tailor", response_model=TailoredResumeOut, status_code=status.HTTP_201_CREATED)
def tailor_my_resume(
    resume_id: str,
    req: TailorResumeRequest,
    current_user: User = Depends(require_onboarded),
    db: Session = Depends(get_db),
    transport: httpx.BaseTransport | None = Depends(get_llm_transport),
) -> TailoredResumeOut:
    return tailor_resume_for_job(db, current_user, resume_id, req, transport=transport)


@router.post("/tailored/{tailored_id}/review", response_model=TailoredResumeOut)
def review_my_tailored_resume(
    tailored_id: str,
    req: TailorReviewRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TailoredResumeOut:
    return review_tailored_resume(db, current_user, tailored_id, req.action)


@router.get("/tailored/{tailored_id}/download")
def download_my_tailored_resume(
    tailored_id: str,
    format: str = Query(default="pdf", pattern="^(pdf|docx)$"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FileResponse:
    output_path, media_type, download_filename = export_tailored_resume(
        db, current_user, tailored_id, format
    )
    return FileResponse(
        path=str(output_path),
        media_type=media_type,
        filename=download_filename,
    )
