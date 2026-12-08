"""Deterministic fakes stay offline and never look like live providers."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from tests.network_guard import block_network as _block_network

from app.providers.contracts import FetchRequest, ProcurementRequest, SearchRequest
from app.providers.errors import ProviderError
from app.providers.fakes import (
    FAKE_RETRIEVED_AT,
    FakePageFetchProvider,
    FakeProcurementProvider,
    FakeSearchProvider,
)


def _search() -> SearchRequest:
    return SearchRequest(query="dishwasher importer", limit=5, timeout_seconds=5)


def _fetch(url: str = "https://buyer.example/catalog") -> FetchRequest:
    return FetchRequest(url=url, timeout_seconds=5, max_bytes=1_000_000)


def _procurement() -> ProcurementRequest:
    return ProcurementRequest(query="dishwasher", limit=5, timeout_seconds=5)


@pytest.fixture(autouse=True)
def _no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch, "fake provider opened a network socket")


@pytest.mark.asyncio
async def test_search_scenarios_are_deterministic_and_labeled_fake() -> None:
    first = FakeSearchProvider(scenario="success")
    second = FakeSearchProvider(scenario="success")
    left = await first.search(_search())
    right = await second.search(_search())

    assert left.model_dump(mode="json") == right.model_dump(mode="json")
    assert left.provider == "fake_search"
    assert left.provider_mode == "fake"
    assert left.results
    assert all(result.provider_mode == "fake" for result in left.results)
    assert all(result.retrieved_at == FAKE_RETRIEVED_AT for result in left.results)
    assert {result.url for result in left.results} == {
        "https://buyer.example/catalog",
        "https://dealer.example/line",
    }
    assert left.results[0].source_metadata == {"fixture": "search_success"}


@pytest.mark.asyncio
async def test_empty_search_and_duplicate_urls_do_not_invent_links() -> None:
    empty = await FakeSearchProvider(scenario="empty").search(_search())
    duplicated = await FakeSearchProvider(scenario="duplicate_urls").search(_search())

    assert empty.results == []
    assert empty.provider_mode == "fake"
    assert len(duplicated.results) == 2
    assert duplicated.results[0].url == duplicated.results[1].url == "https://buyer.example/catalog"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("scenario", "code", "retryable", "status_code"),
    [
        ("malformed", "provider_upstream", False, None),
        ("timeout", "provider_timeout", True, None),
        ("rate_limit", "provider_rate_limited", True, 429),
        ("temporary_failure", "provider_upstream", True, 503),
        ("permanent_failure", "provider_upstream", False, 404),
    ],
)
async def test_search_error_scenarios(
    scenario: str,
    code: str,
    retryable: bool,
    status_code: int | None,
) -> None:
    with pytest.raises(ProviderError) as captured:
        await FakeSearchProvider(scenario=scenario).search(_search())

    assert captured.value.code == code
    assert captured.value.retryable is retryable
    assert captured.value.status_code == status_code


@pytest.mark.asyncio
async def test_fetch_success_redirect_content_type_and_size() -> None:
    success = await FakePageFetchProvider(scenario="success").fetch(_fetch())
    redirect = await FakePageFetchProvider(scenario="redirect").fetch(_fetch())
    unsupported = await FakePageFetchProvider(scenario="unsupported_content_type").fetch(_fetch())
    oversized = await FakePageFetchProvider(scenario="oversized").fetch(
        _fetch().model_copy(update={"max_bytes": 1_000_000})
    )

    assert success.provider == "fake_fetch"
    assert success.provider_mode == "fake"
    assert success.final_url == success.requested_url
    assert success.http_status == 200
    assert success.content_type == "text/html"
    assert success.content == "offline fixture page"
    assert redirect.http_status == 302
    assert redirect.location == "https://buyer.example/landed"
    assert redirect.redirects == []
    assert unsupported.content_type == "application/pdf"
    assert len(oversized.content.encode()) > 4096


@pytest.mark.asyncio
async def test_procurement_success_and_empty_results() -> None:
    found = await FakeProcurementProvider(scenario="success").search_opportunities(_procurement())
    empty = await FakeProcurementProvider(scenario="empty").search_opportunities(_procurement())

    assert found.provider_mode == "fake"
    assert found.notices[0].url == "https://sam.example/notice/1"
    assert found.notices[0].source_metadata == {"fixture": "procurement_success"}
    assert empty.notices == []
    assert empty.provider_mode == "fake"


@pytest.mark.asyncio
async def test_fake_timestamps_follow_an_injected_clock() -> None:
    moment = datetime(2026, 3, 1, tzinfo=UTC)
    provider = FakeSearchProvider(scenario="success", now=lambda: moment)
    response = await provider.search(_search())

    assert response.results[0].retrieved_at == moment


@pytest.mark.asyncio
async def test_offline_demo_pages_stay_on_reserved_example_hosts() -> None:
    search = FakeSearchProvider(scenario="offline_demo")
    first = await search.search(_search())
    second = await search.search(_search())
    third = await search.search(_search())
    fetch = FakePageFetchProvider(scenario="offline_demo")
    page = await fetch.fetch(_fetch("https://rheinwerk.example/us"))

    assert [item.url for item in first.results] == [
        "https://importer.example/catalog",
        "https://rheinwerk.example/us",
        "https://northline.example/line",
        "https://overseas.example/about",
        "https://summit.example/factory",
    ]
    assert [item.url for item in second.results] == [
        "https://contested.example/about",
        "https://atlas.example/about",
    ]
    assert third.results == []
    assert first.provider_mode == "fake"
    assert "headquartered in Germany" in page.content
    assert "us-presence: verified" in page.content


@pytest.mark.asyncio
async def test_offline_demo_restarts_the_catalog_for_each_run() -> None:
    search = FakeSearchProvider(scenario="offline_demo")
    first = await search.search(_search())
    await search.search(_search())
    await search.search(_search())
    restarted = await search.search(SearchRequest(
        query="dishwasher importer",
        limit=5,
        timeout_seconds=5,
        run_id="run-b",
    ))

    assert [item.url for item in restarted.results] == [item.url for item in first.results]
