"""The composition root stays on fakes and applies fetch policy before a call."""

from __future__ import annotations

import socket

import pytest
from tests.network_guard import block_network as _block_network
from tests.test_url_policy import ScriptedResolver

from app.core.config import Settings
from app.providers.contracts import ProcurementRequest, SearchRequest
from app.providers.errors import ProviderError
from app.providers.fakes import FakePageFetchProvider, FakeProcurementProvider, FakeSearchProvider
from app.providers.policy import RequestPolicy
from app.providers.registry import build_providers
from app.providers.url_policy import UrlPolicy


def _search() -> SearchRequest:
    return SearchRequest(query="dishwasher importer", limit=5, timeout_seconds=5, run_id="run-1")


@pytest.fixture(autouse=True)
def _no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch, "provider composition opened a network socket")


def test_live_mode_is_rejected_before_any_adapter_is_constructed() -> None:
    def forbidden() -> FakeSearchProvider:
        message = "live adapter was constructed"
        raise AssertionError(message)

    with pytest.raises(ProviderError) as captured:
        build_providers(Settings(live_mode=True), search_factory=forbidden)

    assert captured.value.code == "live_providers_disabled"
    assert captured.value.retryable is False

    with pytest.raises(ProviderError) as demo_and_live:
        build_providers(Settings(live_mode=True, demo_mode=True), search_factory=forbidden)

    assert demo_and_live.value.code == "live_providers_disabled"


def test_missing_and_live_provider_names_fail_closed() -> None:
    registry = build_providers(Settings())

    with pytest.raises(ProviderError) as missing:
        registry.require("not-configured")
    with pytest.raises(ProviderError) as live:
        registry.require("tavily")

    assert missing.value.code == "validation_error"
    assert live.value.code == "live_providers_disabled"
    assert registry.mode == "fake"


@pytest.mark.asyncio
async def test_default_registry_searches_with_the_fake_provider() -> None:
    search = FakeSearchProvider(scenario="success")
    registry = build_providers(Settings(), search=search)
    run = registry.open_run("run-1")
    response = await run.search(_search())

    assert response.provider_mode == "fake"
    assert response.provider == "fake_search"
    assert run.budget.attempted["search"] == 1
    assert run.budget.succeeded["search"] == 1
    assert search.calls[0].run_id == "run-1"


@pytest.mark.asyncio
async def test_blocked_url_never_calls_the_fetch_provider() -> None:
    fetch = FakePageFetchProvider(scenario="success")
    registry = build_providers(Settings(), fetch=fetch)
    run = registry.open_run("run-1")

    with pytest.raises(ProviderError) as captured:
        await run.fetch("http://169.254.169.254/latest/meta-data/")

    assert captured.value.code == "fetch_blocked"
    assert fetch.calls == []
    assert run.budget.attempted["fetch"] == 0


@pytest.mark.asyncio
async def test_denylist_and_unsafe_redirect_stop_before_the_next_fetch() -> None:
    fetch = FakePageFetchProvider(script=["redirect_denied"])
    registry = build_providers(
        Settings(),
        fetch=fetch,
        url_policy=UrlPolicy(ScriptedResolver({"buyer.example": ["1.1.1.1"]})),
    )

    run = registry.open_run("run-2")
    with pytest.raises(ProviderError) as denied:
        await run.fetch("https://www.linkedin.com/company/example")
    assert denied.value.code == "fetch_blocked"
    assert fetch.calls == []

    with pytest.raises(ProviderError) as redirected:
        await run.fetch("https://buyer.example/start")

    assert redirected.value.code == "fetch_blocked"
    assert len(fetch.calls) == 1
    assert run.budget.attempted["fetch"] == 1


@pytest.mark.asyncio
async def test_successful_redirect_is_followed_only_after_each_target_is_validated() -> None:
    fetch = FakePageFetchProvider(script=["redirect", "success"])
    registry = build_providers(
        Settings(),
        fetch=fetch,
        url_policy=UrlPolicy(ScriptedResolver({"buyer.example": ["1.1.1.1"]})),
    )
    run = registry.open_run("run-3")
    response = await run.fetch("https://buyer.example/start")

    assert [call.url for call in fetch.calls] == [
        "https://buyer.example/start",
        "https://buyer.example/landed",
    ]
    assert response.requested_url == "https://buyer.example/start"
    assert response.final_url == "https://buyer.example/landed"
    assert response.http_status == 200
    assert response.provider_mode == "fake"
    assert [hop.url for hop in response.redirects] == ["https://buyer.example/start"]
    assert run.budget.attempted["fetch"] == 2
    assert run.budget.succeeded["fetch"] == 2


@pytest.mark.asyncio
async def test_unsupported_type_and_oversized_body_are_not_retried() -> None:
    fetch = FakePageFetchProvider(scenario="unsupported_content_type")
    registry = build_providers(
        Settings(),
        fetch=fetch,
        request_policy=RequestPolicy(max_response_bytes=128),
        url_policy=UrlPolicy(ScriptedResolver({"buyer.example": ["1.1.1.1"]})),
    )
    with pytest.raises(ProviderError) as unsupported:
        await registry.open_run("run-4").fetch("https://buyer.example/file")
    assert unsupported.value.code == "fetch_blocked"
    assert len(fetch.calls) == 1

    oversized = FakePageFetchProvider(scenario="oversized")
    registry = build_providers(
        Settings(),
        fetch=oversized,
        request_policy=RequestPolicy(max_response_bytes=128),
        url_policy=UrlPolicy(ScriptedResolver({"buyer.example": ["1.1.1.1"]})),
    )
    with pytest.raises(ProviderError) as too_big:
        await registry.open_run("run-4").fetch("https://buyer.example/file")

    assert too_big.value.code == "fetch_blocked"
    assert len(oversized.calls) == 1


@pytest.mark.asyncio
async def test_procurement_empty_and_success_stay_on_the_fake_provider() -> None:
    procurement = FakeProcurementProvider(scenario="success")
    registry = build_providers(Settings(), procurement=procurement)
    run = registry.open_run("run-5")
    found = await run.search_opportunities(
        ProcurementRequest(query="dishwasher", limit=5, timeout_seconds=5, run_id="run-5")
    )
    empty_provider = FakeProcurementProvider(scenario="empty")
    empty_registry = build_providers(Settings(), procurement=empty_provider)
    empty = await empty_registry.open_run("run-6").search_opportunities(
        ProcurementRequest(query="dishwasher", limit=5, timeout_seconds=5)
    )

    assert found.provider_mode == "fake"
    assert found.notices[0].url == "https://sam.example/notice/1"
    assert empty.notices == []
    assert run.budget.attempted["procurement"] == 1


@pytest.mark.asyncio
async def test_ordinary_fake_mode_does_not_serve_the_demo_catalog() -> None:
    registry = build_providers(Settings())
    run = registry.open_run("plain-run")
    response = await run.search(
        SearchRequest(query="dishwasher importer", limit=5, timeout_seconds=5)
    )
    page = await run.fetch("https://rheinwerk.example/us")

    assert registry.mode == "fake"
    assert response.provider_mode == "fake"
    assert response.results == []
    assert "headquartered in Germany" not in page.content


@pytest.mark.asyncio
async def test_demo_mode_restarts_the_catalog_for_each_run() -> None:
    registry = build_providers(Settings(demo_mode=True))
    first = await registry.open_run("demo-run-1").search(
        SearchRequest(query="dishwasher importer", limit=5, timeout_seconds=5)
    )
    await registry.open_run("demo-run-1").search(
        SearchRequest(query="dishwasher importer", limit=5, timeout_seconds=5)
    )
    await registry.open_run("demo-run-1").search(
        SearchRequest(query="dishwasher importer", limit=5, timeout_seconds=5)
    )
    restarted = await registry.open_run("demo-run-2").search(
        SearchRequest(query="dishwasher importer", limit=5, timeout_seconds=5)
    )
    page = await registry.open_run("demo-run-2").fetch("https://rheinwerk.example/us")

    assert registry.mode == "demo"
    assert [item.url for item in first.results][0] == "https://importer.example/catalog"
    assert [item.url for item in restarted.results] == [item.url for item in first.results]
    assert first.provider_mode == "demo"
    assert "headquartered in Germany" in page.content
    assert page.provider_mode == "demo"


def test_app_startup_rejects_live_mode_without_a_socket(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.main import create_app

    def fail(*_args: object, **_kwargs: object) -> None:
        message = "application startup opened a socket"
        raise AssertionError(message)

    monkeypatch.setattr(socket, "socket", fail)
    monkeypatch.setattr(socket, "getaddrinfo", fail)

    with pytest.raises(RuntimeError) as captured:
        create_app(Settings(live_mode=True))

    assert isinstance(captured.value.__cause__, ProviderError)
    assert captured.value.__cause__.code == "live_providers_disabled"
