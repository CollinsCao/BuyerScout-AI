"""Concurrent live-mode runs with mocked transports. No test opens a socket."""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime

import httpx
import pytest
from pydantic import SecretStr
from tests.network_guard import block_network
from tests.test_research_workflow import MemoryStore

from app.core.config import Settings
from app.domain.contracts import GeographicConstraint, ProductInput
from app.industry.loader import default_industry_pack_dir, load_industry_pack
from app.providers.budget import BudgetLimits
from app.providers.contracts import (
    ProcurementRequest,
    ProviderUsage,
    SearchRequest,
    SearchResponse,
    SearchResult,
)
from app.providers.direct_fetch import DirectPageFetcher
from app.providers.errors import ProviderError
from app.providers.fakes import FakePageFetchProvider, FakeSearchProvider
from app.providers.llm import FakeLlmProvider
from app.providers.policy import RequestPolicy
from app.providers.registry import build_providers
from app.providers.samgov import SamGovProcurementProvider
from app.providers.tavily import TavilySearchProvider
from app.providers.url_policy import ExampleDnsResolver, UrlPolicy
from app.workflow.research import run_research

_NOW = datetime(2026, 12, 8, tzinfo=UTC)
_PAGE = "https://importer.example/catalog"


def _settings() -> Settings:
    return Settings(
        live_mode=True,
        tavily_api_key=SecretStr("tvly-test"),
        anthropic_api_key=SecretStr("sk-test"),
        anthropic_model="claude-haiku-5-5",
    )


def _product() -> ProductInput:
    return ProductInput(
        industry_id="home_appliances",
        product_description=(
            "Residential dishwashers sold to United States importers and distributors."
        ),
        geography=GeographicConstraint(country="US"),
        buyer_categories=["importer", "distributor"],
    )


@pytest.fixture(autouse=True)
def _no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    block_network(monkeypatch, "live multi-run test opened a network socket")


def _registry(**overrides: object) -> object:
    arguments: dict[str, object] = {
        "search": FakeSearchProvider(),
        "fetch": FakePageFetchProvider(),
        "llm": FakeLlmProvider(),
        "url_policy": UrlPolicy(ExampleDnsResolver()),
    }
    arguments.update(overrides)
    return build_providers(_settings(), **arguments)  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_two_live_runs_keep_separate_budgets_and_queries() -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        import json

        body = json.loads(request.content.decode())
        seen.append(body["query"])
        assert "offset" not in body
        return httpx.Response(200, json={"results": [], "usage": {"credits": 1}})

    registry = _registry(
        search=TavilySearchProvider("tvly-test", transport=httpx.MockTransport(handler))
    )
    first = registry.open_run("run-a")  # type: ignore[attr-defined]
    second = registry.open_run("run-b")  # type: ignore[attr-defined]
    await asyncio.gather(
        first.search(SearchRequest(query="query-a", limit=1, timeout_seconds=5, run_id="run-a")),
        second.search(SearchRequest(query="query-b", limit=1, timeout_seconds=5, run_id="run-b")),
    )

    assert sorted(seen) == ["query-a", "query-b"]
    assert first.budget.attempted["search"] == 1
    assert second.budget.attempted["search"] == 1
    assert first.reported_units["search"] == 1
    assert second.reported_units["search"] == 1
    assert first.mode == "live"
    assert second.mode == "live"


@pytest.mark.asyncio
async def test_sam_gov_calls_do_not_share_a_page_cursor() -> None:
    offsets: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        offsets.append(request.url.params.get("offset"))
        return httpx.Response(200, json={"opportunitiesData": []})

    provider = SamGovProcurementProvider(
        "sam-test",
        transport=httpx.MockTransport(handler),
        today=lambda: date(2026, 12, 8),
        now=lambda: _NOW,
    )
    registry = _registry(procurement=provider)
    first = registry.open_run("sam-a")  # type: ignore[attr-defined]
    second = registry.open_run("sam-b")  # type: ignore[attr-defined]
    await asyncio.gather(
        first.search_opportunities(
            ProcurementRequest(query="dishwasher", limit=1, timeout_seconds=5, run_id="sam-a")
        ),
        second.search_opportunities(
            ProcurementRequest(query="range hood", limit=1, timeout_seconds=5, run_id="sam-b")
        ),
    )

    assert offsets == ["0", "0"]
    assert first.budget.attempted["procurement"] == 1
    assert second.budget.attempted["procurement"] == 1


@pytest.mark.asyncio
async def test_a_retry_consumes_another_attempt_and_a_timeout_is_not_refunded() -> None:
    calls = {"count": 0}

    def handler(_request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        if calls["count"] == 1:
            return httpx.Response(503, json={})
        return httpx.Response(200, json={"results": [], "usage": {"credits": 1}})

    async def no_sleep(_seconds: float) -> None:
        return None

    registry = _registry(
        search=TavilySearchProvider("tvly-test", transport=httpx.MockTransport(handler)),
        request_policy=RequestPolicy(max_attempts=2),
        sleep=no_sleep,
        jitter=lambda: 0.0,
    )
    run = registry.open_run("retry-run")  # type: ignore[attr-defined]
    await run.search(
        SearchRequest(query="retry me", limit=1, timeout_seconds=5, run_id="retry-run")
    )
    assert calls["count"] == 2
    assert run.budget.attempted["search"] == 2
    assert run.budget.failed["search"] == 1
    assert run.budget.succeeded["search"] == 1

    def timeout(_request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow")

    timed = _registry(
        search=TavilySearchProvider("tvly-test", transport=httpx.MockTransport(timeout)),
        request_policy=RequestPolicy(max_attempts=1),
    )
    timed_run = timed.open_run("timeout-run")  # type: ignore[attr-defined]
    with pytest.raises(ProviderError) as exc:
        await timed_run.search(
            SearchRequest(query="too slow", limit=1, timeout_seconds=5, run_id="timeout-run")
        )
    assert exc.value.code == "provider_timeout"
    assert timed_run.budget.attempted["search"] == 1
    assert timed_run.budget.failed["search"] == 1
    assert timed_run.budget.succeeded["search"] == 0


@pytest.mark.asyncio
async def test_cancellation_during_a_live_await_keeps_the_attempt() -> None:
    class Hung(httpx.AsyncBaseTransport):
        def __init__(self) -> None:
            self.started = asyncio.Event()
            self.closed = False

        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            del request
            self.started.set()
            await asyncio.Event().wait()
            message = "the hung request resumed"
            raise AssertionError(message)

        async def aclose(self) -> None:
            self.closed = True

    transport = Hung()
    registry = _registry(search=TavilySearchProvider("tvly-test", transport=transport))
    run = registry.open_run("cancel-run")  # type: ignore[attr-defined]
    task = asyncio.create_task(
        run.search(SearchRequest(query="hang", limit=1, timeout_seconds=5, run_id="cancel-run"))
    )
    await transport.started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert transport.closed is True
    assert run.budget.attempted["search"] == 1
    assert run.budget.failed["search"] == 1
    assert run.budget.succeeded["search"] == 0


def test_a_run_cannot_raise_the_approved_ceiling() -> None:
    registry = _registry(limits=BudgetLimits(max_search_queries=2))
    with pytest.raises(ProviderError) as exc:
        registry.open_run("too-high", limits=BudgetLimits(max_search_queries=3))  # type: ignore[attr-defined]
    assert exc.value.code == "validation_error"
    with pytest.raises(ValueError):
        BudgetLimits(max_search_queries=13)


@pytest.mark.asyncio
async def test_fake_and_live_runs_persist_separate_modes() -> None:
    class Boom:
        async def search(self, request: SearchRequest) -> SearchResponse:
            del request
            raise ProviderError("provider rejected the request", code="provider_upstream")

    pack = load_industry_pack(default_industry_pack_dir() / "home_appliances.yaml")

    async def execute(settings: Settings, store: MemoryStore) -> str:
        registry = build_providers(
            settings,
            search=Boom(),  # type: ignore[arg-type]
            fetch=FakePageFetchProvider(),
            llm=FakeLlmProvider(),
            url_policy=UrlPolicy(ExampleDnsResolver()),
            limits=BudgetLimits(max_search_queries=1, max_llm_calls=8),
        )
        outcome = await run_research(
            product=_product(),
            pack=pack,
            run=registry.open_run("mode-run"),
            sessions=store,  # type: ignore[arg-type]
            now=_NOW,
        )
        return store.runs[outcome.run_id].provider_mode

    fake_store = MemoryStore()
    live_store = MemoryStore()
    fake_mode, live_mode = await asyncio.gather(
        execute(Settings(), fake_store),
        execute(_settings(), live_store),
    )

    assert fake_mode == "fake"
    assert live_mode == "live"
    assert fake_store.runs.keys().isdisjoint(live_store.runs.keys())


@pytest.mark.asyncio
async def test_a_live_run_keeps_a_committed_company_when_a_later_search_fails() -> None:
    class ThenFail:
        def __init__(self) -> None:
            self.calls = 0

        async def search(self, request: SearchRequest) -> SearchResponse:
            self.calls += 1
            if self.calls > 1:
                raise ProviderError("provider rejected the request", code="provider_upstream")
            return SearchResponse(
                provider="tavily",
                provider_mode="live",
                query=request.query,
                results=[
                    SearchResult(
                        url=_PAGE,
                        title="Harbor Appliance Imports",
                        snippet="Catalog page.",
                        provider="tavily",
                        provider_mode="live",
                        retrieved_at=_NOW,
                        rank=1,
                    )
                ],
                usage=ProviderUsage(
                    operation="search",
                    provider="tavily",
                    attempted=1,
                    succeeded=1,
                    failed=0,
                    reported_units=1,
                ),
            )

    def transport_for(_address: str) -> httpx.MockTransport:
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/robots.txt":
                return httpx.Response(404)
            return httpx.Response(
                200,
                text="Harbor Appliance Imports distributes residential dishwashers.",
                headers={"content-type": "text/plain"},
            )

        return httpx.MockTransport(handler)

    registry = _registry(
        search=ThenFail(),
        fetch=DirectPageFetcher(transport_for=transport_for, now=lambda: _NOW),
        limits=BudgetLimits(max_iterations=2, target_qualified=5),
    )
    store = MemoryStore()
    outcome = await run_research(
        product=_product(),
        pack=load_industry_pack(default_industry_pack_dir() / "home_appliances.yaml"),
        run=registry.open_run("partial-run"),  # type: ignore[attr-defined]
        sessions=store,  # type: ignore[arg-type]
        now=_NOW,
    )

    assert outcome.status == "completed_partial"
    assert outcome.stop_reason == "provider_failure"
    assert len(store.companies) == 1
    assert store.runs[outcome.run_id].provider_mode == "live"
    assert store.runs[outcome.run_id].status == "completed_partial"


@pytest.mark.asyncio
async def test_cancelling_a_later_live_search_keeps_the_committed_company() -> None:
    class ThenHang:
        def __init__(self) -> None:
            self.calls = 0
            self.started_second = asyncio.Event()

        async def search(self, request: SearchRequest) -> SearchResponse:
            self.calls += 1
            if self.calls > 1:
                self.started_second.set()
                await asyncio.Event().wait()
            return SearchResponse(
                provider="tavily",
                provider_mode="live",
                query=request.query,
                results=[
                    SearchResult(
                        url=_PAGE,
                        title="Harbor Appliance Imports",
                        snippet="Catalog page.",
                        provider="tavily",
                        provider_mode="live",
                        retrieved_at=_NOW,
                        rank=1,
                    )
                ],
                usage=ProviderUsage(
                    operation="search",
                    provider="tavily",
                    attempted=1,
                    succeeded=1,
                    failed=0,
                ),
            )

    def transport_for(_address: str) -> httpx.MockTransport:
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/robots.txt":
                return httpx.Response(404)
            return httpx.Response(
                200,
                text="Harbor Appliance Imports distributes residential dishwashers.",
                headers={"content-type": "text/plain"},
            )

        return httpx.MockTransport(handler)

    search = ThenHang()
    registry = _registry(
        search=search,
        fetch=DirectPageFetcher(transport_for=transport_for, now=lambda: _NOW),
        limits=BudgetLimits(max_iterations=2, target_qualified=5),
    )
    store = MemoryStore()
    task = asyncio.create_task(
        run_research(
            product=_product(),
            pack=load_industry_pack(default_industry_pack_dir() / "home_appliances.yaml"),
            run=registry.open_run("cancel-later"),  # type: ignore[attr-defined]
            sessions=store,  # type: ignore[arg-type]
            now=_NOW,
        )
    )
    await search.started_second.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert len(store.companies) == 1
    assert store.runs[next(iter(store.runs))].status == "cancelled"
