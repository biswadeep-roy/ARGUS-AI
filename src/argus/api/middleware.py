"""HTTP middleware: request id, structured access log, security headers."""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from uuid import uuid4

import structlog
from fastapi import FastAPI, Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.types import ASGIApp

RequestHandler = Callable[[Request], Awaitable[Response]]


class RequestContextMiddleware(BaseHTTPMiddleware):
    def __init__(self, app: ASGIApp) -> None:
        super().__init__(app)

    async def dispatch(
        self,
        request: Request,
        call_next: RequestHandler,
    ) -> Response:
        request_id = (
            request.headers.get("X-Request-ID")
            or str(uuid4())
        )

        structlog.contextvars.clear_contextvars()

        structlog.contextvars.bind_contextvars(
            request_id=request_id,
            path=request.url.path,
            method=request.method,
        )

        start = time.time()

        response = await call_next(request)

        duration_ms = (time.time() - start) * 1000

        response.headers["X-Request-ID"] = request_id

        structlog.get_logger("http").info(
            "request_completed",
            status_code=response.status_code,
            duration_ms=round(duration_ms, 2),
        )

        return response


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    DEFAULT_HEADERS: dict[str, str] = {
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "strict-origin-when-cross-origin",
        "Permissions-Policy": (
            "geolocation=(), microphone=(), camera=()"
        ),
        "Strict-Transport-Security": (
            "max-age=31536000; includeSubDomains"
        ),
    }

    async def dispatch(
        self,
        request: Request,
        call_next: RequestHandler,
    ) -> Response:
        response = await call_next(request)

        for key, value in self.DEFAULT_HEADERS.items():
            response.headers.setdefault(key, value)

        return response


def register_middleware(app: FastAPI) -> None:
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(RequestContextMiddleware)