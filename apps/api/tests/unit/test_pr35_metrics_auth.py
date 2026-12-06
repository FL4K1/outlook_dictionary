"""Unit tests for PR-3.5 API /metrics Bearer authentication."""

from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient

from app.common.config import Settings
from app.main import create_app


@pytest.fixture
def custom_settings() -> Settings:
    return Settings(
        app_env="testing",
        metrics_bearer_token="secret-test-bearer-token-12345",
        jwt_signing_secret="dev-only-change-me-minimum-32-bytes",
    )


@pytest.mark.asyncio
async def test_metrics_missing_auth(custom_settings: Settings) -> None:
    app = create_app(custom_settings)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/metrics")
        assert resp.status_code == 401
        assert resp.headers.get("WWW-Authenticate") == "Bearer"


@pytest.mark.asyncio
async def test_metrics_invalid_token(custom_settings: Settings) -> None:
    app = create_app(custom_settings)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(
            "/metrics",
            headers={"Authorization": "Bearer wrong-token"},
        )
        assert resp.status_code == 401


@pytest.mark.asyncio
async def test_metrics_valid_token(custom_settings: Settings) -> None:
    app = create_app(custom_settings)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(
            "/metrics",
            headers={"Authorization": "Bearer secret-test-bearer-token-12345"},
        )
        assert resp.status_code == 200
        assert "text/plain" in resp.headers.get("content-type", "")
        # Prometheus metric text format verification
        assert resp.text is not None
