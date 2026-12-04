"""FastAPI application factory."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api.health import router
from app.api.targeting import error_body
from app.api.targeting import router as targeting_router
from app.core.config import Settings, load_settings
from app.core.logging import configure_logging
from app.domain.errors import TargetingError
from app.industry.loader import default_industry_pack_dir, load_industry_packs
from app.providers.errors import ProviderError
from app.providers.registry import build_providers

logger = logging.getLogger("buyerscout.lifecycle")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Record process start and stop without configuration secrets."""
    if not isinstance(app.state.settings, Settings):
        message = "Application settings are not configured"
        raise RuntimeError(message)
    logger.info("application started")
    yield
    logger.info("application stopped")


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the API with explicit settings and JSON logging."""
    resolved = settings if settings is not None else load_settings()
    configure_logging(resolved)
    application = FastAPI(
        title="BuyerScout AI",
        version=resolved.version,
        lifespan=lifespan,
    )
    application.state.settings = resolved
    pack_dir = (
        Path(resolved.industry_pack_dir)
        if resolved.industry_pack_dir
        else default_industry_pack_dir()
    )
    application.state.industry_packs = load_industry_packs(pack_dir)
    try:
        providers = build_providers(resolved)
    except ProviderError as exc:
        raise RuntimeError(exc.message) from exc
    application.state.providers = providers
    application.state.llm = providers.llm
    application.include_router(router)
    application.include_router(targeting_router)
    application.add_exception_handler(TargetingError, _targeting_error)
    application.add_exception_handler(RequestValidationError, _validation_error)
    return application


async def _targeting_error(_request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, TargetingError):
        message = "product intelligence failed"
        raise RuntimeError(message)
    return JSONResponse(
        status_code=exc.status_code,
        content=error_body(exc.code, exc.message, retryable=exc.retryable),
    )


async def _validation_error(_request: Request, exc: Exception) -> JSONResponse:
    message = "request validation failed"
    if isinstance(exc, RequestValidationError) and exc.errors():
        raw = exc.errors()[0].get("msg", message)
        if isinstance(raw, str):
            message = raw.removeprefix("Value error, ")
    return JSONResponse(
        status_code=400,
        content=error_body("validation_error", message, retryable=False),
    )


app = create_app()
