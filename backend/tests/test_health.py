"""Health endpoint contract."""

from __future__ import annotations

import httpx
import pytest

from app.api import health
from app.core.config import APP_VERSION, SERVICE_NAME


@pytest.mark.asyncio
async def test_health_contract(client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail_if_called(_database_url: str) -> bool:
        raise AssertionError("health must not probe the database")

    monkeypatch.setattr(health, "probe_database", fail_if_called)
    response = await client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": SERVICE_NAME,
        "version": APP_VERSION,
    }
    assert response.json()["version"] == "0.1.0"
    assert response.json()["service"] == "buyerscout-api"
