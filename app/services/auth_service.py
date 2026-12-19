"""Authentication, token revocation, optional OAuth2, and user account deletion services."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import shutil
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import urlencode

import httpx
from fastapi import HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import get_web_settings
from app.core.logging import get_logger
from app.core.security import create_access_token, hash_password, verify_password
from app.db.base import utc_now
from app.db.models import (
    CandidateProfile,
    NotificationPreference,
    OnboardingResponse,
    Preference,
    RevokedToken,
    User,
)
from app.schemas.auth import (
    AuthTokenResponse,
    DeleteAccountRequest,
    LoginRequest,
    RegisterRequest,
    UserOut,
)

logger = get_logger("services.auth")

SUPPORTED_OAUTH_PROVIDERS = {"google", "github"}
OAUTH_STATE_MAX_AGE_SECONDS = 600


def create_oauth_state(provider: str) -> str:
    """Create a short-lived, provider-bound, signed OAuth state value."""
    settings = get_web_settings()
    payload = f"{provider}.{int(time.time())}.{secrets.token_urlsafe(24)}"
    signature = hmac.new(
        settings.jwt_secret_key.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    return base64.urlsafe_b64encode(f"{payload}.{signature}".encode("ascii")).decode("ascii").rstrip("=")


def validate_oauth_state(provider: str, state: str | None) -> bool:
    """Verify OAuth state signature, provider binding, and short lifetime."""
    if not state:
        return False
    settings = get_web_settings()
    try:
        padded = state + "=" * (-len(state) % 4)
        decoded = base64.urlsafe_b64decode(padded.encode("ascii")).decode("ascii")
        state_provider, issued_text, nonce, signature = decoded.split(".", maxsplit=3)
        issued_at = int(issued_text)
    except (ValueError, UnicodeError):
        return False

    payload = f"{state_provider}.{issued_text}.{nonce}"
    expected = hmac.new(
        settings.jwt_secret_key.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    age = int(time.time()) - issued_at
    return (
        state_provider == provider.strip().lower()
        and 0 <= age <= OAUTH_STATE_MAX_AGE_SECONDS
        and hmac.compare_digest(signature, expected)
    )


@dataclass
class OAuthUserInfo:
    provider: str
    subject: str
    email: str
    full_name: str = ""
    email_verified: bool = True


class OAuthProviderService:
    """Optional OAuth2 provider abstraction; returns 501 when unconfigured."""

    def _validate_provider(self, provider: str) -> str:
        norm = (provider or "").strip().lower()
        if norm not in SUPPORTED_OAUTH_PROVIDERS:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "code": "UNSUPPORTED_OAUTH_PROVIDER",
                    "message": f"Unsupported OAuth provider '{provider}'.",
                },
            )
        return norm

    def get_authorization_url(self, provider: str, state: str | None = None) -> tuple[str, str]:
        norm = self._validate_provider(provider)
        settings = get_web_settings()
        creds = settings.oauth_provider_credentials(norm)
        if creds is None:
            raise HTTPException(
                status_code=status.HTTP_501_NOT_IMPLEMENTED,
                detail={
                    "code": "OAUTH_NOT_CONFIGURED",
                    "message": f"OAuth provider '{norm}' is not configured on this server.",
                },
            )
        client_id, _ = creds
        oauth_state = create_oauth_state(norm)
        redirect_uri = (
            f"{settings.oauth_redirect_base_url.rstrip('/')}/api/v1/auth/oauth/{norm}/callback"
        )
        if norm == "google":
            params = urlencode(
                {
                    "client_id": client_id,
                    "redirect_uri": redirect_uri,
                    "response_type": "code",
                    "scope": "openid email profile",
                    "state": oauth_state,
                    "access_type": "offline",
                }
            )
            return f"https://accounts.google.com/o/oauth2/v2/auth?{params}", oauth_state
        params = urlencode(
            {
                "client_id": client_id,
                "redirect_uri": redirect_uri,
                "scope": "read:user user:email",
                "state": oauth_state,
            }
        )
        return f"https://github.com/login/oauth/authorize?{params}", oauth_state

    def exchange_code(self, provider: str, code: str, state: str | None = None) -> OAuthUserInfo:
        norm = self._validate_provider(provider)
        settings = get_web_settings()
        creds = settings.oauth_provider_credentials(norm)
        if creds is None:
            raise HTTPException(
                status_code=status.HTTP_501_NOT_IMPLEMENTED,
                detail={
                    "code": "OAUTH_NOT_CONFIGURED",
                    "message": f"OAuth provider '{norm}' is not configured on this server.",
                },
            )
        client_id, client_secret = creds
        redirect_uri = (
            f"{settings.oauth_redirect_base_url.rstrip('/')}/api/v1/auth/oauth/{norm}/callback"
        )
        try:
            with httpx.Client(timeout=10.0) as client:
                if norm == "google":
                    token_resp = client.post(
                        "https://oauth2.googleapis.com/token",
                        data={
                            "code": code,
                            "client_id": client_id,
                            "client_secret": client_secret,
                            "redirect_uri": redirect_uri,
                            "grant_type": "authorization_code",
                        },
                    )
                    token_resp.raise_for_status()
                    access_token = token_resp.json().get("access_token", "")
                    info_resp = client.get(
                        "https://www.googleapis.com/oauth2/v3/userinfo",
                        headers={"Authorization": f"Bearer {access_token}"},
                    )
                    info_resp.raise_for_status()
                    data = info_resp.json()
                    return OAuthUserInfo(
                        provider="google",
                        subject=str(data["sub"]),
                        email=str(data["email"]).strip().lower(),
                        full_name=str(data.get("name", "")).strip(),
                        email_verified=bool(data.get("email_verified", False)),
                    )

                token_resp = client.post(
                    "https://github.com/login/oauth/access_token",
                    headers={"Accept": "application/json"},
                    data={
                        "client_id": client_id,
                        "client_secret": client_secret,
                        "code": code,
                        "redirect_uri": redirect_uri,
                    },
                )
                token_resp.raise_for_status()
                access_token = token_resp.json().get("access_token", "")
                user_resp = client.get(
                    "https://api.github.com/user",
                    headers={
                        "Authorization": f"Bearer {access_token}",
                        "Accept": "application/vnd.github+json",
                    },
                )
                user_resp.raise_for_status()
                u_data = user_resp.json()
                email = str(u_data.get("email") or "").strip().lower()
                email_verified = bool(email)
                if not email:
                    emails_resp = client.get(
                        "https://api.github.com/user/emails",
                        headers={
                            "Authorization": f"Bearer {access_token}",
                            "Accept": "application/vnd.github+json",
                        },
                    )
                    emails_resp.raise_for_status()
                    for item in emails_resp.json():
                        if item.get("primary") and item.get("verified"):
                            email = str(item["email"]).strip().lower()
                            email_verified = True
                            break
                if not email:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail={
                            "code": "OAUTH_EMAIL_UNAVAILABLE",
                            "message": "OAuth provider did not return a verified email address.",
                        },
                    )
                return OAuthUserInfo(
                    provider="github",
                    subject=str(u_data["id"]),
                    email=email,
                    full_name=str(u_data.get("name") or u_data.get("login") or "").strip(),
                    email_verified=email_verified,
                )
        except HTTPException:
            raise
        except Exception as exc:
            logger.warning("OAuth code exchange failed for provider=%s: %s", norm, exc)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={"code": "OAUTH_EXCHANGE_FAILED", "message": "OAuth code exchange failed."},
            ) from exc


def to_user_out(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        onboarding_completed=user.onboarding_completed,
        oauth_provider=user.oauth_provider,
        created_at=user.created_at,
    )


def ensure_user_bootstrap_rows(db: Session, user: User) -> None:
    """Idempotently ensure empty onboarding, profile, preference, and notification preference rows."""
    if db.scalar(select(OnboardingResponse).where(OnboardingResponse.user_id == user.id)) is None:
        db.add(OnboardingResponse(user_id=user.id, answers_json={}, current_step=1, is_completed=False))
    if db.scalar(select(CandidateProfile).where(CandidateProfile.user_id == user.id)) is None:
        db.add(CandidateProfile(user_id=user.id))
    if db.scalar(select(Preference).where(Preference.user_id == user.id)) is None:
        db.add(Preference(user_id=user.id))
    if (
        db.scalar(select(NotificationPreference).where(NotificationPreference.user_id == user.id))
        is None
    ):
        db.add(NotificationPreference(user_id=user.id))


def register_user(db: Session, req: RegisterRequest) -> AuthTokenResponse:
    existing = db.scalar(select(User).where(User.email == req.email))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "EMAIL_ALREADY_REGISTERED",
                "message": "An account with this email already exists.",
            },
        )
    user = User(
        email=req.email,
        password_hash=hash_password(req.password),
        full_name=req.full_name,
        is_active=True,
        onboarding_completed=False,
    )
    db.add(user)
    db.flush()
    ensure_user_bootstrap_rows(db, user)
    db.commit()
    db.refresh(user)

    token, _, _ = create_access_token(user.id)
    logger.info("Registered new user id=%s", user.id)
    return AuthTokenResponse(access_token=token, user=to_user_out(user))


def login_user(db: Session, req: LoginRequest) -> AuthTokenResponse:
    user = db.scalar(select(User).where(User.email == req.email))
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "INVALID_CREDENTIALS", "message": "Invalid email or password."},
        )
    if user.password_hash is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "code": "OAUTH_ACCOUNT_ONLY",
                "message": "Use configured OAuth provider to sign in",
            },
        )
    if not verify_password(req.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "INVALID_CREDENTIALS", "message": "Invalid email or password."},
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "ACCOUNT_DISABLED", "message": "Account is inactive."},
        )
    token, _, _ = create_access_token(user.id)
    return AuthTokenResponse(access_token=token, user=to_user_out(user))


def complete_oauth_login(
    db: Session,
    oauth_service: OAuthProviderService,
    provider: str,
    code: str,
    state: str | None = None,
) -> AuthTokenResponse:
    info = oauth_service.exchange_code(provider, code, state)
    if not info.email_verified:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "code": "OAUTH_EMAIL_UNVERIFIED",
                "message": "OAuth account email is not verified.",
            },
        )
    normalized_email = info.email.strip().lower()
    user = db.scalar(
        select(User).where(
            User.oauth_provider == info.provider,
            User.oauth_subject == info.subject,
        )
    )
    if user is None:
        user = db.scalar(select(User).where(User.email == normalized_email))
        if user is None:
            user = User(
                email=normalized_email,
                password_hash=None,
                full_name=info.full_name,
                is_active=True,
                onboarding_completed=False,
                oauth_provider=info.provider,
                oauth_subject=info.subject,
            )
            db.add(user)
            db.flush()
            ensure_user_bootstrap_rows(db, user)
            db.commit()
            db.refresh(user)
        else:
            if not user.oauth_provider:
                user.oauth_provider = info.provider
                user.oauth_subject = info.subject
                db.commit()
                db.refresh(user)

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "ACCOUNT_DISABLED", "message": "Account is inactive."},
        )
    token, _, _ = create_access_token(user.id)
    return AuthTokenResponse(access_token=token, user=to_user_out(user))


def logout_token(db: Session, token_payload: dict[str, object]) -> None:
    jti = str(token_payload.get("jti") or "")
    sub = str(token_payload.get("sub") or "")
    exp_ts = int(token_payload.get("exp") or 0)
    expires_at = datetime.fromtimestamp(exp_ts, tz=timezone.utc)
    if jti and sub:
        existing = db.scalar(select(RevokedToken).where(RevokedToken.jti == jti))
        if existing is None:
            db.add(RevokedToken(jti=jti, user_id=sub, expires_at=expires_at))
    # Prune expired revocations opportunistically
    db.execute(delete(RevokedToken).where(RevokedToken.expires_at < utc_now()))
    db.commit()


def delete_user_account(db: Session, user: User, req: DeleteAccountRequest) -> None:
    if not req.confirm:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "CONFIRMATION_REQUIRED",
                "message": "Explicit account deletion confirmation is required.",
            },
        )
    if user.password_hash is not None:
        if not req.password or not verify_password(req.password, user.password_hash):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail={
                    "code": "INVALID_CREDENTIALS",
                    "message": "Valid password is required to delete this account.",
                },
            )
    else:
        if (req.confirm_phrase or "").strip() != "DELETE":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "code": "CONFIRMATION_REQUIRED",
                    "message": "OAuth accounts must pass confirm_phrase='DELETE' to delete.",
                },
            )

    user_id = user.id
    db.delete(user)
    db.commit()

    settings = get_web_settings()
    for base_dir in (settings.upload_dir_path, settings.tailored_dir_path):
        user_dir = base_dir / user_id
        if user_dir.exists():
            shutil.rmtree(user_dir, ignore_errors=True)
    logger.info("Deleted user account and disk artifacts for user_id=%s", user_id)
