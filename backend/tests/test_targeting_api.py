"""Offline product-intelligence API. Health contracts stay unchanged."""

from __future__ import annotations

import httpx
import pytest

from app.core.config import APP_VERSION, SERVICE_NAME


@pytest.mark.asyncio
async def test_health_and_readiness_contracts_remain(client: httpx.AsyncClient) -> None:
    health = await client.get("/health")
    ready = await client.get("/ready")

    assert health.status_code == 200
    assert health.json() == {
        "status": "ok",
        "service": SERVICE_NAME,
        "version": APP_VERSION,
    }
    assert ready.status_code == 503
    assert ready.json() == {"status": "unavailable", "database": "not_configured"}


@pytest.mark.asyncio
async def test_product_intelligence_uses_the_fake_provider(client: httpx.AsyncClient) -> None:
    response = await client.post(
        "/api/v1/product-intelligence",
        json={
            "industry_id": "home_appliances",
            "product_description": "Residential dishwashers for export to importers in California.",
            "geography": {"country": "US", "regions": ["CA"]},
            "buyer_categories": ["importer"],
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["analysis_source"] == "fake_provider"
    assert body["industry_id"] == "home_appliances"
    assert body["product_profile"]["category_id"] == "residential_dishwashers"
    assert body["ideal_customer_profile"]["buyer_categories"] == ["importer"]
    assert body["ideal_customer_profile"]["geography"] == {"country": "US", "regions": ["CA"]}
    assert body["search_plan"]["queries"]
    assert "anthropic" not in response.text.casefold()
    assert "live model" not in response.text.casefold()


@pytest.mark.asyncio
async def test_product_intelligence_returns_validation_and_unknown_industry_errors(
    client: httpx.AsyncClient,
) -> None:
    invalid = await client.post(
        "/api/v1/product-intelligence",
        json={
            "industry_id": "home_appliances",
            "product_description": "short",
            "geography": {"country": "US", "regions": []},
        },
    )
    unknown = await client.post(
        "/api/v1/product-intelligence",
        json={
            "industry_id": "smart_parking",
            "product_description": "Residential dishwashers for export to importers in California.",
            "geography": {"country": "US", "regions": ["CA"]},
            "buyer_categories": ["importer"],
        },
    )

    assert invalid.status_code == 400
    assert invalid.json()["error"]["code"] == "validation_error"
    assert invalid.json()["error"]["retryable"] is False
    assert unknown.status_code == 404
    assert unknown.json()["error"]["code"] == "industry_not_found"
