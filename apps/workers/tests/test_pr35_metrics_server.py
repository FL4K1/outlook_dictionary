"""Unit tests for PR-3.5 Worker Prometheus metrics server."""

from __future__ import annotations

import pytest
from aiohttp import test_utils
from mip_workers.metrics_server import create_metrics_app


@pytest.mark.asyncio
async def test_worker_metrics_missing_auth() -> None:
    app = create_metrics_app(metrics_secret="super-secret-worker-metrics-token")
    client = test_utils.TestClient(test_utils.TestServer(app))
    await client.start_server()
    try:
        resp = await client.get("/metrics")
        assert resp.status == 401
        assert resp.headers.get("WWW-Authenticate") == "Bearer"
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_worker_metrics_invalid_auth() -> None:
    app = create_metrics_app(metrics_secret="super-secret-worker-metrics-token")
    client = test_utils.TestClient(test_utils.TestServer(app))
    await client.start_server()
    try:
        resp = await client.get(
            "/metrics",
            headers={"Authorization": "Bearer wrong-token"},
        )
        assert resp.status == 401
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_worker_metrics_valid_auth() -> None:
    app = create_metrics_app(metrics_secret="super-secret-worker-metrics-token")
    client = test_utils.TestClient(test_utils.TestServer(app))
    await client.start_server()
    try:
        resp = await client.get(
            "/metrics",
            headers={"Authorization": "Bearer super-secret-worker-metrics-token"},
        )
        assert resp.status == 200
        text = await resp.text()
        assert len(text) > 0
    finally:
        await client.close()
