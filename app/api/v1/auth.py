"""Authentication, optional OAuth2, and account deletion endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.v1.deps import (
    AuthContext,
    get_auth_context,
    get_current_user,
    get_oauth_provider_service,
)
from app.core.rate_limit import rate_limit_auth
from app.db.models import User
from app.db.session import get_db
from app.schemas.auth import (
    AuthTokenResponse,
    DeleteAccountRequest,
    DeleteAccountResponse,
    LoginRequest,
    LogoutResponse,
    OAuthLoginResponse,
    RegisterRequest,
    UserOut,
)
from app.services.auth_service import (
    OAuthProviderService,
    complete_oauth_login,
    delete_user_account,
    login_user,
    logout_token,
    register_user,
    to_user_out,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/register",
    response_model=AuthTokenResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit_auth)],
)
def register(req: RegisterRequest, db: Session = Depends(get_db)) -> AuthTokenResponse:
    return register_user(db, req)


@router.post(
    "/login",
    response_model=AuthTokenResponse,
    dependencies=[Depends(rate_limit_auth)],
)
def login(req: LoginRequest, db: Session = Depends(get_db)) -> AuthTokenResponse:
    return login_user(db, req)


@router.post("/logout", response_model=LogoutResponse)
def logout(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> LogoutResponse:
    logout_token(db, auth.token_payload)
    return LogoutResponse(status="logged_out")


@router.get("/me", response_model=UserOut)
def get_me(current_user: User = Depends(get_current_user)) -> UserOut:
    return to_user_out(current_user)


@router.get(
    "/oauth/{provider}/login",
    response_model=OAuthLoginResponse,
    dependencies=[Depends(rate_limit_auth)],
)
def oauth_login(
    provider: str,
    state: str | None = Query(default=None),
    oauth_service: OAuthProviderService = Depends(get_oauth_provider_service),
) -> OAuthLoginResponse:
    auth_url, resolved_state = oauth_service.get_authorization_url(provider, state=state)
    return OAuthLoginResponse(
        provider=provider.strip().lower(),
        authorization_url=auth_url,
        state=resolved_state,
    )


@router.get(
    "/oauth/{provider}/callback",
    response_model=AuthTokenResponse,
    dependencies=[Depends(rate_limit_auth)],
)
def oauth_callback(
    provider: str,
    code: str = Query(min_length=1),
    state: str | None = Query(default=None),
    db: Session = Depends(get_db),
    oauth_service: OAuthProviderService = Depends(get_oauth_provider_service),
) -> AuthTokenResponse:
    return complete_oauth_login(db, oauth_service, provider, code, state=state)


@router.delete("/delete-account", response_model=DeleteAccountResponse)
def delete_account(
    req: DeleteAccountRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DeleteAccountResponse:
    delete_user_account(db, current_user, req)
    return DeleteAccountResponse(deleted=True)
