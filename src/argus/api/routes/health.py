"""Liveness, readiness, version endpoints."""

from __future__ import annotations

import sys

from fastapi import APIRouter, HTTPException
from sqlalchemy import text

from argus import __version__
from argus.api.deps import DBSession
from argus.core.config import get_settings
from argus.core.logging import get_logger

router = APIRouter()
logger = get_logger(__name__)


@router.get("/health", summary="Liveness probe")
async def health() -> dict[str, str]:
    """Returns 200 as long as the process is running. No external checks."""
    return {
        "status": "ok",
        "version": __version__,
        "env": get_settings().app_env,
    }


@router.get("/ready", summary="Readiness probe (DB and Redis)")
async def ready(db: DBSession) -> dict[str, object]:
    """Returns 200 only when both Postgres *and* Redis are reachable.

    Kubernetes uses this to decide whether to route traffic. A failed
    readiness check removes the pod from service endpoints but does not
    restart it (liveness's job).
    """

    checks: dict[str, str] = {}
    failed = False

    try:
        await db.execute(text("SELECT 1"))
        checks["postgres"] = "ok"

    except Exception as exc:  # noqa: BLE001
        checks["postgres"] = f"failed: {exc}"
        failed = True

    try:
        import redis.asyncio as redis  # noqa: WPS433 - lazy

        client = redis.from_url(
            get_settings().redis_url,
            socket_timeout=2,
        )

        try:
            await client.ping()
            checks["redis"] = "ok"

        finally:
            await client.aclose()

    except Exception as exc:  # noqa: BLE001
        checks["redis"] = f"failed: {exc}"
        failed = True

    if failed:
        logger.warning(
            "readiness_check_failed",
            checks=checks,
        )

        raise HTTPException(
            status_code=503,
            detail={
                "status": "not_ready",
                "checks": checks,
            },
        )

    return {
        "status": "ready",
        "checks": checks,
    }


@router.get("/version", summary="Detailed version info")
async def version() -> dict[str, str]:
    settings = get_settings()

    return {
        "name": settings.app_name,
        "version": __version__,
        "env": settings.app_env,
        "python": sys.version.split()[0],
        "llm_model": settings.llm_model,
    }