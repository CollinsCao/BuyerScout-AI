"""Deterministic offline providers.

Scenarios are fixture data for tests and explicit offline development.
They are not live provider results and they are not a company seed list.
None of these providers open a socket.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Literal

from app.providers.contracts import (
    FetchRequest,
    FetchResponse,
    ProcurementNotice,
    ProcurementRequest,
    ProcurementResponse,
    ProviderUsage,
    SearchRequest,
    SearchResponse,
    SearchResult,
    provider_failure,
)
from app.providers.demo_catalog import demo_page, demo_search_batch
from app.providers.errors import ProviderError

FAKE_RETRIEVED_AT = datetime(2026, 1, 15, tzinfo=UTC)


class FakeSearchProvider:
    """Scripted search provider. The default scenario returns no results."""

    def __init__(
        self,
        scenario: str = "empty",
        *,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        self.scenario = scenario
        self.calls: list[SearchRequest] = []
        self._now = now or (lambda: FAKE_RETRIEVED_AT)

    async def search(self, request: SearchRequest) -> SearchResponse:
        self.calls.append(request)
        failure = provider_failure(self.scenario)
        if failure is not None:
            raise failure
        moment = self._now()
        if self.scenario == "empty":
            results: list[SearchResult] = []
        elif self.scenario == "success":
            results = [
                _search_result(
                    "https://buyer.example/catalog",
                    "Example appliance catalog",
                    "Public catalog page for offline tests.",
                    moment,
                    1,
                ),
                _search_result(
                    "https://dealer.example/line",
                    "Example dealer line",
                    "Public dealer page for offline tests.",
                    moment,
                    2,
                ),
            ]
        elif self.scenario == "offline_demo":
            call_index = sum(call.run_id == request.run_id for call in self.calls) - 1
            results = [
                _search_result(url, title, snippet, moment, rank)
                for rank, (url, title, snippet) in enumerate(
                    demo_search_batch(call_index),
                    start=1,
                )
            ]
        elif self.scenario == "duplicate_urls":
            repeated = _search_result(
                "https://buyer.example/catalog",
                "Example appliance catalog",
                "Repeated fixture URL.",
                moment,
                1,
            )
            results = [repeated, repeated.model_copy()]
        else:
            message = "unknown search scenario"
            raise ProviderError(message, code="provider_upstream")
        mode = _mode(self.scenario)
        return SearchResponse(
            provider="fake_search",
            provider_mode=mode,
            query=request.query,
            results=[
                item.model_copy(update={"provider_mode": mode})
                for item in results[: request.limit]
            ],
            usage=_usage("search", "fake_search"),
        )


class FakePageFetchProvider:
    """Scripted fetch provider. It returns one hop and does not follow redirects."""

    def __init__(
        self,
        scenario: str = "success",
        *,
        script: list[str] | None = None,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        self.scenario = scenario
        self.script = list(script) if script is not None else None
        self.calls: list[FetchRequest] = []
        self._now = now or (lambda: FAKE_RETRIEVED_AT)

    async def fetch(self, request: FetchRequest) -> FetchResponse:
        self.calls.append(request)
        scenario = self.scenario
        if self.script is not None:
            scenario = self.script.pop(0) if self.script else "success"
        failure = provider_failure(scenario)
        if failure is not None:
            raise failure
        return _fetch_response(scenario, request, self._now(), _mode(scenario))


class FakeProcurementProvider:
    """Scripted procurement provider. Notices use reserved example hosts."""

    def __init__(
        self,
        scenario: str = "empty",
        *,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        self.scenario = scenario
        self.calls: list[ProcurementRequest] = []
        self._now = now or (lambda: FAKE_RETRIEVED_AT)

    async def search_opportunities(self, request: ProcurementRequest) -> ProcurementResponse:
        self.calls.append(request)
        failure = provider_failure(self.scenario)
        if failure is not None:
            raise failure
        moment = self._now()
        notices: list[ProcurementNotice] = []
        if self.scenario == "success":
            notices.append(
                ProcurementNotice(
                    notice_id="fixture-notice-1",
                    title="Example federal notice",
                    url="https://sam.example/notice/1",
                    posted_at=date(2026, 1, 1),
                    excerpt="Offline procurement fixture.",
                    provider="fake_procurement",
                    provider_mode="fake",
                    retrieved_at=moment,
                    source_metadata={"fixture": "procurement_success"},
                )
            )
        elif self.scenario != "empty":
            message = "unknown procurement scenario"
            raise ProviderError(message, code="provider_upstream")
        return ProcurementResponse(
            provider="fake_procurement",
            provider_mode="fake",
            query=request.query,
            notices=notices[: request.limit],
            usage=_usage("procurement", "fake_procurement"),
        )


def _search_result(
    url: str,
    title: str,
    snippet: str,
    moment: datetime,
    rank: int,
) -> SearchResult:
    return SearchResult(
        url=url,
        title=title,
        snippet=snippet,
        provider="fake_search",
        provider_mode="fake",
        retrieved_at=moment,
        rank=rank,
        source_metadata={"fixture": "search_success"},
    )


def _mode(scenario: str) -> Literal["fake", "demo"]:
    if scenario == "offline_demo":
        return "demo"
    return "fake"


def _fetch_response(
    scenario: str,
    request: FetchRequest,
    moment: datetime,
    mode: Literal["fake", "demo"],
) -> FetchResponse:
    content = "offline fixture page"
    content_type: str | None = "text/html"
    status = 200
    location: str | None = None
    if scenario == "redirect":
        content = ""
        content_type = None
        status = 302
        location = "https://buyer.example/landed"
    elif scenario == "redirect_denied":
        content = ""
        content_type = None
        status = 302
        location = "http://127.0.0.1/secret"
    elif scenario == "unsupported_content_type":
        content = "not a page"
        content_type = "application/pdf"
    elif scenario == "oversized":
        content = "x" * 8192
    elif scenario == "offline_demo":
        content = demo_page(request.url)
    elif scenario != "success":
        message = "unknown fetch scenario"
        raise ProviderError(message, code="provider_upstream")
    return FetchResponse(
        requested_url=request.url,
        final_url=request.url,
        http_status=status,
        content_type=content_type,
        retrieved_at=moment,
        content=content,
        location=location,
        provider="fake_fetch",
        provider_mode=mode,
        usage=_usage("fetch", "fake_fetch"),
    )


def _usage(
    operation: Literal["search", "fetch", "procurement", "llm"],
    provider: str,
) -> ProviderUsage:
    return ProviderUsage(
        operation=operation,
        provider=provider,
        attempted=1,
        succeeded=1,
        failed=0,
    )
