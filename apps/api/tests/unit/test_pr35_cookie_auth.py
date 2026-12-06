"""Unit tests for PR-3.5 Cookie Authentication, CSRF, and State Hash Protection."""

from __future__ import annotations

import hashlib
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import status
from httpx import ASGITransport, AsyncClient

from app.auth.service import AuthenticationResult
from app.auth.tokens import RefreshTokenPair
from app.common.config import Environment, LogFormat, Settings, get_settings
from app.common.dependencies import get_db
from app.main import create_app
from mip_models.auth import DeviceSession


@pytest.fixture
def test_settings() -> Settings:
    return Settings(
        app_env=Environment.TESTING,
        app_debug=False,
        app_log_level="WARNING",
        app_log_format=LogFormat.CONSOLE,
        postgres_host="localhost",
        postgres_port=5432,
        postgres_user="test",
        postgres_password="test",
        postgres_db="test_mail_intelligence",
        jwt_access_token_expire_minutes=15,
        entra_client_id="test-client-id",
        entra_tenant_id="test-tenant-id",
        entra_redirect_uri="http://localhost/callback",
        entra_scopes=["openid"],
    )


@pytest.fixture
def app(test_settings: Settings):
    app_instance = create_app(settings=test_settings)
    mock_db = MagicMock()
    mock_db.commit = AsyncMock()
    mock_db.rollback = AsyncMock()
    mock_db.flush = AsyncMock()

    async def _override_get_db():
        yield mock_db

    def _override_get_settings():
        return test_settings

    app_instance.dependency_overrides[get_db] = _override_get_db
    app_instance.dependency_overrides[get_settings] = _override_get_settings
    app_instance._test_settings = test_settings
    app_instance._test_mock_db = mock_db
    return app_instance


@pytest.fixture
async def client(app):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


class TestCookieAuthAndCSRF:
    """Tests for PR-3.5 cookie authentication and CSRF headers."""

    async def test_refresh_with_cookie_missing_csrf_header(self, client: AsyncClient) -> None:
        """Cookie-based /auth/refresh without X-Requested-With must return 403 Forbidden."""
        client.cookies.set("refresh_token", "valid-refresh-token")
        response = await client.post("/auth/refresh", json={})
        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert "X-Requested-With" in response.json()["detail"]

    async def test_refresh_with_cookie_valid_csrf_header(self, client: AsyncClient, app) -> None:
        """Cookie-based /auth/refresh with X-Requested-With succeeds and rotates cookie."""
        client.cookies.set("refresh_token", "valid-refresh-token")

        user_id = uuid.uuid4()
        tenant_id = uuid.uuid4()
        org_id = uuid.uuid4()
        session_id = uuid.uuid4()

        session = DeviceSession(
            id=session_id,
            user_id=user_id,
            tenant_id=tenant_id,
        )
        new_token = RefreshTokenPair(
            plaintext="new-rotated-token",
            hash_val="new-hash",
        )

        mock_tenant = MagicMock()
        mock_tenant.organization_id = org_id
        mock_tenant.is_active = True

        with (
            patch("app.api.auth.router.SessionService") as mock_session_service_cls,
            patch("app.api.auth.router.TenantRepository") as mock_tenant_repo_cls,
            patch("app.api.auth.router.TokenService") as mock_token_service_cls,
        ):
            mock_session_service = MagicMock()
            mock_session_service.refresh_session = AsyncMock(return_value=(session, new_token))
            mock_session_service_cls.return_value = mock_session_service

            mock_token_service = MagicMock()
            mock_token_service.create_access_token.return_value = "fake-access-token"
            mock_token_service_cls.return_value = mock_token_service

            mock_tenant_repo = MagicMock()
            mock_tenant_repo.get = AsyncMock(return_value=mock_tenant)
            mock_tenant_repo_cls.return_value = mock_tenant_repo

            response = await client.post(
                "/auth/refresh",
                headers={"X-Requested-With": "XMLHttpRequest"},
            )

        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert data["access_token"] == "fake-access-token"  # noqa: S105
        assert "refresh_token" not in data
        # Check Set-Cookie header contains rotated token
        set_cookie = response.headers.get("set-cookie", "")
        assert "refresh_token=new-rotated-token" in set_cookie
        assert "HttpOnly" in set_cookie or "httponly" in set_cookie

    async def test_logout_with_cookie_missing_csrf_header(self, client: AsyncClient) -> None:
        """Cookie-based /auth/logout without X-Requested-With must return 403 Forbidden."""
        client.cookies.set("refresh_token", "valid-refresh-token")
        response = await client.post("/auth/logout")
        assert response.status_code == status.HTTP_403_FORBIDDEN

    async def test_logout_with_cookie_valid_csrf_header(self, client: AsyncClient, app) -> None:
        """Cookie-based /auth/logout with X-Requested-With deletes cookie and revokes session."""
        client.cookies.set("refresh_token", "valid-refresh-token")

        user_id = uuid.uuid4()
        tenant_id = uuid.uuid4()
        session_id = uuid.uuid4()

        session = DeviceSession(
            id=session_id,
            user_id=user_id,
            tenant_id=tenant_id,
        )

        with (
            patch("app.api.auth.router.TokenService") as mock_token_service_cls,
            patch("app.api.auth.router.DeviceSessionRepository") as mock_repo_cls,
        ):
            mock_token_service = MagicMock()
            mock_token_service.hash_refresh_token.return_value = "hashed-token"
            mock_token_service_cls.return_value = mock_token_service

            mock_repo = MagicMock()
            mock_repo.get_by_refresh_token_hash = AsyncMock(return_value=session)
            mock_repo.revoke = AsyncMock(return_value=True)
            mock_repo_cls.return_value = mock_repo

            response = await client.post(
                "/auth/logout",
                headers={"X-Requested-With": "XMLHttpRequest"},
            )

        assert response.status_code == status.HTTP_204_NO_CONTENT
        mock_repo.revoke.assert_called_once()
        set_cookie = response.headers.get("set-cookie", "")
        # Deleting cookie sets Max-Age=0
        assert "refresh_token=" in set_cookie
        assert "Max-Age=0" in set_cookie or "max-age=0" in set_cookie

    async def test_logout_all_with_cookie_missing_csrf_header(self, client: AsyncClient) -> None:
        """Cookie-based /auth/logout-all without X-Requested-With must return 403 Forbidden."""
        client.cookies.set("refresh_token", "valid-refresh-token")
        response = await client.post("/auth/logout-all")
        assert response.status_code == status.HTTP_403_FORBIDDEN

    async def test_entra_authorize_sets_state_cookie(self, client: AsyncClient) -> None:
        """GET /auth/entra redirects to Entra and sets oauth_state cookie with sha256 hash."""
        mock_auth_service = MagicMock()
        mock_auth_service.initiate_login = AsyncMock(
            return_value="https://login.microsoftonline.com/common/oauth2/v2.0/authorize?client_id=123&state=test-state-token"
        )

        mock_factory = MagicMock()

        async def _fake_session():
            yield MagicMock()

        mock_factory.get_session = _fake_session

        with (
            patch(
                "app.api.auth.entra_router.get_session_factory",
                return_value=mock_factory,
            ),
            patch(
                "app.api.auth.entra_router.ProviderAuthService",
                return_value=mock_auth_service,
            ),
        ):
            response = await client.get("/auth/entra", follow_redirects=False)

        assert response.status_code == status.HTTP_302_FOUND
        set_cookie = response.headers.get("set-cookie", "")
        expected_hash = hashlib.sha256(b"test-state-token").hexdigest()
        assert f"oauth_state={expected_hash}" in set_cookie
        assert "HttpOnly" in set_cookie or "httponly" in set_cookie
        assert "path=/auth/callback/entra" in set_cookie.lower()

    async def test_entra_callback_validates_state_cookie_and_sets_refresh_cookie(
        self, client: AsyncClient, app
    ) -> None:
        """POST /auth/callback/entra validates oauth_state cookie and sets refresh_token cookie."""
        raw_state = "my-secret-state-xyz"
        state_hash = hashlib.sha256(raw_state.encode("utf-8")).hexdigest()

        fake_result = AuthenticationResult(
            access_token="platform-access-token",
            refresh_token="platform-refresh-token",
            user_id=uuid.uuid4(),
            tenant_id=uuid.uuid4(),
            organization_id=uuid.uuid4(),
            session_id=uuid.uuid4(),
        )

        mock_service = MagicMock()
        mock_service.handle_callback = AsyncMock(return_value=fake_result)

        client.cookies.set("oauth_state", state_hash)

        # 1. Missing CSRF header -> 403
        response_no_csrf = await client.post(
            "/auth/callback/entra",
            json={"code": "auth-code", "state": raw_state},
        )
        assert response_no_csrf.status_code == status.HTTP_403_FORBIDDEN

        # 2. State mismatch -> 401
        response_mismatch = await client.post(
            "/auth/callback/entra",
            json={"code": "auth-code", "state": "tampered-state"},
            headers={"X-Requested-With": "XMLHttpRequest"},
        )
        assert response_mismatch.status_code in {400, 401}

        # 3. Valid state hash with CSRF header -> success, clear state, set refresh cookie
        with patch(
            "app.api.auth.entra_router._get_provider_auth_service",
            return_value=mock_service,
        ):
            response = await client.post(
                "/auth/callback/entra",
                json={"code": "auth-code", "state": raw_state},
                headers={"X-Requested-With": "XMLHttpRequest"},
            )

        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert data["access_token"] == "platform-access-token"  # noqa: S105
        assert "refresh_token" not in data

        cookies_header = (
            response.headers.get_list("set-cookie")
            if hasattr(response.headers, "get_list")
            else [response.headers.get("set-cookie", "")]
        )
        all_cookies_str = " ".join(cookies_header)
        assert "oauth_state=" in all_cookies_str
        assert "Max-Age=0" in all_cookies_str or "max-age=0" in all_cookies_str
        assert "refresh_token=platform-refresh-token" in all_cookies_str

    async def test_browser_response_bodies_strictly_exclude_refresh_token(
        self, client: AsyncClient
    ) -> None:
        """Verify that neither /auth/refresh nor /auth/callback/entra leak refresh tokens."""
        client.cookies.set("refresh_token", "valid-refresh-token")
        user_id = uuid.uuid4()
        tenant_id = uuid.uuid4()
        session_id = uuid.uuid4()
        session = DeviceSession(id=session_id, user_id=user_id, tenant_id=tenant_id)
        new_token = RefreshTokenPair(plaintext="secret-refresh-token-xyz-123", hash_val="hash")

        mock_tenant = MagicMock()
        mock_tenant.organization_id = uuid.uuid4()
        mock_tenant.is_active = True

        with (
            patch("app.api.auth.router.SessionService") as mock_session_service_cls,
            patch("app.api.auth.router.TenantRepository") as mock_tenant_repo_cls,
            patch("app.api.auth.router.TokenService") as mock_token_service_cls,
        ):
            mock_session = MagicMock()
            mock_session.refresh_session = AsyncMock(return_value=(session, new_token))
            mock_session_service_cls.return_value = mock_session

            mock_token = MagicMock()
            mock_token.create_access_token.return_value = "access-xyz"
            mock_token_service_cls.return_value = mock_token

            mock_tenant_repo = MagicMock()
            mock_tenant_repo.get = AsyncMock(return_value=mock_tenant)
            mock_tenant_repo_cls.return_value = mock_tenant_repo

            res = await client.post(
                "/auth/refresh",
                headers={"X-Requested-With": "XMLHttpRequest"},
            )

        assert res.status_code == status.HTTP_200_OK
        # Assert in parsed JSON
        body = res.json()
        assert "refresh_token" not in body
        # Assert in raw serialized text
        assert "secret-refresh-token-xyz-123" not in res.text
        # Assert cookie was set
        assert "refresh_token=secret-refresh-token-xyz-123" in res.headers.get("set-cookie", "")

    async def test_entra_get_callback_redirect_flow(self, client: AsyncClient) -> None:
        """GET /auth/callback/entra handles direct IDP browser redirect."""
        raw_state = "valid-get-state-123"
        state_hash = hashlib.sha256(raw_state.encode("utf-8")).hexdigest()

        # 1. Error returned from Entra (e.g. access_denied)
        client.cookies.set("oauth_state", state_hash)
        err_res = await client.get(
            "/auth/callback/entra?error=access_denied&error_description=User+cancelled",
            follow_redirects=False,
        )
        assert err_res.status_code == status.HTTP_302_FOUND
        assert "/auth/login?error=access_denied" in err_res.headers.get("location", "")
        # oauth_state cookie should be deleted
        set_cookie = err_res.headers.get("set-cookie", "")
        assert "oauth_state=" in set_cookie
        assert "max-age=0" in set_cookie.lower()

        # 2. Missing code or state -> 400
        client.cookies.set("oauth_state", state_hash)
        missing_res = await client.get("/auth/callback/entra?code=abc", follow_redirects=False)
        assert missing_res.status_code == status.HTTP_400_BAD_REQUEST

        # 3. Missing oauth_state cookie -> 400
        client.cookies.delete("oauth_state")
        no_cookie_res = await client.get(
            f"/auth/callback/entra?code=abc&state={raw_state}",
            follow_redirects=False,
        )
        assert no_cookie_res.status_code == status.HTTP_400_BAD_REQUEST

        # 4. State mismatch -> 400 or 401
        client.cookies.set("oauth_state", state_hash)
        mismatch_res = await client.get(
            "/auth/callback/entra?code=abc&state=wrong-state",
            follow_redirects=False,
        )
        assert mismatch_res.status_code in {400, 401}

        # 5. Successful exchange -> 302 redirect, clears oauth_state, sets refresh_token cookie
        fake_result = AuthenticationResult(
            access_token="platform-access-token",
            refresh_token="platform-refresh-token",
            user_id=uuid.uuid4(),
            tenant_id=uuid.uuid4(),
            organization_id=uuid.uuid4(),
            session_id=uuid.uuid4(),
        )
        mock_service = MagicMock()
        mock_service.handle_callback = AsyncMock(return_value=fake_result)

        client.cookies.set("oauth_state", state_hash)
        with patch(
            "app.api.auth.entra_router._get_provider_auth_service",
            return_value=mock_service,
        ):
            ok_res = await client.get(
                f"/auth/callback/entra?code=auth-code-ok&state={raw_state}",
                follow_redirects=False,
            )

        assert ok_res.status_code == status.HTTP_302_FOUND
        assert ok_res.headers.get("location", "").endswith("/")
        cookies_header = (
            ok_res.headers.get_list("set-cookie")
            if hasattr(ok_res.headers, "get_list")
            else [ok_res.headers.get("set-cookie", "")]
        )
        all_cookies = " ".join(cookies_header)
        assert "oauth_state=" in all_cookies
        assert "max-age=0" in all_cookies.lower()
        assert "refresh_token=platform-refresh-token" in all_cookies
        assert "path=/auth" in all_cookies.lower()
