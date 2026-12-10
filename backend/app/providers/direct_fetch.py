"""Direct public-page fetch on a pinned address.

The adapter does not follow redirects, does not send cookies or credentials,
and does not disable TLS verification. Robots rules for BuyerScoutAI are
checked on the same pin before the page is read. A missing pin fails closed.
"""

from __future__ import annotations

import ipaddress
from collections.abc import Callable
from datetime import UTC, datetime
from html.parser import HTMLParser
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
_REDIRECTS = {301, 302, 303, 307, 308}
_SKIP_TAGS = frozenset({"script", "style", "noscript", "template"})
_BOILERPLATE_TAGS = frozenset({"nav", "footer", "aside"})
_BOILERPLATE_HINTS = ("cookie", "consent", "gdpr", "newsletter", "sidebar")
_BLOCK_TAGS = frozenset(
    {
        "address",
        "article",
        "blockquote",
        "br",
        "div",
        "footer",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "header",
        "li",
        "main",
        "nav",
        "ol",
        "p",
        "section",
        "table",
        "tr",
        "ul",
    }
)
_CELL_TAGS = frozenset({"td", "th"})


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
        key = _robots_cache_key(target)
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
                if fetched.http_status in {401, 403}:
                    _deny_robots("robots.txt refused automated access", fetched.http_status)
                if fetched.http_status in _REDIRECTS:
                    _deny_robots("robots.txt redirect was not followed", fetched.http_status)
                if fetched.http_status != 200 or _robots_unreadable(fetched.content):
                    _deny_robots("robots.txt could not be checked", fetched.http_status)
                self._robots[key] = fetched.content
        body = self._robots[key]
        path = urlsplit(request.url).path or "/"
        if body is not None and not robots_allows(body, path):
            _deny_robots("robots.txt disallows this page", None)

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
    """Convert a public page to text with the standard-library HTML parser.

    Script, style, noscript, template, comment, navigation, footer, and cookie
    content is omitted. An unclosed skipped element omits the rest of the page.
    Character references are decoded. The parser does not fetch links or run a
    browser.
    """
    decoded = body.decode("utf-8", errors="replace")
    media = (content_type or "").split(";", 1)[0].strip().lower()
    if media == "text/plain":
        return decoded
    parser = _TextExtractor()
    parser.feed(decoded)
    parser.close()
    lines = [" ".join(line.split()) for line in "".join(parser.parts).splitlines()]
    return "\n".join(line for line in lines if line)


class _TextExtractor(HTMLParser):
    """Collect visible text. Skipped elements hide their contents."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0
        self._hide = 0
        self._hide_stack: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        name = tag.lower()
        if self._skip:
            if name in _SKIP_TAGS:
                self._skip += 1
            return
        if self._hide:
            self._hide_stack.append(name)
            self._hide += 1
            return
        if name in _SKIP_TAGS:
            self._skip += 1
            return
        if _boilerplate_element(name, attrs):
            self._hide_stack.append(name)
            self._hide += 1
            return
        if name in _BLOCK_TAGS:
            self.parts.append("\n")
        elif name in _CELL_TAGS:
            self.parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        name = tag.lower()
        if name in _SKIP_TAGS and self._skip:
            self._skip -= 1
            return
        if self._hide and self._hide_stack and self._hide_stack[-1] == name:
            self._hide_stack.pop()
            self._hide -= 1
            return
        if self._skip or self._hide:
            return
        if name in _BLOCK_TAGS or name in _CELL_TAGS:
            self.parts.append("\n")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_data(self, data: str) -> None:
        if self._skip or self._hide or not data:
            return
        self.parts.append(data)


def _boilerplate_element(name: str, attrs: list[tuple[str, str | None]]) -> bool:
    """Hide navigation, footers, and cookie elements. Do not hide the page body."""
    if name in _BOILERPLATE_TAGS:
        return True
    for key, value in attrs:
        folded_key = key.lower()
        folded = (value or "").casefold()
        if folded_key == "role" and folded in {"navigation", "contentinfo", "banner"}:
            return True
        if folded_key in {"class", "id"} and any(hint in folded for hint in _BOILERPLATE_HINTS):
            return True
    return False

    def handle_comment(self, data: str) -> None:
        del data

    def handle_decl(self, decl: str) -> None:
        del decl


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


def _robots_cache_key(target: ConnectionTarget) -> str:
    """One robots policy per origin. Scheme and port are part of the origin."""
    return f"{target.scheme}://{target.host}:{target.port}"


def _deny_robots(message: str, status_code: int | None) -> None:
    denied = ProviderError(message, code="fetch_blocked", status_code=status_code)
    denied.fallback_allowed = False
    raise denied


def _robots_unreadable(body: str) -> bool:
    """An HTML document is not a robots policy we can apply."""
    sample = body.lstrip()[:300].casefold()
    return sample.startswith(("<!doctype", "<html")) or "<html" in sample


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
