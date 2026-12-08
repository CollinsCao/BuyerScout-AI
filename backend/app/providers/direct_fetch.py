"""Direct public-page fetch on a pinned address.

The adapter does not follow redirects, does not send cookies or credentials,
and does not disable TLS verification. Robots rules for BuyerScoutAI are
checked on the same pin before the page is read. A missing pin fails closed.
"""

from __future__ import annotations

import ipaddress
import re
from collections.abc import Callable
from datetime import UTC, datetime
from urllib.parse import urlsplit

import httpx

from app.providers.contracts import ConnectionTarget, FetchRequest, FetchResponse, ProviderUsage
from app.providers.errors import ProviderError
from app.providers.live_http import open_client, request_timeout, status_error, transport_error
from app.providers.pinned_transport import PinnedTransport
from app.providers.policy import media_type_allowed
from app.providers.robots import robots_allows
from app.providers.url_policy import _is_blocked_address

USER_AGENT = "BuyerScoutAI/0.1 (+https://github.com/CollinsCao/BuyerScout-AI; public research)"
_ALLOWED = ("text/html", "text/plain", "application/xhtml+xml")
_SCRIPT = re.compile(r"(?is)<(script|style|noscript)\b[^>]*>.*?</\1>")
_TAG = re.compile(r"(?s)<[^>]+>")
_REDIRECTS = {301, 302, 303, 307, 308}


class DirectPageFetcher:
    """PageFetchProvider for one validated public address."""

    def __init__(
        self,
        *,
        transport_for: Callable[[str], httpx.AsyncBaseTransport] | None = None,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        self._transport_for = transport_for or PinnedTransport
        self._now = now or (lambda: datetime.now(UTC))
        self._robots: dict[str, str | None] = {}

    async def fetch(self, request: FetchRequest) -> FetchResponse:
        """Fetch one URL that already carries a pinned public address."""
        target = _require_pin(request)
        if not request.skip_robots:
            await self._require_allowed(request, target)
        return await self._get(request, target, page=True)


    async def _require_allowed(self, request: FetchRequest, target: ConnectionTarget) -> None:
        key = target.host
        if key not in self._robots:
            robots_url = _robots_url(target)
            robots_request = request.model_copy(
                update={
                    "url": robots_url,
                    "skip_robots": True,
                    "max_bytes": min(request.max_bytes, 100_000),
                }
            )
            try:
                fetched = await self._get(robots_request, target, page=False)
            except ProviderError as exc:
                if exc.status_code == 404:
                    self._robots[key] = None
                else:
                    exc.fallback_allowed = False
                    raise
            else:
                self._robots[key] = fetched.content if fetched.http_status == 200 else None
                if fetched.http_status in {401, 403}:
                    message = "robots.txt refused automated access"
                    raise ProviderError(
                        message,
                        code="fetch_blocked",
                        status_code=fetched.http_status,
                    )
                if fetched.http_status in _REDIRECTS:
                    message = "robots.txt redirect was not followed"
                    raise ProviderError(
                        message,
                        code="fetch_blocked",
                        status_code=fetched.http_status,
                    )
        body = self._robots[key]
        path = urlsplit(request.url).path or "/"
        if body is not None and not robots_allows(body, path):
            message = "robots.txt disallows this page"
            denied = ProviderError(message, code="fetch_blocked")
            denied.fallback_allowed = False
            raise denied

    async def _get(
        self,
        request: FetchRequest,
        target: ConnectionTarget,
        *,
        page: bool,
    ) -> FetchResponse:
        address = target.pinned_addresses[0]
        timeout = request_timeout(request.timeout_seconds)
        headers = {
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9",
        }
        try:
            try:
                transport = self._transport_for(address)
            except RuntimeError as exc:
                message = "HTTP transport cannot pin the validated address"
                raise ProviderError(message, code="fetch_blocked") from exc
            async with open_client(timeout, transport) as client:
                async with client.stream(
                    "GET",
                    request.url,
                    headers=headers,
                    follow_redirects=False,
                ) as response:
                    if response.status_code in _REDIRECTS:
                        return _redirect(request, response, self._now())
                    if response.status_code >= 400:
                        raise status_error(response.status_code, response.headers)
                    media = response.headers.get("content-type")
                    if page and not media_type_allowed(media, _ALLOWED):
                        message = "content type is not allowed"
                        raise ProviderError(message, code="fetch_blocked")
                    body = await _read_bounded(response, request.max_bytes)
                    content_type = response.headers.get("content-type")
                    status = response.status_code
        except ProviderError:
            raise
        except httpx.HTTPError as exc:
            raise transport_error(exc) from exc
        text = html_to_text(body, content_type) if page else body.decode("utf-8", errors="replace")
        return FetchResponse(
            requested_url=request.url,
            final_url=request.url,
            http_status=status,
            content_type=content_type,
            retrieved_at=self._now(),
            content=text[: request.max_bytes],
            provider="direct_fetch",
            provider_mode="live",
            usage=_usage(),
        )


def html_to_text(body: bytes, content_type: str | None) -> str:
    """Drop script and style content before the text is stored or sent to a model."""
    decoded = body.decode("utf-8", errors="replace")
    media = (content_type or "").split(";", 1)[0].strip().lower()
    if media == "text/plain":
        return decoded
    without_code = _SCRIPT.sub(" ", decoded)
    text = _TAG.sub(" ", without_code)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def _require_pin(request: FetchRequest) -> ConnectionTarget:
    target = request.connection
    if target is None or not target.pinned_addresses:
        message = "fetch has no pinned address"
        raise ProviderError(message, code="fetch_blocked")
    requested_host = urlsplit(request.url).hostname
    pinned_host = urlsplit(target.url).hostname
    if target.url != request.url and pinned_host != requested_host:
        message = "pinned target does not match the requested host"
        raise ProviderError(message, code="fetch_blocked")
    for address in target.pinned_addresses:
        try:
            parsed = ipaddress.ip_address(address)
        except ValueError as exc:
            message = "pinned address is not an IP address"
            raise ProviderError(message, code="fetch_blocked") from exc
        if _is_blocked_address(parsed):
            message = "pinned address is not public"
            raise ProviderError(message, code="fetch_blocked")
    return target


def _robots_url(target: ConnectionTarget) -> str:
    host = target.host
    if ":" in host:
        host = f"[{host}]"
    if (target.scheme == "https" and target.port == 443) or (
        target.scheme == "http" and target.port == 80
    ):
        return f"{target.scheme}://{host}/robots.txt"
    return f"{target.scheme}://{host}:{target.port}/robots.txt"


async def _read_bounded(response: httpx.Response, max_bytes: int) -> bytes:
    declared = response.headers.get("content-length")
    if declared is not None and declared.isdigit() and int(declared) > max_bytes:
        message = "response exceeds the size limit"
        raise ProviderError(message, code="fetch_blocked")
    chunks: list[bytes] = []
    total = 0
    async for chunk in response.aiter_bytes():
        total += len(chunk)
        if total > max_bytes:
            message = "response exceeds the size limit"
            raise ProviderError(message, code="fetch_blocked")
        chunks.append(chunk)
    return b"".join(chunks)


def _redirect(request: FetchRequest, response: httpx.Response, moment: datetime) -> FetchResponse:
    location = response.headers.get("location")
    return FetchResponse(
        requested_url=request.url,
        final_url=request.url,
        http_status=response.status_code,
        content_type=None,
        retrieved_at=moment,
        content="",
        location=location[:2048] if isinstance(location, str) and location.strip() else None,
        provider="direct_fetch",
        provider_mode="live",
        usage=_usage(),
    )


def _usage() -> ProviderUsage:
    return ProviderUsage(
        operation="fetch",
        provider="direct_fetch",
        attempted=1,
        succeeded=1,
        failed=0,
    )
