"""Firecrawl scrape adapter for an explicitly enabled fallback.

Read from https://docs.firecrawl.dev/api-reference/endpoint/scrape on 2026-12-08.
The call is POST https://api.firecrawl.dev/v2/scrape. Firecrawl fetches the page
on its own network, so a local DNS pin does not constrain that fetch. This
adapter therefore requires metadata.sourceURL and metadata.url, checks that
the source is the URL we sent, and returns the final URL for a second policy
check. It uses the basic proxy only and does not send cookies, actions, or
enhanced-proxy retries. A response without that provenance is rejected.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import cast
from urllib.parse import urlsplit

import httpx

from app.providers.contracts import FetchRequest, FetchResponse, ProviderUsage
from app.providers.errors import ProviderError
from app.providers.live_http import (
    open_client,
    read_json,
    request_timeout,
    status_error,
    transport_error,
)

_ENDPOINT = "https://api.firecrawl.dev/v2/scrape"


class FirecrawlPageFetcher:
    """PageFetchProvider that accepts only a documented scrape with URL provenance."""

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

    async def fetch(self, request: FetchRequest) -> FetchResponse:
        """Scrape one URL that the caller has already accepted."""
        if request.connection is None:
            message = "rendered fetch requires a validated target"
            raise ProviderError(message, code="fetch_blocked")
        timeout = request_timeout(request.timeout_seconds)
        payload = {
            "url": request.url,
            "formats": ["markdown"],
            "onlyMainContent": True,
            "onlyCleanContent": False,
            "proxy": "basic",
            "maxAge": 0,
            "blockAds": True,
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


def _response(payload: object, request: FetchRequest, moment: datetime) -> FetchResponse:
    if not isinstance(payload, dict) or payload.get("success") is not True:
        message = "malformed provider result"
        raise ProviderError(message, code="provider_upstream", retryable=False)
    data = payload.get("data")
    if not isinstance(data, dict):
        message = "malformed provider result"
        raise ProviderError(message, code="provider_upstream", retryable=False)
    metadata = data.get("metadata")
    if not isinstance(metadata, dict):
        message = "rendered page did not identify its source URL"
        raise ProviderError(message, code="fetch_blocked")
    source = _http_url(metadata.get("sourceURL"))
    final = _http_url(metadata.get("url"))
    if source is None or final is None:
        message = "rendered page did not identify its source and final URL"
        raise ProviderError(message, code="fetch_blocked")
    if not _same_request(source, request.url):
        message = "rendered page source URL does not match the requested URL"
        raise ProviderError(message, code="fetch_blocked")
    markdown = data.get("markdown")
    if not isinstance(markdown, str) or markdown.strip() == "":
        message = "rendered page did not include text"
        raise ProviderError(message, code="provider_upstream", retryable=False)
    status = metadata.get("statusCode")
    http_status = status if isinstance(status, int) and 100 <= status <= 599 else 200
    media = "text/plain"
    credits = _credits(metadata.get("provider"))
    text = markdown.strip()[: request.max_bytes]
    return FetchResponse(
        requested_url=request.url,
        final_url=final[:2048],
        http_status=http_status,
        content_type=media[:200],
        retrieved_at=moment,
        content=text,
        provider="firecrawl",
        provider_mode="live",
        usage=ProviderUsage(
            operation="fetch",
            provider="firecrawl",
            attempted=1,
            succeeded=1,
            failed=0,
            reported_units=credits,
        ),
    )


def _http_url(value: object) -> str | None:
    if not isinstance(value, str) or value.strip() == "":
        return None
    parts = urlsplit(value.strip())
    if parts.scheme not in {"http", "https"} or parts.hostname is None:
        return None
    if parts.username is not None or parts.password is not None:
        return None
    return value.strip()


def _same_request(source: str, requested: str) -> bool:
    left = urlsplit(source)
    right = urlsplit(requested)
    if left.scheme.lower() != right.scheme.lower():
        return False
    if (left.hostname or "").lower().rstrip(".") != (right.hostname or "").lower().rstrip("."):
        return False
    return left.path.rstrip("/") == right.path.rstrip("/")


def _credits(value: object) -> int | None:
    if not isinstance(value, dict):
        return None
    credits = cast(object, value.get("creditsCost"))
    if isinstance(credits, bool) or not isinstance(credits, int) or credits < 0:
        return None
    return credits
