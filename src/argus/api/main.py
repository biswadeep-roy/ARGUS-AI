"""FastAPI application factory."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import (
    CollectorRegistry,
    make_asgi_app,
    multiprocess,
)

from argus import __version__
from argus.api.errors import register_exception_handlers
from argus.api.middleware import register_middleware
from argus.api.rate_limit import register_rate_limiter
from argus.api.routes import auth, health, reviews, webhooks
from argus.core.config import (
    get_settings,
    validate_runtime_config,
)
from argus.core.logging import (
    configure_logging,
    get_logger,
)

configure_logging()
logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()

    validate_runtime_config(settings)

    logger.info(
        "app_startup",
        env=settings.app_env,
        version=__version__,
    )

    yield

    logger.info("app_shutdown")


def _build_metrics_app():  # type: ignore[no-untyped-def]
    if os.getenv("PROMETHEUS_MULTIPROC_DIR"):
        registry = CollectorRegistry()
        multiprocess.MultiProcessCollector(registry)

        return make_asgi_app(registry=registry)

    return make_asgi_app()


def create_app() -> FastAPI:
    settings = get_settings()

    app = FastAPI(
        title=settings.app_name,
        version=__version__,
        description=(
            "ArgusAI — multi-agent AI code reviewer and "
            "security auditor. GitHub App + Action backed "
            "by CrewAI, tree-sitter, semgrep, and bandit."
        ),
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    register_middleware(app)
    register_exception_handlers(app)
    register_rate_limiter(app)

    app.include_router(
        health.router,
        tags=["health"],
    )

    app.include_router(
        auth.router,
        prefix="/auth",
        tags=["auth"],
    )

    app.include_router(
        reviews.router,
        prefix="/reviews",
        tags=["reviews"],
    )

    app.include_router(
        webhooks.router,
        prefix="/webhooks",
        tags=["webhooks"],
    )

    app.mount(
        settings.prometheus_metrics_path,
        _build_metrics_app(),
    )

    return app


app = create_app()