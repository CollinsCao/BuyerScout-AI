"""Regression tests for the Phase 3 independent review."""

from __future__ import annotations

import asyncio
import json

import pytest
from pydantic import ValidationError
from tests.network_guard import block_network as _block_network

from app.core.config import Settings
from app.core.logging import configure_logging
from app.providers.budget import BudgetLimits
from app.providers.contracts import ConnectionTarget, ProcurementRequest, SearchRequest
from app.providers.errors import ProviderError
from app.providers.fakes import FakePageFetchProvider, FakeProcurementProvider, FakeSearchProvider
from app.providers.registry import build_providers
from app.providers.url_policy import UrlPolicy


class ManualClock:
    def __init__(self) -> None:
        self.now = 0.0

    def monotonic(self) -> float:
        return self.now


class SequencedResolver:
    def __init__(self, answers: list[list[str]]) -> None:
        self.answers = [list(item) for item in answers]

    def resolve(self, _host: str) -> list[str]:
        if not self.answers:
            message = "resolver was called again after its script ended"
            raise AssertionError(message)
        return self.answers.pop(0)


class SharedAddressResolver:
    def __init__(self) -> None:
        self.addresses = ["1.1.1.1"]

    def resolve(self, _host: str) -> list[str]:
        return self.addresses


class RateLimitOnce:
    def __init__(self) -> None:
        self.calls: list[SearchRequest] = []

    async def search(self, request: SearchRequest) -> object:
        self.calls.append(request)
        if len(self.calls) == 1:
            raise ProviderError(
                "slow down",
                code="provider_rate_limited",
                retryable=True,
                status_code=429,
                retry_after_seconds=45,
            )
        return await FakeSearchProvider(scenario="success").search(request)


def _search() -> SearchRequest:
    return SearchRequest(query="dishwasher importer", limit=5, timeout_seconds=5)


@pytest.fixture(autouse=True)
def _no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch, "review regression opened a network socket")


def test_connection_target_keeps_the_pin_immutable() -> None:
    target = ConnectionTarget(
        url="https://buyer.example/catalog",
        scheme="https",
        host="buyer.example",
        port=443,
        pinned_addresses=("1.1.1.1", "8.8.8.8"),
    )

    with pytest.raises(ValidationError):
        target.host = "127.0.0.1"
    with pytest.raises(ValidationError):
        ConnectionTarget(
            url="https://buyer.example/catalog",
            scheme="https",
            host="buyer.example",
            port=443,
            pinned_addresses=("buyer.example",),
        )
    assert target.pinned_addresses == ("1.1.1.1", "8.8.8.8")


@pytest.mark.asyncio
async def test_separate_runs_do_not_share_a_budget() -> None:
    search = FakeSearchProvider(scenario="success")
    registry = build_providers(Settings(), search=search)
    limits = BudgetLimits(max_search_queries=1)
    first = registry.open_run("run-a", limits=limits)
    second = registry.open_run("run-b", limits=limits)
    same_name = registry.open_run("run-a", limits=limits)

    await first.search(_search())
    with pytest.raises(ProviderError) as exhausted:
        await first.search(_search())
    await second.search(_search())

    assert exhausted.value.code == "budget_exhausted"
    assert first.budget is not second.budget
    assert first.budget is not same_name.budget
    assert first.budget.attempted["search"] == 1
    assert second.budget.attempted["search"] == 1
    assert same_name.budget.attempted["search"] == 0


@pytest.mark.asyncio
async def test_concurrent_calls_in_one_run_share_one_ledger() -> None:
    registry = build_providers(Settings(), search=FakeSearchProvider(scenario="success"))
    run = registry.open_run("run-shared", limits=BudgetLimits(max_search_queries=5))

    async def once() -> str:
        try:
            await run.search(_search())
        except ProviderError as exc:
            return exc.code
        return "ok"

    results = await asyncio.gather(*[once() for _ in range(20)])

    assert results.count("ok") == 5
    assert results.count("budget_exhausted") == 15
    assert run.budget.attempted["search"] == 5
    assert run.budget.succeeded["search"] == 5
    assert run.budget.reserved["search"] == 0


@pytest.mark.asyncio
async def test_fetch_receives_the_pinned_connection_target() -> None:
    fetch = FakePageFetchProvider(scenario="success")
    resolver = SharedAddressResolver()
    registry = build_providers(
        Settings(),
        fetch=fetch,
        url_policy=UrlPolicy(resolver),
    )
    await registry.open_run("run-pin").fetch("https://buyer.example/catalog")
    resolver.addresses.append("10.0.0.1")
    request = fetch.calls[0]

    assert request.connection is not None
    assert request.url == "https://buyer.example/catalog"
    assert request.connection.url == "https://buyer.example/catalog"
    assert request.connection.scheme == "https"
    assert request.connection.host == "buyer.example"
    assert request.connection.port == 443
    assert request.connection.pinned_addresses == ("1.1.1.1",)


@pytest.mark.asyncio
async def test_each_redirect_is_revalidated_before_the_next_pin() -> None:
    fetch = FakePageFetchProvider(script=["redirect", "success"])
    registry = build_providers(
        Settings(),
        fetch=fetch,
        url_policy=UrlPolicy(SequencedResolver([["1.1.1.1"], ["8.8.8.8"]])),
    )
    response = await registry.open_run("run-redirect").fetch("https://buyer.example/start")

    assert response.final_url == "https://buyer.example/landed"
    assert fetch.calls[0].connection is not None
    assert fetch.calls[1].connection is not None
    assert fetch.calls[0].connection.pinned_addresses == ("1.1.1.1",)
    assert fetch.calls[1].connection.host == "buyer.example"
    assert fetch.calls[1].connection.pinned_addresses == ("8.8.8.8",)
    assert fetch.calls[0].connection is not fetch.calls[1].connection

    denied = FakePageFetchProvider(script=["redirect"])
    denied_registry = build_providers(
        Settings(),
        fetch=denied,
        url_policy=UrlPolicy(SequencedResolver([["1.1.1.1"], ["127.0.0.1"]])),
    )
    with pytest.raises(ProviderError) as captured:
        await denied_registry.open_run("run-redirect-denied").fetch("https://buyer.example/start")

    assert captured.value.code == "fetch_blocked"
    assert len(denied.calls) == 1
    assert denied.calls[0].connection is not None
    assert denied.calls[0].connection.pinned_addresses == ("1.1.1.1",)


@pytest.mark.asyncio
async def test_run_deadline_is_separate_from_the_request_timeout() -> None:
    clock = ManualClock()
    search = FakeSearchProvider(scenario="success")
    registry = build_providers(Settings(), search=search, clock=clock)
    run = registry.open_run("run-deadline")

    assert run.deadline == 600
    extended = registry.open_run(
        "run-capped",
        limits=BudgetLimits(max_runtime_seconds=30),
        deadline=100,
    )
    assert extended.deadline == 30
    await run.search(_search())
    assert search.calls[0].timeout_seconds == 5

    clock.now = 590
    sleeps: list[float] = []

    async def sleep(seconds: float) -> None:
        sleeps.append(seconds)
        clock.now += seconds

    limited = RateLimitOnce()
    limited_registry = build_providers(
        Settings(),
        search=limited,
        clock=clock,
        sleep=sleep,
    )
    with pytest.raises(ProviderError) as captured:
        await limited_registry.open_run("run-near-deadline", deadline=600).search(_search())

    assert captured.value.code == "provider_rate_limited"
    assert sleeps == []
    assert limited.calls[0].timeout_seconds == 5


@pytest.mark.asyncio
async def test_logs_keep_the_attempt_number_apart_from_budget_consumption(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging(Settings())
    registry = build_providers(Settings(), search=FakeSearchProvider(scenario="success"))
    run = registry.open_run("run-log")
    await run.search(_search())
    await run.search(_search())
    lines = [
        json.loads(line)
        for line in capsys.readouterr().out.splitlines()
        if '"message": "provider operation"' in line
    ]

    assert [line["attempt"] for line in lines] == [1, 1]
    assert [line["budget_consumed"] for line in lines] == [1, 2]
    assert lines[0]["run_id"] == "run-log"
    assert "url" not in lines[0]
    assert "body" not in lines[0]


@pytest.mark.asyncio
async def test_requests_cannot_claim_a_different_run_from_their_owner() -> None:
    search = FakeSearchProvider(scenario="success")
    procurement = FakeProcurementProvider(scenario="success")
    registry = build_providers(Settings(), search=search, procurement=procurement)
    run = registry.open_run("run-owner")

    with pytest.raises(ProviderError) as search_mismatch:
        await run.search(
            SearchRequest(
                query="dishwasher importer",
                limit=5,
                timeout_seconds=5,
                run_id="run-other",
            )
        )
    with pytest.raises(ProviderError) as procurement_mismatch:
        await run.search_opportunities(
            ProcurementRequest(query="dishwasher", limit=5, timeout_seconds=5, run_id="run-other")
        )
    found = await run.search(
        SearchRequest(query="dishwasher importer", limit=5, timeout_seconds=5)
    )
    notices = await run.search_opportunities(
        ProcurementRequest(query="dishwasher", limit=5, timeout_seconds=5)
    )

    assert search_mismatch.value.code == "validation_error"
    assert procurement_mismatch.value.code == "validation_error"
    assert search.calls[0].run_id == "run-owner"
    assert procurement.calls[0].run_id == "run-owner"
    assert found.provider_mode == "fake"
    assert notices.provider_mode == "fake"
    assert run.budget.attempted["search"] == 1
    assert run.budget.attempted["procurement"] == 1


def test_caller_limits_cannot_exceed_the_registry_limits() -> None:
    registry = build_providers(Settings(), limits=BudgetLimits(max_search_queries=2))

    with pytest.raises(ProviderError) as captured:
        registry.open_run("run-capped", limits=BudgetLimits(max_search_queries=3))

    assert captured.value.code == "validation_error"
    lowered = registry.open_run("run-capped", limits=BudgetLimits(max_search_queries=1))
    assert lowered.budget.limits.max_search_queries == 1
