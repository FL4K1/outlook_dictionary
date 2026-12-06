"""Worker Prometheus metrics HTTP server (PR-3.5 Phase B).

Runs an aiohttp HTTP listener on port 9091 protected by Bearer secret authentication.
Only accessible within the Docker internal network or configured bind host.
"""

from __future__ import annotations

import logging
import os
import secrets
from typing import TYPE_CHECKING

from aiohttp import web

from mip_workers.observability import render_metrics

if TYPE_CHECKING:
    from aiohttp.web_runner import AppRunner

logger = logging.getLogger(__name__)


def create_metrics_app(metrics_secret: str) -> web.Application:
    """Create aiohttp web Application for worker metrics exposition."""
    app = web.Application()

    async def metrics_handler(request: web.Request) -> web.Response:
        auth_header = request.headers.get("Authorization")
        if not auth_header or not auth_header.startswith("Bearer "):
            return web.Response(
                status=401,
                text="Unauthorized\n",
                headers={"WWW-Authenticate": "Bearer"},
            )

        token = auth_header.split(" ", 1)[1].strip()
        if not secrets.compare_digest(token, metrics_secret):
            return web.Response(
                status=401,
                text="Unauthorized\n",
                headers={"WWW-Authenticate": "Bearer"},
            )

        payload = render_metrics()
        return web.Response(
            body=payload,
            content_type="text/plain",
            charset="utf-8",
        )

    app.router.add_get("/metrics", metrics_handler)
    return app


async def start_metrics_server(
    host: str = "127.0.0.1",
    port: int = 9091,
    metrics_secret: str | None = None,
) -> AppRunner:
    """Start the background aiohttp server for Prometheus metrics."""
    secret = metrics_secret or os.getenv("METRICS_BEARER_TOKEN")
    if not secret:
        raise ValueError("Worker metrics require a bearer secret.")
    app = create_metrics_app(secret)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, host, port)
    await site.start()
    logger.info("worker_metrics_server_started", extra={"host": host, "port": port})
    return runner


async def stop_metrics_server(runner: AppRunner | None) -> None:
    """Stop the background aiohttp metrics server."""
    if runner is not None:
        await runner.cleanup()
        logger.info("worker_metrics_server_stopped")
