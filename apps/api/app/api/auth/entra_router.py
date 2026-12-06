"""Microsoft Entra ID authentication API routes.

Provides:
- GET /auth/entra — Initiate Entra ID authorization flow
- POST /auth/callback/entra — OAuth2 callback for Entra ID authorization code exchange
"""

from __future__ import annotations

import hashlib
import secrets
import urllib.parse
from typing import TYPE_CHECKING

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.exceptions import ProviderAuthenticationError
from app.common.config import Settings, get_settings
from app.common.dependencies import get_db, get_session_factory
from app.common.rate_limit import RateLimiter
from app.services.identity_provider import ProviderAuthError, ProviderAuthService
from mip_providers.identity.entra import EntraIdentityProviderAuth

router = APIRouter(prefix="/auth", tags=["auth"])


class EntraCallbackRequest(BaseModel):
    """Request body for POST /auth/callback/entra."""

    code: str
    state: str


class EntraCallbackResponse(BaseModel):
    """Response body for successful Entra ID callback."""

    access_token: str
    token_type: str = "bearer"  # noqa: S105
    expires_in: int


def _get_provider_auth_service(settings: Settings) -> ProviderAuthService:
    if not settings.encryption_dek:
        raise ProviderAuthenticationError("Encryption DEK is not configured.")
    from app.common.encryption import EncryptionService

    encryption_service = EncryptionService(dek=settings.encryption_dek)
    provider_auth = EntraIdentityProviderAuth(
        settings=settings,
        encryption_service=encryption_service,
    )
    return ProviderAuthService(
        provider_auth=provider_auth,
        settings=settings,
        encryption_service=encryption_service,
    )


@router.get(
    "/entra",
    summary="Initiate Entra ID authorization flow",
    dependencies=[Depends(RateLimiter(requests=15, window=60))],
)
async def entra_authorize(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> RedirectResponse:
    """Redirect to Microsoft Entra ID authorization endpoint."""
    request_id = getattr(request.state, "request_id", None)

    factory = get_session_factory()
    if factory is None:
        raise ProviderAuthenticationError("Database not available.")

    provider_auth = EntraIdentityProviderAuth(settings=settings)
    authorization_url = ""
    async for db in factory.get_session():
        service = ProviderAuthService(
            provider_auth=provider_auth,
            settings=settings,
            encryption_service=provider_auth._encryption,
        )
        authorization_url = await service.initiate_login(db, request_id=request_id)
        break

    response = RedirectResponse(url=authorization_url, status_code=status.HTTP_302_FOUND)

    parsed = urllib.parse.urlparse(authorization_url)
    qs = urllib.parse.parse_qs(parsed.query)
    raw_state = qs.get("state", [""])[0]
    if raw_state:
        state_hash = hashlib.sha256(raw_state.encode("utf-8")).hexdigest()
        response.set_cookie(
            key="oauth_state",
            value=state_hash,
            httponly=True,
            samesite="lax",
            secure=settings.is_production,
            path="/auth/callback/entra",
            max_age=600,
        )

    return response


@router.get(
    "/callback/entra",
    summary="Entra ID OAuth2 GET redirect callback",
    dependencies=[Depends(RateLimiter(requests=15, window=60))],
)
async def entra_callback_get(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    error_description: str | None = None,
    settings: Settings = Depends(get_settings),
    db: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    """Handle direct browser redirect from Microsoft Entra ID.

    Validates state cookie hash, exchanges authorization code, sets
    HttpOnly refresh_token cookie, and redirects to frontend application.
    """
    request_id = getattr(request.state, "request_id", None)
    frontend_base = settings.cors_origins[0] if settings.cors_origins else "http://localhost:3000"

    if error:
        login_url = f"{frontend_base}/auth/login?error={urllib.parse.quote(error)}"
        err_res = RedirectResponse(url=login_url, status_code=status.HTTP_302_FOUND)
        err_res.delete_cookie(
            key="oauth_state",
            path="/auth/callback/entra",
            httponly=True,
            samesite="lax",
            secure=settings.is_production,
        )
        return err_res

    if not code or not state:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing authorization code or state parameter",
        )

    cookie_hash = request.cookies.get("oauth_state")
    if not cookie_hash:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing OAuth state cookie",
        )

    computed_hash = hashlib.sha256(state.encode("utf-8")).hexdigest()
    if not secrets.compare_digest(cookie_hash, computed_hash):
        raise ProviderAuthenticationError("OAuth state hash verification failed.")

    provider_auth = _get_provider_auth_service(settings)
    try:
        result = await provider_auth.handle_callback(
            db=db,
            code=code,
            state=state,
            request_id=request_id,
        )
        await db.commit()
    except ProviderAuthError as exc:
        await db.rollback()
        raise ProviderAuthenticationError(str(exc)) from exc
    except HTTPException:
        await db.rollback()
        raise
    except Exception as exc:
        await db.rollback()
        raise ProviderAuthenticationError("Callback processing failed.") from exc

    redirect_url = f"{frontend_base}/"
    res = RedirectResponse(url=redirect_url, status_code=status.HTTP_302_FOUND)
    res.delete_cookie(
        key="oauth_state",
        path="/auth/callback/entra",
        httponly=True,
        samesite="lax",
        secure=settings.is_production,
    )
    res.set_cookie(
        key="refresh_token",
        value=result.refresh_token,
        httponly=True,
        samesite="lax",
        secure=settings.is_production,
        path="/auth",
    )
    return res


@router.post(
    "/callback/entra",
    response_model=EntraCallbackResponse,
    status_code=status.HTTP_200_OK,
    summary="Entra ID OAuth2 callback",
    dependencies=[Depends(RateLimiter(requests=10, window=60))],
)
async def entra_callback(
    request: Request,
    response: Response,
    body: EntraCallbackRequest,
    settings: Settings = Depends(get_settings),
    db: AsyncSession = Depends(get_db),
) -> EntraCallbackResponse:
    """Handle Entra ID OAuth2 callback and return platform tokens."""
    request_id = getattr(request.state, "request_id", None)

    cookie_hash = request.cookies.get("oauth_state")
    if cookie_hash:
        x_req = request.headers.get("x-requested-with")
        if not x_req or x_req.lower() != "xmlhttprequest":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Missing or invalid X-Requested-With header",
            )
        computed_hash = hashlib.sha256(body.state.encode("utf-8")).hexdigest()
        if not secrets.compare_digest(cookie_hash, computed_hash):
            raise ProviderAuthenticationError("OAuth state hash verification failed.")
        response.delete_cookie(
            key="oauth_state",
            path="/auth/callback/entra",
            httponly=True,
            samesite="lax",
            secure=settings.is_production,
        )

    provider_auth = _get_provider_auth_service(settings)

    try:
        result = await provider_auth.handle_callback(
            db=db,
            code=body.code,
            state=body.state,
            request_id=request_id,
        )
        await db.commit()
    except ProviderAuthError as exc:
        await db.rollback()
        raise ProviderAuthenticationError(str(exc)) from exc
    except HTTPException:
        await db.rollback()
        raise
    except Exception as exc:
        await db.rollback()
        raise ProviderAuthenticationError("Callback processing failed.") from exc

    response.set_cookie(
        key="refresh_token",
        value=result.refresh_token,
        httponly=True,
        samesite="lax",
        secure=settings.is_production,
        path="/auth",
    )

    return EntraCallbackResponse(
        access_token=result.access_token,
        expires_in=settings.jwt_access_token_expire_minutes * 60,
    )
