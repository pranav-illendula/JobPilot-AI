"""Per-user Fernet-encrypted LLM API key storage, masking, and retrieval."""

from __future__ import annotations

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.core.security import decrypt_secret, encrypt_secret, mask_api_key
from app.db.models import User, UserApiKey
from app.schemas.resumes import (
    ApiKeyDeleteResponse,
    ApiKeyListResponse,
    ApiKeyOut,
    ApiKeyUpsertRequest,
)

logger = get_logger("services.api_keys")

SUPPORTED_LLM_PROVIDERS = {"gemini", "openai", "anthropic"}


def _to_api_key_out(row: UserApiKey) -> ApiKeyOut:
    return ApiKeyOut(
        id=row.id,
        provider=row.provider,
        key_hint=row.key_hint,
        use_for_tailoring=row.use_for_tailoring,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def list_api_keys(db: Session, user: User) -> ApiKeyListResponse:
    rows = list(
        db.scalars(
            select(UserApiKey)
            .where(UserApiKey.user_id == user.id)
            .order_by(UserApiKey.provider.asc())
        ).all()
    )
    return ApiKeyListResponse(keys=[_to_api_key_out(r) for r in rows])


def upsert_api_key(db: Session, user: User, req: ApiKeyUpsertRequest) -> ApiKeyOut:
    provider = req.provider.strip().lower()
    if provider not in SUPPORTED_LLM_PROVIDERS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "UNSUPPORTED_PROVIDER",
                "message": f"Unsupported LLM provider '{req.provider}'.",
            },
        )

    encrypted = encrypt_secret(req.api_key)
    hint = mask_api_key(req.api_key)

    existing = db.scalar(
        select(UserApiKey).where(
            UserApiKey.user_id == user.id,
            UserApiKey.provider == provider,
        )
    )
    if existing is not None:
        existing.encrypted_key = encrypted
        existing.key_hint = hint
        existing.use_for_tailoring = req.use_for_tailoring
        row = existing
    else:
        row = UserApiKey(
            user_id=user.id,
            provider=provider,
            encrypted_key=encrypted,
            key_hint=hint,
            use_for_tailoring=req.use_for_tailoring,
        )
        db.add(row)

    db.commit()
    db.refresh(row)
    logger.info("Saved encrypted API key for user_id=%s provider=%s", user.id, provider)
    return _to_api_key_out(row)


def delete_api_key(db: Session, user: User, provider: str) -> ApiKeyDeleteResponse:
    clean_provider = (provider or "").strip().lower()
    if clean_provider not in SUPPORTED_LLM_PROVIDERS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "UNSUPPORTED_PROVIDER",
                "message": f"Unsupported LLM provider '{provider}'.",
            },
        )

    existing = db.scalar(
        select(UserApiKey).where(
            UserApiKey.user_id == user.id,
            UserApiKey.provider == clean_provider,
        )
    )
    if existing is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "API_KEY_NOT_FOUND",
                "message": f"No stored API key found for provider '{clean_provider}'.",
            },
        )

    db.delete(existing)
    db.commit()
    logger.info("Deleted API key for user_id=%s provider=%s", user.id, clean_provider)
    return ApiKeyDeleteResponse(deleted=True, provider=clean_provider)


def get_active_api_key_for_tailoring(
    db: Session, user_id: str, provider: str | None = None
) -> tuple[str, str]:
    """Return `(provider, decrypted_api_key)` for tailoring, or raise HTTP 400 if unconfigured."""
    stmt = select(UserApiKey).where(
        UserApiKey.user_id == user_id,
        UserApiKey.use_for_tailoring.is_(True),
    )
    if provider:
        stmt = stmt.where(UserApiKey.provider == provider.strip().lower())
    stmt = stmt.order_by(UserApiKey.updated_at.desc())

    row = db.scalar(stmt)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "EXTERNAL_LLM_NOT_CONFIGURED",
                "message": "External LLM tailoring requires an active user-supplied API key configured in Settings.",
            },
        )

    try:
        plaintext = decrypt_secret(row.encrypted_key)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "EXTERNAL_LLM_NOT_CONFIGURED",
                "message": "Stored API key could not be decrypted. Please re-save your API key.",
            },
        ) from exc

    return row.provider, plaintext
