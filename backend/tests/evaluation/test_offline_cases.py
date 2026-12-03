"""Fixture evaluation for product intelligence.

Each case is authored by hand and executed with the offline fake provider.
Passing cases are not a live-model accuracy, precision, or recall result.
"""

from __future__ import annotations

import json

import pytest
from tests.evaluation.home_appliances_cases import CASES

from app.domain.contracts import ProductInput
from app.domain.targeting import generate_targeting
from app.industry.loader import default_industry_pack_dir, load_industry_pack
from app.providers.llm import FakeLlmProvider


@pytest.fixture
def home_pack():  # type: ignore[no-untyped-def]
    return load_industry_pack(default_industry_pack_dir() / "home_appliances.yaml")


@pytest.mark.asyncio
async def test_offline_home_appliance_cases(home_pack) -> None:  # type: ignore[no-untyped-def]
    assert len(CASES) >= 10
    failures: list[str] = []
    for case in CASES:
        product = ProductInput.model_validate(
            {
                "industry_id": "home_appliances",
                "product_description": case["description"],
                "geography": {"country": "US", "regions": case["regions"]},
                "buyer_categories": case["buyer_categories"],
            }
        )
        result = await generate_targeting(product, home_pack, FakeLlmProvider())
        rendered = json.dumps(result.model_dump(mode="json"))
        problems: list[str] = []
        if result.analysis_source != "fake_provider":
            problems.append("analysis_source")
        if result.product_profile.category_id != case["category_id"]:
            problems.append(f"category={result.product_profile.category_id}")
        if result.ideal_customer_profile.geography.regions != case["regions"]:
            problems.append("regions")
        expected_roles = case["buyer_categories"] or [
            role.id for role in home_pack.roles if role.buyer_compatible
        ]
        if result.ideal_customer_profile.buyer_categories != expected_roles:
            problems.append(f"roles={result.ideal_customer_profile.buyer_categories}")
        if case["uncertainties"] and not result.product_profile.uncertainties:
            problems.append("uncertainties")
        if result.product_profile.attributes:
            problems.append("fabricated attributes")
        buyer_queries = [
            query for query in result.search_plan.queries if query.purpose == "buyer_discovery"
        ]
        competitor_queries = [
            query for query in result.search_plan.queries if query.purpose == "competitor_research"
        ]
        label = case["buyer_query_label"]
        if label and not any(label in query.text for query in buyer_queries):
            problems.append("buyer query")
        if case["competitor_query"] and not competitor_queries:
            problems.append("missing competitor query")
        if not case["competitor_query"] and competitor_queries:
            problems.append("unexpected competitor query")
        for role_id in case["absent_roles"]:
            if role_id in result.ideal_customer_profile.buyer_categories:
                problems.append(f"unexpected role {role_id}")
        folded = rendered.casefold()
        for forbidden in case["forbidden_text"]:
            if forbidden.casefold() in folded:
                problems.append(f"forbidden {forbidden}")
        query_texts = [query.text.casefold() for query in result.search_plan.queries]
        if len(query_texts) != len(set(query_texts)) or len(query_texts) > 12:
            problems.append("query budget")
        if "job_board" not in result.ideal_customer_profile.exclusion_criteria:
            problems.append("job_board exclusion")
        if problems:
            failures.append(f"{case['case_id']}: {', '.join(problems)}")

    assert failures == []
