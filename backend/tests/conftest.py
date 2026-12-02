"""Test isolation for the API foundation."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator, Iterator

import httpx
import pytest

os.environ["BUYERSCOUT_DISABLE_ENV_FILE"] = "1"
for _name in list(os.environ):
    if _name.startswith("BUYERSCOUT_") and _name != "BUYERSCOUT_DISABLE_ENV_FILE":
        del os.environ[_name]

from app.core.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402


@pytest.fixture(autouse=True)
def isolated_environment(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Keep each test off the developer environment and the local .env file."""
    for name in list(os.environ):
        if name.startswith("BUYERSCOUT_") and name != "BUYERSCOUT_DISABLE_ENV_FILE":
            monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("BUYERSCOUT_DISABLE_ENV_FILE", "1")
    yield


@pytest.fixture
async def client() -> AsyncIterator[httpx.AsyncClient]:
    application = create_app(Settings())
    transport = httpx.ASGITransport(app=application)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http_client:
        yield http_client
