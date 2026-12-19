"""FastAPI v1 dependencies: authentication, token revocation check, onboarding gate, OAuth DI."""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import decode_access_token
from app.db.models import RevokedToken, User
from app.db.session import get_db
from app.services.auth_service import OAuthProviderService

_bearer_scheme = HTTPBearer(auto_error=False)


@dataclass
class AuthContext:
    user: User
    token_payload: dict[str, object]


def get_oauth_provider_service() -> OAuthProviderService:
    """Dependency provider for OAuth2 exchanges (overrideable in tests)."""
    return OAuthProviderService()


def get_auth_context(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
) -> AuthContext:
    """Validate Bearer JWT, verify non-revocation, and load active User."""
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "NOT_AUTHENTICATED", "message": "Missing Bearer authentication token."},
            headers={"WWW-Authenticate": "Bearer"},
        )

    payload = decode_access_token(credentials.credentials)
    jti = str(payload.get("jti") or "")
    sub = str(payload.get("sub") or "")
    if not jti or not sub:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "INVALID_TOKEN", "message": "Token payload missing required claims."},
            headers={"WWW-Authenticate": "Bearer"},
        )

    revoked = db.scalar(select(RevokedToken).where(RevokedToken.jti == jti))
    if revoked is not None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "TOKEN_REVOKED", "message": "Token has been revoked."},
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = db.scalar(select(User).where(User.id == sub))
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "INVALID_USER", "message": "User does not exist or is inactive."},
            headers={"WWW-Authenticate": "Bearer"},
        )

    return AuthContext(user=user, token_payload=payload)


def get_current_user(auth: AuthContext = Depends(get_auth_context)) -> User:
    """Return the authenticated active User."""
    return auth.user


def require_onboarded(current_user: User = Depends(get_current_user)) -> User:
    """Enforce that the authenticated user has completed 15-question onboarding."""
    if not current_user.onboarding_completed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "ONBOARDING_REQUIRED", "message": "Complete onboarding first."},
        )
    return current_user
