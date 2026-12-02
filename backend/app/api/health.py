"""Liveness and readiness routes."""

from __future__ import annotations

import asyncio
from typing import Literal

import psycopg
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.core.config import Settings

router = APIRouter()


class HealthResponse(BaseModel):
    status: Literal["ok"]
    service: str
    version: str


def get_settings(request: Request) -> Settings:
    settings = request.app.state.settings
    if not isinstance(settings, Settings):
        message = "Application settings are not configured"
        raise RuntimeError(message)
    return settings


def probe_database(database_url: str) -> bool:
    """Return whether PostgreSQL accepts a connection and answers SELECT 1."""
    normalized = database_url.replace("postgresql+psycopg://", "postgresql://", 1)
    try:
        with psycopg.connect(normalized, connect_timeout=1) as connection:
            connection.execute("SELECT 1")
    except (psycopg.Error, OSError):
        return False
    return True


@router.get("/health", response_model=HealthResponse)
async def health(settings: Settings = Depends(get_settings)) -> HealthResponse:
    return HealthResponse(status="ok", service=settings.service_name, version=settings.version)


@router.get("/ready")
async def ready(settings: Settings = Depends(get_settings)) -> JSONResponse:
    if settings.database_url is None:
        return JSONResponse(
            status_code=503,
            content={"status": "unavailable", "database": "not_configured"},
        )
    reached = await asyncio.to_thread(probe_database, settings.database_url.get_secret_value())
    if reached:
        return JSONResponse(status_code=200, content={"status": "ok", "database": "ok"})
    return JSONResponse(
        status_code=503,
        content={"status": "unavailable", "database": "unreachable"},
    )
