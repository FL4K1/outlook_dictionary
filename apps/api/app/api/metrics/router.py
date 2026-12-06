"""Prometheus metrics endpoint protected with Bearer token authentication."""

from __future__ import annotations

import secrets

import prometheus_client
from fastapi import APIRouter, Header, HTTPException, Request, Response, status

from app.common.config import Settings, get_settings

router = APIRouter(tags=["metrics"])


@router.get(
    "/metrics",
    summary="Prometheus metrics scrape endpoint",
    description="Exposes Prometheus metrics. Protected via Bearer token.",
    response_class=Response,
    responses={
        200: {
            "description": "Prometheus metrics exposition text format",
            "content": {"text/plain; version=0.0.4; charset=utf-8": {}},
        },
        401: {"description": "Missing or invalid Bearer token"},
    },
)
async def get_metrics(
    request: Request,
    authorization: str | None = Header(default=None),
) -> Response:
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Unauthorized",
            headers={"WWW-Authenticate": "Bearer"},
        )

    provided_token = authorization.split(" ", 1)[1].strip()
    expected_token = settings.metrics_bearer_token

    if not secrets.compare_digest(provided_token, expected_token):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Unauthorized",
            headers={"WWW-Authenticate": "Bearer"},
        )

    payload = prometheus_client.generate_latest(prometheus_client.REGISTRY)
    return Response(
        content=payload,
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )
