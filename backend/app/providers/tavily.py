"""Tavily Search adapter.

The contract was read from https://docs.tavily.com/documentation/api-reference/endpoint/search
on 2026-12-08. Search uses POST https://api.tavily.com/search with a bearer key.
`search_depth` is `basic` (1 API credit) and `auto_parameters` is false so the
service does not raise the depth to `advanced` (2 credits). Dollar price per
credit was not stated on that page, so this adapter records credits only.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import cast

import httpx

from app.providers.contracts import (
    ProviderUsage,
    SearchRequest,
    SearchResponse,
    SearchResult,
)
from app.providers.errors import ProviderError
from app.providers.live_http import (
    open_client,
    read_json,
    request_timeout,
    status_error,
    transport_error,
)

_ENDPOINT = "https://api.tavily.com/search"


class TavilySearchProvider:
    """SearchProvider that returns only URLs present in the Tavily response."""

    def __init__(
        self,
        api_key: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        self._api_key = api_key
        self._transport = transport
        self._now = now or (lambda: datetime.now(UTC))

    async def search(self, request: SearchRequest) -> SearchResponse:
        """Run one basic search and drop any result that has no HTTP URL."""
        timeout = request_timeout(request.timeout_seconds)
        payload = {
            "query": request.query,
            "search_depth": "basic",
            "max_results": request.limit,
            "topic": "general",
            "include_answer": False,
            "include_raw_content": False,
            "include_usage": True,
            "auto_parameters": False,
        }
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        try:
            async with open_client(timeout, self._transport) as client:
                response = await client.post(_ENDPOINT, json=payload, headers=headers)
        except httpx.HTTPError as exc:
            raise transport_error(exc) from exc
        if response.status_code != 200:
            raise status_error(response.status_code, response.headers)
        return _response(read_json(response), request, self._now())


def _response(payload: object, request: SearchRequest, moment: datetime) -> SearchResponse:
    if not isinstance(payload, dict):
        message = "malformed provider result"
        raise ProviderError(message, code="provider_upstream", retryable=False)
    raw_results = payload.get("results")
    if not isinstance(raw_results, list):
        message = "malformed provider result"
        raise ProviderError(message, code="provider_upstream", retryable=False)
    results: list[SearchResult] = []
    for index, item in enumerate(raw_results, start=1):
        parsed = _result(item, index, moment)
        if parsed is not None:
            results.append(parsed)
        if len(results) >= request.limit:
            break
    request_id = payload.get("request_id")
    metadata_id = request_id if isinstance(request_id, str) else ""
    if metadata_id:
        results = [
            item.model_copy(
                update={"source_metadata": {**item.source_metadata, "request_id": metadata_id}}
            )
            for item in results
        ]
    return SearchResponse(
        provider="tavily",
        provider_mode="live",
        query=request.query,
        results=results,
        usage=ProviderUsage(
            operation="search",
            provider="tavily",
            attempted=1,
            succeeded=1,
            failed=0,
            reported_units=_credits(payload.get("usage")),
        ),
    )


def _result(item: object, rank: int, moment: datetime) -> SearchResult | None:
    if not isinstance(item, dict):
        return None
    url = item.get("url")
    title = item.get("title")
    content = item.get("content")
    if not isinstance(url, str) or url.strip() == "":
        return None
    if not isinstance(title, str) or title.strip() == "":
        title = url
    if not isinstance(content, str) or content.strip() == "":
        content = title
    metadata: dict[str, str] = {}
    score = item.get("score")
    if isinstance(score, int | float) and not isinstance(score, bool):
        metadata["score"] = str(score)
    try:
        return SearchResult(
            url=url.strip()[:2048],
            title=title.strip()[:300],
            snippet=content.strip()[:1000],
            provider="tavily",
            provider_mode="live",
            retrieved_at=moment,
            rank=rank,
            source_metadata=metadata,
        )
    except ValueError:
        return None


def _credits(value: object) -> int | None:
    if not isinstance(value, dict):
        return None
    credits = cast(object, value.get("credits"))
    if isinstance(credits, bool) or not isinstance(credits, int):
        return None
    if credits < 0:
        return None
    return credits
