"""Centralised exception handlers."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from argus.core.exceptions import ArgusError
from argus.core.logging import get_logger

logger = get_logger(__name__)


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(ArgusError)
    async def handle_argus(
        _request: Request,
        exc: ArgusError,
    ) -> JSONResponse:
        logger.warning(
            "argus_error",
            code=exc.code,
            status=exc.status_code,
            msg=str(exc),
        )

        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": exc.code,
                    "message": str(exc),
                }
            },
        )

    @app.exception_handler(Exception)
    async def handle_unexpected(
        _request: Request,
        exc: Exception,
    ) -> JSONResponse:
        logger.exception(
            "unhandled_exception",
            error=str(exc),
        )

        return JSONResponse(
            status_code=500,
            content={
                "error": {
                    "code": "internal_error",
                    "message": "Internal server error",
                }
            },
        )