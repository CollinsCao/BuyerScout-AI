"""Research API checks that do not need PostgreSQL."""

from __future__ import annotations

import httpx
import pytest

from app.core.config import Settings
from app.main import create_app

_DESCRIPTION = "Residential dishwashers sold to United States importers and distributors."


def _body() -> dict[str, object]:
    return {
        "industry_id": "home_appliances",
        "product_description": _DESCRIPTION,
        "target_geography": {"country": "US"},
        "buyer_categories": ["importer"],
    }


@pytest.mark.asyncio
async def test_openapi_documents_research_routes(client: httpx.AsyncClient) -> None:
    document = await client.get("/openapi.json")
    paths = document.json()["paths"]

    assert document.status_code == 200
    for path in (
        "/api/v1/industries",
        "/api/v1/industries/{industry_id}",
        "/api/v1/research-runs",
        "/api/v1/research-runs/{run_id}",
        "/api/v1/research-runs/{run_id}/cancel",
        "/api/v1/research-runs/{run_id}/companies",
        "/api/v1/research-runs/{run_id}/companies/{company_id}",
        "/api/v1/research-runs/{run_id}/export.csv",
    ):
        assert path in paths


@pytest.mark.asyncio
async def test_industries_and_invalid_runs_do_not_need_a_database(
    client: httpx.AsyncClient,
) -> None:
    industries = await client.get("/api/v1/industries")
    missing = await client.get("/api/v1/industries/not_an_industry")
    country = await client.post(
        "/api/v1/research-runs",
        json=_body() | {"target_geography": {"country": "CA"}},
    )
    role = await client.post(
        "/api/v1/research-runs",
        json=_body() | {"buyer_categories": ["not_a_real_role"]},
    )
    ceiling = await client.post(
        "/api/v1/research-runs",
        json=_body() | {"limits": {"target_qualified": 11}},
    )
    unconfigured = await client.post("/api/v1/research-runs", json=_body())

    assert industries.status_code == 200
    assert industries.json()["industries"][0]["id"] == "home_appliances"
    assert industries.json()["demo_mode"] is False
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "industry_not_found"
    assert country.status_code == 400
    assert country.json()["error"]["code"] == "validation_error"
    assert role.status_code == 400
    assert role.json()["error"]["code"] == "validation_error"
    assert ceiling.status_code == 400
    assert ceiling.json()["error"]["code"] == "validation_error"
    assert unconfigured.status_code == 503
    assert unconfigured.json()["error"]["code"] == "not_configured"


@pytest.mark.asyncio
async def test_a_database_failure_does_not_return_the_secret_or_a_traceback() -> None:
    application = create_app(
        Settings(
            database_url="postgresql+psycopg://buyerscout:leak-me@127.0.0.1:1/buyerscout_test"
        )
    )
    transport = httpx.ASGITransport(app=application)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/api/v1/research-runs", json=_body())

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "database_unavailable"
    assert "leak-me" not in response.text
    assert "Traceback" not in response.text


@pytest.mark.asyncio
async def test_dashboard_origin_can_call_the_local_api(client: httpx.AsyncClient) -> None:
    allowed = await client.get("/health", headers={"Origin": "http://127.0.0.1:3000"})
    alias = await client.get("/health", headers={"Origin": "http://localhost:3000"})
    other = await client.get("/health", headers={"Origin": "https://example.com"})

    assert allowed.headers["access-control-allow-origin"] == "http://127.0.0.1:3000"
    assert alias.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert "access-control-allow-origin" not in other.headers
