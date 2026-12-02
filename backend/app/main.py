"""FastAPI application factory."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.health import router
from app.core.config import Settings, load_settings
from app.core.logging import configure_logging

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
    application.include_router(router)
    return application


app = create_app()
