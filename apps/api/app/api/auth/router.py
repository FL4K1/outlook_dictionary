"""Authentication API router — PR-1.2.5.

Phase 4 implements /auth/logout and /auth/logout-all.
POST /auth/refresh and POST /auth/token are implemented in Phase 2/3.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Literal, overload

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth.schemas import (
    BrowserTokenResponse,
    LogoutAllRequest,
    LogoutRequest,
    RefreshTokenRequest,
    TokenRequest,
    TokenResponse,
)
from app.auth.events import (
    SecurityEvent,
    SecurityEventType,
    SecurityOutcome,
    security_event_emitter,
)
from app.auth.exceptions import (
    RefreshTokenReusedError,
    SessionExpiredError,
    TenantAccessDeniedError,
    TokenInvalidError,
)
from app.auth.sessions import SessionService
from app.auth.tokens import AccessTokenSubject, TokenService
from app.common.config import Environment, Settings, get_settings
from app.common.dependencies import get_db
from app.common.rate_limit import RateLimiter
from app.repositories.auth import (
    DeviceSessionRepository,
    RefreshTokenFamilyRepository,
)
from app.repositories.core import TenantRepository

router = APIRouter(prefix="/auth", tags=["auth"])


def _enforce_csrf_if_cookie(request: Request, cookie_used: bool) -> None:
    """Enforce X-Requested-With header on state-mutating cookie-bound requests."""
    if cookie_used:
        x_req = request.headers.get("x-requested-with")
        if not x_req or x_req.lower() != "xmlhttprequest":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Missing or invalid X-Requested-With header",
            )


@overload
async def _execute_refresh(
    request: Request,
    response: Response,
    body: RefreshTokenRequest | TokenRequest | None,
    settings: Settings,
    db: AsyncSession,
    allow_cookie: Literal[True],
) -> BrowserTokenResponse: ...


@overload
async def _execute_refresh(
    request: Request,
    response: None,
    body: RefreshTokenRequest | TokenRequest | None,
    settings: Settings,
    db: AsyncSession,
    allow_cookie: Literal[False] = False,
) -> TokenResponse: ...


async def _execute_refresh(
    request: Request,
    response: Response | None,
    body: RefreshTokenRequest | TokenRequest | None,
    settings: Settings,
    db: AsyncSession,
    allow_cookie: bool = False,
) -> TokenResponse | BrowserTokenResponse:
    """Shared refresh orchestration for /auth/refresh and /auth/token.

    Raises:
        TokenInvalidError: The refresh token is invalid.
        RefreshTokenReusedError: The token has been reused or the session is revoked.
        SessionExpiredError: The session has exceeded its timeout.
        TenantAccessDeniedError: The tenant is missing or inactive.
    """
    cookie_token = request.cookies.get("refresh_token") if allow_cookie else None
    body_token = body.refresh_token if (body and body.refresh_token) else None
    token_val = cookie_token or body_token

    if not token_val:
        raise TokenInvalidError("The refresh token is required.")

    _enforce_csrf_if_cookie(request, cookie_used=bool(cookie_token))

    ip_address = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")

    token_service = TokenService(settings)
    device_session_repo = DeviceSessionRepository(db)
    refresh_token_family_repo = RefreshTokenFamilyRepository(db)
    session_service = SessionService(
        device_session_repo=device_session_repo,
        refresh_token_family_repo=refresh_token_family_repo,
        token_service=token_service,
        settings=settings,
    )

    try:
        session, new_refresh_token = await session_service.refresh_session(
            plaintext_refresh_token=token_val,
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=request.state.request_id,
        )
    except (RefreshTokenReusedError, SessionExpiredError):
        await db.commit()
        raise

    tenant_repo = TenantRepository(db)
    tenant = await tenant_repo.get(session.tenant_id)
    if tenant is None or not tenant.is_active:
        raise TenantAccessDeniedError("Tenant is not active.")

    access_token = token_service.create_access_token(
        AccessTokenSubject(
            user_id=session.user_id,
            tenant_id=session.tenant_id,
            organization_id=tenant.organization_id,
            session_id=session.id,
        )
    )

    if allow_cookie and response is not None:
        response.set_cookie(
            key="refresh_token",
            value=new_refresh_token.plaintext,
            httponly=True,
            samesite="lax",
            secure=settings.is_production,
            path="/auth",
        )
        return BrowserTokenResponse(
            access_token=access_token,
            token_type="bearer",  # noqa: S106
            expires_in=settings.jwt_access_token_expire_minutes * 60,
        )

    return TokenResponse(
        access_token=access_token,
        refresh_token=new_refresh_token.plaintext,
        token_type="bearer",  # noqa: S106
        expires_in=settings.jwt_access_token_expire_minutes * 60,
    )


def _oauth2_error_response(
    request: Request,
    status_code: int,
    error: str,
    description: str,
) -> JSONResponse:
    """Build an OAuth2-formatted error response with WWW-Authenticate header."""
    response = JSONResponse(
        status_code=status_code,
        content={
            "error": error,
            "error_description": description,
        },
    )
    if status_code == status.HTTP_401_UNAUTHORIZED:
        response.headers["WWW-Authenticate"] = 'Bearer realm="platform"'
    return response


@router.post(
    "/refresh",
    response_model=BrowserTokenResponse,
    status_code=status.HTTP_200_OK,
    summary="Refresh access token",
    description="Exchange a valid refresh token for a new access token and refresh token pair.",
    dependencies=[Depends(RateLimiter(requests=30, window=60))],
)
async def refresh(
    request: Request,
    response: Response,
    body: RefreshTokenRequest | None = None,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> BrowserTokenResponse:
    """Refresh an access token using a valid refresh token."""
    return await _execute_refresh(
        request=request,
        response=response,
        body=body,
        settings=settings,
        db=db,
        allow_cookie=True,
    )


@router.post(
    "/token",
    response_model=TokenResponse,
    status_code=status.HTTP_200_OK,
    summary="Issue tokens",
    description="OAuth2-compatible token endpoint. Phase 3 supports grant_type=refresh_token.",
    dependencies=[Depends(RateLimiter(requests=10, window=60))],
)
async def token(
    request: Request,
    body: TokenRequest,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response | TokenResponse:
    """Issue tokens via the OAuth2 token endpoint."""
    if body.grant_type != "refresh_token":
        return _oauth2_error_response(
            request,
            status.HTTP_400_BAD_REQUEST,
            "unsupported_grant_type",
            "The grant type is not supported.",
        )

    if not body.refresh_token.strip():
        return _oauth2_error_response(
            request,
            status.HTTP_400_BAD_REQUEST,
            "invalid_request",
            "The refresh token is required.",
        )

    try:
        token_response = await _execute_refresh(
            request=request,
            response=None,
            body=body,
            settings=settings,
            db=db,
            allow_cookie=False,
        )
        return token_response
    except TokenInvalidError:
        return _oauth2_error_response(
            request,
            status.HTTP_401_UNAUTHORIZED,
            "invalid_grant",
            "The refresh token is invalid.",
        )
    except RefreshTokenReusedError:
        return _oauth2_error_response(
            request,
            status.HTTP_401_UNAUTHORIZED,
            "invalid_grant",
            "The refresh token has been reused.",
        )
    except SessionExpiredError:
        return _oauth2_error_response(
            request,
            status.HTTP_401_UNAUTHORIZED,
            "invalid_grant",
            "The session has expired.",
        )
    except TenantAccessDeniedError:
        raise


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revoke refresh token",
    description="Revoke a single refresh token.",
    response_class=Response,
)
async def logout(
    request: Request,
    body: LogoutRequest | None = None,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    """Revoke a single refresh token."""
    cookie_token = request.cookies.get("refresh_token")
    body_token = body.refresh_token if (body and body.refresh_token) else None
    token_val = cookie_token or body_token

    if not token_val:
        raise TokenInvalidError("The refresh token is required.")

    _enforce_csrf_if_cookie(request, cookie_used=bool(cookie_token))

    ip_address = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")

    token_service = TokenService(settings)
    device_session_repo = DeviceSessionRepository(db)
    hash_val = token_service.hash_refresh_token(token_val)

    session = await device_session_repo.get_by_refresh_token_hash(hash_val)
    if session is None:
        security_event_emitter.emit(
            SecurityEvent(
                event_type=SecurityEventType.TOKEN_INVALID,
                outcome=SecurityOutcome.FAILURE,
                reason="Invalid refresh token for logout",
                ip_address=ip_address,
                user_agent=user_agent,
                request_id=request.state.request_id,
            )
        )
        raise TokenInvalidError("Invalid refresh token.")

    now = datetime.now(UTC)
    await device_session_repo.revoke(session.id, revoked_at=now)

    security_event_emitter.emit(
        SecurityEvent(
            event_type=SecurityEventType.SESSION_REVOKED,
            outcome=SecurityOutcome.SUCCESS,
            user_id=session.user_id,
            tenant_id=session.tenant_id,
            session_id=session.id,
            reason="Session revoked via logout endpoint",
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=request.state.request_id,
        )
    )

    res = Response(status_code=status.HTTP_204_NO_CONTENT)
    res.delete_cookie(
        key="refresh_token",
        path="/auth",
        httponly=True,
        samesite="lax",
        secure=settings.is_production,
    )
    return res


@router.post(
    "/logout-all",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revoke all refresh tokens for a session",
    description=("Revoke all refresh tokens belonging to the same session as the provided token."),
    response_class=Response,
)
async def logout_all(
    request: Request,
    body: LogoutAllRequest | None = None,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    """Revoke all refresh tokens for the session identified by the provided token."""
    cookie_token = request.cookies.get("refresh_token")
    body_token = body.refresh_token if (body and body.refresh_token) else None
    token_val = cookie_token or body_token

    if not token_val:
        raise TokenInvalidError("The refresh token is required.")

    _enforce_csrf_if_cookie(request, cookie_used=bool(cookie_token))

    ip_address = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")

    token_service = TokenService(settings)
    device_session_repo = DeviceSessionRepository(db)
    hash_val = token_service.hash_refresh_token(token_val)

    session = await device_session_repo.get_by_refresh_token_hash(hash_val)
    if session is None:
        security_event_emitter.emit(
            SecurityEvent(
                event_type=SecurityEventType.TOKEN_INVALID,
                outcome=SecurityOutcome.FAILURE,
                reason="Invalid refresh token for logout-all",
                ip_address=ip_address,
                user_agent=user_agent,
                request_id=request.state.request_id,
            )
        )
        raise TokenInvalidError("Invalid refresh token.")

    sessions = await device_session_repo.get_active_sessions_for_user(session.user_id)
    now = datetime.now(UTC)
    revoked_count = await device_session_repo.revoke_all_for_user(session.user_id, revoked_at=now)

    for revoked_session in sessions:
        security_event_emitter.emit(
            SecurityEvent(
                event_type=SecurityEventType.SESSION_REVOKED,
                outcome=SecurityOutcome.SUCCESS,
                user_id=revoked_session.user_id,
                tenant_id=revoked_session.tenant_id,
                session_id=revoked_session.id,
                reason="Session revoked via logout-all endpoint",
                ip_address=ip_address,
                user_agent=user_agent,
                request_id=request.state.request_id,
            )
        )

    security_event_emitter.emit(
        SecurityEvent(
            event_type=SecurityEventType.ALL_SESSIONS_REVOKED,
            outcome=SecurityOutcome.SUCCESS,
            user_id=session.user_id,
            tenant_id=session.tenant_id,
            reason="All sessions revoked via logout-all endpoint",
            ip_address=ip_address,
            user_agent=user_agent,
            metadata={"revoked_count": str(revoked_count)},
            request_id=request.state.request_id,
        )
    )

    res = Response(status_code=status.HTTP_204_NO_CONTENT)
    res.delete_cookie(
        key="refresh_token",
        path="/auth",
        httponly=True,
        samesite="lax",
        secure=settings.is_production,
    )
    return res


@router.get(
    "/dev-session",
    summary="Development demo session",
    include_in_schema=False,
)
async def dev_session(
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    """Create a development session and redirect to frontend with refresh token cookie."""
    if settings.app_env != Environment.DEVELOPMENT:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")

    from sqlalchemy import select
    from starlette.responses import RedirectResponse

    from app.auth.sessions import SessionService
    from app.auth.tokens import TokenService
    from app.repositories.auth import DeviceSessionRepository, RefreshTokenFamilyRepository
    from mip_models.user import Membership, User

    user_res = await db.execute(select(User).where(User.email == "demo@example.com"))
    user = user_res.scalars().first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Demo user not found")

    mem_res = await db.execute(select(Membership).where(Membership.user_id == user.id))
    mem = mem_res.scalars().first()
    if not mem:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Membership not found")

    token_service = TokenService(settings)
    session_service = SessionService(
        device_session_repo=DeviceSessionRepository(db),
        refresh_token_family_repo=RefreshTokenFamilyRepository(db),
        token_service=token_service,
        settings=settings,
    )
    _, token_pair = await session_service.create_session(
        user_id=user.id,
        tenant_id=mem.tenant_id,
    )
    await db.commit()

    redirect = RedirectResponse(url="http://localhost:3000/", status_code=status.HTTP_302_FOUND)
    redirect.set_cookie(
        key="refresh_token",
        value=token_pair.plaintext,
        httponly=True,
        samesite="lax",
        secure=settings.is_production,
        path="/auth",
        max_age=3600 * 24 * settings.session_absolute_timeout_days,
    )
    return redirect
