"""Readiness stays honest when PostgreSQL is not available."""

from __future__ import annotations

import httpx
import pytest

from app.api import health
from app.core.config import Settings
from app.main import create_app


@pytest.mark.asyncio
async def test_ready_when_database_url_is_unset(
    client: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_if_called(_database_url: str) -> bool:
        raise AssertionError("readiness must not probe when the database URL is unset")

    monkeypatch.setattr(health, "probe_database", fail_if_called)
    response = await client.get("/ready")

    assert response.status_code == 503
    assert response.json() == {"status": "unavailable", "database": "not_configured"}


@pytest.mark.asyncio
async def test_blank_database_url_is_not_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BUYERSCOUT_DATABASE_URL", "   ")

    def fail_if_called(_database_url: str) -> bool:
        raise AssertionError("a blank database URL is not a configured database")

    monkeypatch.setattr(health, "probe_database", fail_if_called)
    application = create_app(Settings())
    transport = httpx.ASGITransport(app=application)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http_client:
        response = await http_client.get("/ready")

    assert response.status_code == 503
    assert response.json()["database"] == "not_configured"


@pytest.mark.asyncio
async def test_configured_database_that_cannot_be_reached_is_not_ready() -> None:
    settings = Settings(
        database_url="postgresql://buyerscout:buyerscout@127.0.0.1:1/buyerscout",
    )
    application = create_app(settings)
    transport = httpx.ASGITransport(app=application)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http_client:
        response = await http_client.get("/ready")

    assert response.status_code == 503
    assert response.json() == {"status": "unavailable", "database": "unreachable"}
