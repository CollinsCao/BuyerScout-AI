"""Pin one TCP connection to an address the URL policy already accepted.

httpcore 1.0.9 calls `connect_tcp(host=origin host)` and then starts TLS with
`server_hostname` set to that same origin host. This backend ignores the host
argument and connects to the pinned address. The HTTP Host header and the TLS
server name stay on the URL hostname because those are taken from the origin,
not from the address this backend dials.

If this process's httpcore build has no `network_backend` parameter, live
direct fetch fails closed instead of dialing the hostname.
"""

from __future__ import annotations

import inspect
import ssl
from collections.abc import Iterable
from typing import Any, cast

import httpcore
import httpx

SocketOption = tuple[int, int, int | bytes]


def pinning_supported() -> bool:
    """Return whether the installed httpcore pool can take a network backend."""
    try:
        signature = inspect.signature(httpcore.AsyncConnectionPool)
    except (TypeError, ValueError):
        return False
    return "network_backend" in signature.parameters


class PinnedBackend:
    """Network backend that dials one validated address and no other host."""

    def __init__(self, address: str, inner: Any | None = None) -> None:
        self.address = address
        self._inner = inner if inner is not None else httpcore.AnyIOBackend()

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Iterable[SocketOption] | None = None,
    ) -> Any:
        """Connect to the pin. `host` is ignored so a later DNS answer cannot be used."""
        del host
        return await self._inner.connect_tcp(
            self.address,
            port,
            timeout=timeout,
            local_address=local_address,
            socket_options=cast(Any, socket_options),
        )

    async def connect_unix_socket(
        self,
        path: str,
        timeout: float | None = None,
        socket_options: Iterable[SocketOption] | None = None,
    ) -> Any:
        """Refuse Unix sockets. Live fetch has no reason to open one."""
        del path, timeout, socket_options
        message = "unix sockets are not used"
        raise httpcore.ConnectError(message)

    async def sleep(self, seconds: float) -> None:
        """Delegate pool backoff sleep to the inner backend."""
        await self._inner.sleep(seconds)


class PinnedTransport(httpx.AsyncBaseTransport):
    """httpx transport that dials one pinned address and verifies TLS normally."""

    def __init__(self, address: str) -> None:
        if not pinning_supported():
            message = "HTTP transport cannot pin the validated address"
            raise RuntimeError(message)
        context = ssl.create_default_context()
        if context.verify_mode != ssl.CERT_REQUIRED or not context.check_hostname:
            message = "TLS verification is not available"
            raise RuntimeError(message)
        self._pool = httpcore.AsyncConnectionPool(
            ssl_context=context,
            max_connections=1,
            max_keepalive_connections=0,
            keepalive_expiry=0,
            retries=0,
            network_backend=cast(Any, PinnedBackend(address)),
        )

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        """Send one request. Redirects are not followed."""
        import httpcore as core

        content = request.stream
        req = core.Request(
            method=request.method,
            url=core.URL(
                scheme=request.url.raw_scheme,
                host=request.url.raw_host,
                port=request.url.port,
                target=request.url.raw_path,
            ),
            headers=request.headers.raw,
            content=content,
            extensions=request.extensions,
        )
        try:
            resp = await self._pool.handle_async_request(req)
        except core.TimeoutException as exc:
            raise httpx.TimeoutException("pinned request timed out") from exc
        except core.NetworkError as exc:
            raise httpx.NetworkError("pinned request failed") from exc
        except core.RemoteProtocolError as exc:
            raise httpx.RemoteProtocolError("pinned request failed") from exc
        return httpx.Response(
            status_code=resp.status,
            headers=resp.headers,
            stream=_CoreStream(resp.stream),
            extensions=resp.extensions,
        )

    async def aclose(self) -> None:
        """Close the single connection pool."""
        await self._pool.aclose()


class _CoreStream(httpx.AsyncByteStream):
    """Expose an httpcore byte stream as an httpx byte stream."""

    def __init__(self, stream: Any) -> None:
        self._stream = stream

    async def __aiter__(self) -> Any:
        async for chunk in self._stream:
            yield chunk

    async def aclose(self) -> None:
        await self._stream.aclose()
