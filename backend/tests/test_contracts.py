"""Bounds and explicit unknowns for the Phase 2 contracts."""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from app.domain.contracts import (
    GeographicConstraint,
    Knowledge,
    ProductAttribute,
    ProductInput,
    SearchPlan,
    SearchQuery,
)


def _product(**overrides: object) -> ProductInput:
    payload: dict[str, object] = {
        "industry_id": "home_appliances",
        "product_description": "Residential dishwashers for export to U.S. importers.",
        "geography": {"country": "US", "regions": ["CA"]},
        "buyer_categories": ["importer"],
    }
    payload.update(overrides)
    return ProductInput.model_validate(payload)


def test_valid_product_input_keeps_geography_and_roles() -> None:
    product = _product()

    assert product.industry_id == "home_appliances"
    assert product.geography.country == "US"
    assert product.geography.regions == ["CA"]
    assert product.buyer_categories == ["importer"]
    assert product.characteristics == []
    assert product.exclusions == []


def test_product_input_rejects_short_long_and_blank_descriptions() -> None:
    with pytest.raises(ValidationError):
        _product(product_description="too short")
    with pytest.raises(ValidationError):
        _product(product_description="x" * 5001)
    with pytest.raises(ValidationError):
        _product(product_description=" " * 30)


def test_geography_rejects_non_us_country_and_unknown_region() -> None:
    with pytest.raises(ValidationError):
        GeographicConstraint.model_validate({"country": "CN", "regions": []})
    with pytest.raises(ValidationError):
        GeographicConstraint.model_validate({"country": "US", "regions": ["ZZ"]})
    with pytest.raises(ValidationError):
        GeographicConstraint.model_validate({"country": "US", "regions": ["CA", "CA"]})


def test_product_input_bounds_role_identifiers() -> None:
    with pytest.raises(ValidationError):
        _product(buyer_categories=["Importer"])
    with pytest.raises(ValidationError):
        _product(buyer_categories=[f"role_{index}" for index in range(21)])


def test_missing_attribute_cannot_carry_a_value() -> None:
    with pytest.raises(ValidationError):
        ProductAttribute(
            id="voltage",
            label="Voltage",
            value="480V",
            knowledge=Knowledge.MISSING,
        )
    missing = ProductAttribute(
        id="voltage",
        label="Voltage",
        value=None,
        knowledge=Knowledge.MISSING,
    )
    assert missing.value is None


def test_search_plan_rejects_duplicates_and_queries_over_the_budget() -> None:
    query = SearchQuery(
        text="Residential dishwashers Importer California, United States",
        purpose="buyer_discovery",
    )
    with pytest.raises(ValidationError):
        SearchPlan(queries=[query, query], duplicate_queries_removed=0, truncated=False)
    with pytest.raises(ValidationError):
        SearchPlan(
            queries=[
                SearchQuery(
                    text=f"Residential dishwashers buyer {index}",
                    purpose="buyer_discovery",
                )
                for index in range(13)
            ],
            duplicate_queries_removed=0,
            truncated=False,
        )


def test_product_input_json_round_trip() -> None:
    product = _product()
    restored = ProductInput.model_validate_json(json.dumps(product.model_dump(mode="json")))

    assert restored == product
