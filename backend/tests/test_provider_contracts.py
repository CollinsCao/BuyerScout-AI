"""Typed provider contracts reject unsafe or oversized values."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest
from pydantic import ValidationError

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
)
from app.providers.policy import RequestPolicy


def _usage() -> ProviderUsage:
    return ProviderUsage(
        operation="search",
        provider="fake_search",
        attempted=1,
        succeeded=1,
        failed=0,
    )


def _result(**overrides: object) -> SearchResult:
    payload: dict[str, object] = {
        "url": "https://buyer.example/catalog",
        "title": "Example catalog",
        "snippet": "Offline fixture snippet.",
        "provider": "fake_search",
        "provider_mode": "fake",
        "retrieved_at": datetime(2026, 1, 15, tzinfo=UTC),
    }
    payload.update(overrides)
    return SearchResult.model_validate(payload)


def test_search_request_rejects_limits_above_the_architecture_ceiling() -> None:
    with pytest.raises(ValidationError):
        SearchRequest(query="dishwasher importer", limit=6, timeout_seconds=5)


def test_search_result_accepts_live_and_rejects_an_unknown_label() -> None:
    live = _result(provider_mode="live")
    assert live.provider_mode == "live"
    with pytest.raises(ValidationError):
        _result(provider_mode="recorded")
    with pytest.raises(ValidationError):
        _result(url="file:///etc/passwd")


def test_search_response_can_be_empty_and_can_repeat_a_url() -> None:
    empty = SearchResponse(
        provider="fake_search",
        provider_mode="fake",
        query="dishwasher",
        results=[],
        usage=_usage(),
    )
    repeated = _result()
    duplicated = SearchResponse(
        provider="fake_search",
        provider_mode="fake",
        query="dishwasher",
        results=[repeated, repeated],
        usage=_usage(),
    )

    assert empty.results == []
    assert duplicated.results[0].url == duplicated.results[1].url


def test_fetch_response_preserves_redirect_metadata_and_bounds_content() -> None:
    response = FetchResponse(
        requested_url="https://buyer.example/start",
        final_url="https://buyer.example/landed",
        http_status=200,
        content_type="text/html; charset=utf-8",
        retrieved_at=datetime(2026, 1, 15, tzinfo=UTC),
        content="offline fixture page",
        redirects=[{"status_code": 302, "url": "https://buyer.example/start"}],
        provider="fake_fetch",
        provider_mode="fake",
        usage=ProviderUsage(
            operation="fetch",
            provider="fake_fetch",
            attempted=1,
            succeeded=1,
            failed=0,
        ),
    )

    assert response.redirects[0].url == "https://buyer.example/start"
    payload = response.model_dump()
    payload["content"] = "x" * 1_000_001
    with pytest.raises(ValidationError):
        FetchResponse.model_validate(payload)


def test_fetch_request_rejects_an_unlimited_body() -> None:
    with pytest.raises(ValidationError):
        FetchRequest(url="https://buyer.example/catalog", timeout_seconds=5, max_bytes=1_000_001)


def test_procurement_notice_keeps_source_metadata_and_rejects_inverted_dates() -> None:
    notice = ProcurementNotice(
        notice_id="fixture-notice-1",
        title="Example notice",
        url="https://sam.example/notice/1",
        posted_at=date(2026, 1, 1),
        excerpt="Offline procurement fixture.",
        provider="fake_procurement",
        provider_mode="fake",
        retrieved_at=datetime(2026, 1, 15, tzinfo=UTC),
        source_metadata={"fixture": "procurement_success"},
    )
    response = ProcurementResponse(
        provider="fake_procurement",
        provider_mode="fake",
        query="dishwasher",
        notices=[notice],
        usage=ProviderUsage(
            operation="procurement",
            provider="fake_procurement",
            attempted=1,
            succeeded=1,
            failed=0,
        ),
    )

    assert response.notices[0].source_metadata == {"fixture": "procurement_success"}
    with pytest.raises(ValidationError):
        ProcurementRequest(
            query="dishwasher",
            posted_from=date(2026, 2, 1),
            posted_to=date(2026, 1, 1),
            limit=1,
            timeout_seconds=5,
        )


def test_request_policy_cannot_exceed_the_documented_ceilings() -> None:
    with pytest.raises(ValidationError):
        RequestPolicy(max_response_bytes=1_000_001)
    with pytest.raises(ValidationError):
        RequestPolicy(max_attempts=4)
    lowered = RequestPolicy(max_attempts=1, max_redirects=1, max_response_bytes=100)

    assert lowered.max_attempts == 1
    assert lowered.allowed_content_types == ("text/html", "text/plain", "application/xhtml+xml")
