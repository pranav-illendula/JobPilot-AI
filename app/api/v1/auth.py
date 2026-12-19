"""Authentication, optional OAuth2, and account deletion endpoints."""

from __future__ import annotations

import secrets

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.api.v1.deps import (
    AuthContext,
    get_auth_context,
    get_current_user,
    get_oauth_provider_service,
)
from app.core.rate_limit import rate_limit_auth
from app.core.config import get_web_settings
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
    validate_oauth_state,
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
    response: Response,
    oauth_service: OAuthProviderService = Depends(get_oauth_provider_service),
) -> OAuthLoginResponse:
    auth_url, resolved_state = oauth_service.get_authorization_url(provider)
    response.set_cookie(
        key=f"jobpilot_oauth_{provider.strip().lower()}",
        value=resolved_state,
        max_age=600,
        httponly=True,
        secure=get_web_settings().app_env == "production",
        samesite="lax",
        path="/api/v1/auth/oauth/",
    )
    return OAuthLoginResponse(
        provider=provider.strip().lower(),
        authorization_url=auth_url,
        state=resolved_state,
    )


@router.get(
    "/oauth/{provider}/callback",
    dependencies=[Depends(rate_limit_auth)],
)
def oauth_callback(
    request: Request,
    provider: str,
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
    db: Session = Depends(get_db),
    oauth_service: OAuthProviderService = Depends(get_oauth_provider_service),
) -> RedirectResponse:
    provider_key = provider.strip().lower()
    cookie_name = f"jobpilot_oauth_{provider_key}"
    state_cookie = request.cookies.get(cookie_name)
    if not state or not state_cookie or not secrets.compare_digest(state, state_cookie):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "OAUTH_STATE_MISMATCH", "message": "OAuth state validation failed. Restart sign-in."},
        )
    if not validate_oauth_state(provider_key, state):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "OAUTH_STATE_INVALID", "message": "OAuth state is invalid or expired. Restart sign-in."},
        )

    settings = get_web_settings()
    callback_url = f"{settings.frontend_base_url.rstrip('/')}/auth/callback"
    if error or not code:
        redirect = RedirectResponse(f"{callback_url}?error=OAUTH_PROVIDER_CANCELLED", status_code=303)
    else:
        try:
            auth_response = complete_oauth_login(db, oauth_service, provider_key, code, state=state)
            redirect = RedirectResponse(
                f"{callback_url}#access_token={auth_response.access_token}",
                status_code=303,
            )
        except HTTPException as exc:
            detail = exc.detail if isinstance(exc.detail, dict) else {}
            error_code = str(detail.get("code") or "OAUTH_SIGN_IN_FAILED")
            redirect = RedirectResponse(f"{callback_url}?error={error_code}", status_code=303)
    redirect.delete_cookie(
        key=cookie_name,
        path="/api/v1/auth/oauth/",
        secure=settings.app_env == "production",
        httponly=True,
        samesite="lax",
    )
    return redirect


@router.delete("/delete-account", response_model=DeleteAccountResponse)
def delete_account(
    req: DeleteAccountRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DeleteAccountResponse:
    delete_user_account(db, current_user, req)
    return DeleteAccountResponse(deleted=True)
