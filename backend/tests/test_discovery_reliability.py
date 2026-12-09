"""Offline discovery reliability. These fixtures are not live buyer results."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

import pytest
from tests.network_guard import block_network
from tests.test_research_workflow import (
    MemoryStore,
    ScriptedFetch,
    ScriptedSearch,
    _product,
    _result,
    _usage,
)

from app.core.config import Settings
from app.domain.targeting import generate_targeting
from app.industry.loader import default_industry_pack_dir, load_industry_pack
from app.live_smoke import smoke_limits
from app.providers.budget import BudgetLimits
from app.providers.contracts import FetchRequest, FetchResponse, SearchResponse
from app.providers.errors import ProviderError
from app.providers.llm import FakeLlmProvider
from app.providers.registry import build_providers
from app.workflow.extraction import CompanyExtraction
from app.workflow.fetch_diagnostics import diagnose_fetch_failure
from app.workflow.research import run_research
from app.workflow.sources import classify_source, extract_leads

NOW = datetime(2026, 3, 15, tzinfo=UTC)
QUALIFIED_PAGE = """company-name: Harbor Appliance Imports
buyer-role: importer
us-presence: verified
product-attribute: residential_dishwashers
"""
FOREIGN_PAGE = """company-name: Rheinwerk Distribution
buyer-role: distributor
us-presence: verified
product-attribute: residential_dishwashers
headquarters: Germany
United States distribution covers California.
"""
MISSING_US_PAGE = """company-name: Overseas Appliance Trading
buyer-role: importer
product-attribute: residential_dishwashers
"""


@pytest.fixture(autouse=True)
def _no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    block_network(monkeypatch, "discovery reliability test opened a network socket")


def test_source_classes_follow_text_and_not_a_domain_list() -> None:
    report = classify_source(
        "Household dishwasher imports",
        "Comparative market analysis of household dishwashers.",
    )
    shipments = classify_source(
        "Dishwasher import shipments",
        "Top importing countries include the United States.",
    )
    directory = classify_source(
        "Supplier directory",
        "Listed distributor: Harbor Appliance Imports",
    )
    buyer = classify_source("Harbor catalog", "Our catalog of residential dishwashers.")
    unknown = classify_source("Harbor listing", "Catalog.")

    assert report[0] == "contextual_source"
    assert shipments[0] == "discovery_source"
    assert directory[0] == "discovery_source"
    assert extract_leads(*directory_text()) == ["Harbor Appliance Imports"]
    assert buyer[0] == "potential_buyer_website"
    assert unknown[0] == "unknown_source"
    assert "gtaic.ai" not in report[1]
    assert "volza.com" not in shipments[1]


def directory_text() -> tuple[str, str]:
    return ("Supplier directory", "Listed distributor: Harbor Appliance Imports")


def test_fetch_diagnostics_separate_website_denial_from_provider_codes() -> None:
    denied = diagnose_fetch_failure(
        ProviderError("authentication is required", code="provider_auth", status_code=403)
    )
    robots = diagnose_fetch_failure(
        ProviderError("robots.txt disallows this page", code="fetch_blocked")
    )
    timeout = diagnose_fetch_failure(
        ProviderError("timed out", code="provider_timeout", retryable=True)
    )
    redirect = diagnose_fetch_failure(
        ProviderError("redirect limit exceeded", code="fetch_blocked")
    )

    assert denied.error_category == "website_access_denied"
    assert denied.http_status == 403
    assert denied.retryable is False
    assert robots.error_category == "robots_denied"
    assert robots.robots_outcome == "denied"
    assert timeout.error_category == "timeout"
    assert timeout.retryable is True
    assert redirect.error_category == "redirect_blocked"
    assert "secret" not in denied.error_category


def test_company_extraction_schema_is_offline_validation() -> None:
    """A complete local schema does not prove a live Anthropic response."""
    payload = CompanyExtraction(
        canonical_name="Harbor Appliance Imports",
        name_excerpt="Harbor Appliance Imports",
        roles=["importer"],
        role_evidence=[{"role_id": "importer", "excerpt": "importer"}],
        us_presence="verified",
        presence_excerpt="United States",
        regions=["CA"],
        region_evidence=[{"value": "CA", "excerpt": "California"}],
        product_attributes=["residential_dishwashers"],
        attribute_evidence=[{"value": "residential_dishwashers", "excerpt": "dishwasher"}],
        characteristics=["imports_goods"],
        characteristic_evidence=[{"value": "imports_goods", "excerpt": "imports"}],
        signals=[
            {
                "directness": "direct",
                "signal_type": "procurement_opportunity",
                "source_date": "2026-03-01",
                "summary": "Open solicitation",
            }
        ],
    )
    restored = CompanyExtraction.model_validate(payload.model_dump())
    assert restored.canonical_name == "Harbor Appliance Imports"
    assert "live" not in CompanyExtraction.model_json_schema()["title"].casefold()


@pytest.mark.asyncio
async def test_query_plan_is_diverse_and_stays_inside_the_pack() -> None:
    pack = load_industry_pack(default_industry_pack_dir() / "home_appliances.yaml")
    result = await generate_targeting(_product(), pack, FakeLlmProvider())
    intents = [query.intent for query in result.search_plan.queries]
    texts = [query.text.casefold() for query in result.search_plan.queries]

    assert intents[0] == "official_company"
    assert "wholesale_catalog" in intents
    assert "dealer_network" in intents
    assert "private_label" in intents
    assert len(texts) == len(set(texts))
    assert len(result.search_plan.queries) <= 12
    assert all(query.rationale for query in result.search_plan.queries)
    assert smoke_limits().max_iterations == 2
    assert smoke_limits().max_search_queries == 2
    assert BudgetLimits().max_search_queries == 12
    assert BudgetLimits().max_iterations == 3
    assert BudgetLimits().max_llm_calls == 40


class RoutingSearch(ScriptedSearch):
    def __init__(self, routes: dict[str, list[object]]) -> None:
        super().__init__([])
        self.routes = routes

    async def search(self, request: object) -> SearchResponse:
        self.calls.append(request)  # type: ignore[arg-type]
        query = request.query.casefold()  # type: ignore[attr-defined]
        for marker, results in self.routes.items():
            if marker in query:
                return SearchResponse(
                    provider="fake_search",
                    provider_mode="fake",
                    query=request.query,  # type: ignore[attr-defined]
                    results=results[: request.limit],  # type: ignore[attr-defined]
                    usage=_usage("search"),
                )
        return SearchResponse(
            provider="fake_search",
            provider_mode="fake",
            query=request.query,  # type: ignore[attr-defined]
            results=[],
            usage=_usage("search"),
        )


class SelectiveFetch(ScriptedFetch):
    def __init__(self, pages: dict[str, str], failures: dict[str, ProviderError]) -> None:
        super().__init__(pages)
        self.failures = failures

    async def fetch(self, request: FetchRequest) -> FetchResponse:
        self.calls.append(request.url)
        failure = self.failures.get(request.url)
        if failure is not None:
            raise failure
        return await super().fetch(request)


async def _execute(
    search: ScriptedSearch,
    fetch: ScriptedFetch,
    limits: BudgetLimits,
) -> tuple[object, MemoryStore]:
    pack = load_industry_pack(default_industry_pack_dir() / "home_appliances.yaml")
    registry = build_providers(
        Settings(),
        search=search,  # type: ignore[arg-type]
        fetch=fetch,  # type: ignore[arg-type]
        limits=limits,
    )
    provider_run = registry.open_run("discovery-run", limits=limits)
    store = MemoryStore()
    outcome = await run_research(
        product=_product(),
        pack=pack,
        run=provider_run,
        sessions=store,  # type: ignore[arg-type]
        now=NOW,
    )
    return outcome, store


@pytest.mark.asyncio
async def test_second_search_finds_a_distributor_after_a_market_report() -> None:
    search = RoutingSearch(
        {
            "wholesale catalog": [
                _result(
                    "https://harbor.example/catalog",
                    "Harbor catalog",
                    "Our catalog of residential dishwashers.",
                    1,
                )
            ],
            "company": [
                _result(
                    "https://reports.example/analysis",
                    "Household dishwasher imports",
                    "Comparative market analysis of household dishwashers.",
                    1,
                )
            ],
        }
    )
    outcome, store = await _execute(
        search,
        ScriptedFetch({"https://harbor.example/catalog": QUALIFIED_PAGE}),
        BudgetLimits(target_qualified=1, max_iterations=2, max_search_queries=2),
    )

    assert "company" in search.calls[0].query.casefold()
    assert "wholesale catalog" in search.calls[1].query.casefold()
    assert outcome.qualified  # type: ignore[attr-defined]
    assert outcome.qualified[0].domain == "harbor.example"  # type: ignore[attr-defined]
    assert store.discoveries
    assert store.checkpoints


@pytest.mark.asyncio
async def test_a_named_directory_lead_resolves_inside_the_search_budget() -> None:
    search = RoutingSearch(
        {
            "company": [
                _result(
                    "https://directory.example/list",
                    "Supplier directory",
                    "Listed distributor: Harbor Appliance Imports",
                    1,
                )
            ],
            "official website": [
                _result(
                    "https://harbor.example/catalog",
                    "Harbor Appliance Imports",
                    "Official website and our catalog.",
                    1,
                )
            ],
        }
    )
    outcome, store = await _execute(
        search,
        ScriptedFetch({"https://harbor.example/catalog": QUALIFIED_PAGE}),
        BudgetLimits(target_qualified=1, max_iterations=2, max_search_queries=2),
    )

    assert any("official website" in call.query.casefold() for call in search.calls)
    assert len(search.calls) == 2
    assert outcome.qualified[0].domain == "harbor.example"  # type: ignore[attr-defined]
    assert any(row.get("lead_name") == "Harbor Appliance Imports" for row in store.discoveries)
    assert all(company.domain != "directory.example" for company in outcome.companies)  # type: ignore[attr-defined]


@pytest.mark.asyncio
async def test_access_denial_is_recorded_and_another_public_page_can_be_used() -> None:
    denied = "https://harbor.example/private"
    public = "https://harbor.example/catalog"
    search = ScriptedSearch(
        [
            [
                _result(denied, "Harbor private", "Our catalog is restricted.", 1),
                _result(public, "Harbor catalog", "Our catalog of residential dishwashers.", 2),
            ]
        ]
    )
    outcome, store = await _execute(
        search,
        SelectiveFetch(
            {public: QUALIFIED_PAGE},
            {
                denied: ProviderError(
                    "authentication is required",
                    code="provider_auth",
                    status_code=403,
                )
            },
        ),
        BudgetLimits(target_qualified=1, max_iterations=1, max_pages_per_company=1),
    )

    assert store.fetch_attempts[0]["error_category"] == "website_access_denied"
    assert store.fetch_attempts[0]["http_status"] == 403
    assert outcome.qualified  # type: ignore[attr-defined]
    assert store.fetch_attempts[0]["company_id"] == outcome.qualified[0].company_id  # type: ignore[attr-defined]


@pytest.mark.asyncio
async def test_cancellation_keeps_partial_discovery_records() -> None:
    search = ScriptedSearch(
        [
            [
                _result(
                    "https://reports.example/analysis",
                    "Household dishwasher imports",
                    "Comparative market analysis of household dishwashers.",
                    1,
                ),
                _result(
                    "https://harbor.example/catalog",
                    "Harbor catalog",
                    "Our catalog of residential dishwashers.",
                    2,
                ),
            ]
        ]
    )
    store = MemoryStore()
    pack = load_industry_pack(default_industry_pack_dir() / "home_appliances.yaml")
    registry = build_providers(
        Settings(),
        search=search,  # type: ignore[arg-type]
        fetch=ScriptedFetch(
            {"https://harbor.example/catalog": QUALIFIED_PAGE},
            cancel_on="https://harbor.example/catalog",
        ),  # type: ignore[arg-type]
        limits=BudgetLimits(target_qualified=1, max_iterations=1),
    )
    with pytest.raises(asyncio.CancelledError):
        await run_research(
            product=_product(),
            pack=pack,
            run=registry.open_run(
                "cancel-run",
                limits=BudgetLimits(target_qualified=1, max_iterations=1),
            ),
            sessions=store,  # type: ignore[arg-type]
            now=NOW,
        )

    assert store.runs[next(iter(store.runs))].status == "cancelled"
    assert store.discoveries
    assert store.fetch_attempts == []


@pytest.mark.asyncio
async def test_foreign_headquarters_with_verified_us_activity_can_qualify() -> None:
    search = ScriptedSearch(
        [
            [
                _result(
                    "https://rheinwerk.example/about",
                    "Rheinwerk",
                    "Our catalog covers United States distribution.",
                    1,
                )
            ]
        ]
    )
    outcome, _store = await _execute(
        search,
        ScriptedFetch({"https://rheinwerk.example/about": FOREIGN_PAGE}),
        BudgetLimits(target_qualified=1, max_iterations=1),
    )

    assert outcome.qualified[0].domain == "rheinwerk.example"  # type: ignore[attr-defined]
    assert outcome.qualified[0].qualification == "qualified"  # type: ignore[attr-defined]


@pytest.mark.asyncio
async def test_missing_us_presence_rejects_a_otherwise_relevant_company() -> None:
    search = ScriptedSearch(
        [
            [
                _result(
                    "https://overseas.example/about",
                    "Overseas",
                    "Our catalog of residential dishwashers.",
                    1,
                )
            ]
        ]
    )
    outcome, _store = await _execute(
        search,
        ScriptedFetch({"https://overseas.example/about": MISSING_US_PAGE}),
        BudgetLimits(target_qualified=1, max_iterations=1),
    )

    company = outcome.companies[0]  # type: ignore[attr-defined]
    assert company.qualification == "unqualified"
    assert company.earned > 0
    assert not outcome.qualified  # type: ignore[attr-defined]


@pytest.mark.asyncio
async def test_irrelevant_results_finish_with_zero_qualified_buyers() -> None:
    search = ScriptedSearch(
        [
            [
                _result(
                    "https://reports.example/analysis",
                    "Household dishwasher imports",
                    "Comparative market analysis of household dishwashers.",
                    1,
                ),
                _result(
                    "https://shipments.example/counts",
                    "Dishwasher import shipments",
                    "Top importing countries include the United States.",
                    2,
                ),
            ],
            [
                _result(
                    "https://jobs.example/openings",
                    "Careers at Appliance Desk",
                    "We are hiring a dishwasher analyst.",
                    1,
                )
            ],
        ]
    )
    outcome, store = await _execute(
        search,
        ScriptedFetch({}),
        BudgetLimits(target_qualified=1, max_iterations=2, max_search_queries=2),
    )

    assert outcome.qualified == []  # type: ignore[attr-defined]
    assert outcome.companies == []  # type: ignore[attr-defined]
    assert outcome.status == "completed"  # type: ignore[attr-defined]
    assert {row["publisher_domain"] for row in store.discoveries} == {
        "reports.example",
        "shipments.example",
        "jobs.example",
    }
    assert fetch_was_not_used(store)


def fetch_was_not_used(store: MemoryStore) -> bool:
    return store.fetch_attempts == []


@pytest.mark.asyncio
async def test_concurrent_runs_keep_independent_state() -> None:
    async def once(url: str) -> tuple[object, MemoryStore]:
        return await _execute(
            ScriptedSearch([[_result(url, "Harbor catalog", "Our catalog.", 1)]]),
            ScriptedFetch({url: QUALIFIED_PAGE}),
            BudgetLimits(target_qualified=1, max_iterations=1, max_search_queries=1),
        )

    first, second = await asyncio.gather(
        once("https://one.example/catalog"),
        once("https://two.example/catalog"),
    )
    assert first[0].run_id != second[0].run_id  # type: ignore[attr-defined]
    assert first[1].queries[0][2] != second[1].queries[0][2] or first[0].run_id != second[0].run_id
    assert {company.domain for company in first[0].companies} == {"one.example"}  # type: ignore[attr-defined]
    assert {company.domain for company in second[0].companies} == {"two.example"}  # type: ignore[attr-defined]


@pytest.mark.asyncio
async def test_stage_three_trade_pages_do_not_become_buyers() -> None:
    search = ScriptedSearch(
        [
            [
                _result(
                    "https://reports.example/842211",
                    "US Household Dishwasher Imports & Suppliers",
                    "Market analysis. Korea 33.89 percent. China 26.67 percent.",
                    1,
                ),
                _result(
                    "https://shipments.example/import",
                    "Dishwasher Imports in World",
                    "Import data. Top importing countries include United States 5193.",
                    2,
                ),
            ]
        ]
    )
    outcome, store = await _execute(
        search,
        SelectiveFetch(
            {},
            {
                "https://reports.example/842211": ProviderError(
                    "robots.txt disallows this page",
                    code="fetch_blocked",
                ),
                "https://shipments.example/import": ProviderError(
                    "authentication is required",
                    code="provider_auth",
                    status_code=401,
                ),
            },
        ),
        BudgetLimits(target_qualified=2, max_iterations=1, max_search_queries=2),
    )

    assert outcome.qualified == []  # type: ignore[attr-defined]
    assert outcome.companies == []  # type: ignore[attr-defined]
    assert outcome.stop_reason == "iterations_exhausted"  # type: ignore[attr-defined]
    assert len(search.calls) == 1
    assert store.discoveries
    assert store.fetch_attempts == []
