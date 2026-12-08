"""Shared HTTP behavior for live adapters.

Messages never include response bodies or credential values. Retry mapping
follows the architecture: 429, 408, 500, 502, 503, and 504 can be retried.
400, 401, 403, 404, and 422 cannot.
"""

from __future__ import annotations

from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

import httpx

from app.providers.errors import ProviderError

_RETRYABLE_STATUS = {408, 500, 502, 503, 504}
_AUTH_STATUS = {401, 403}
_PERMANENT_STATUS = {400, 404, 422}


def request_timeout(seconds: float) -> httpx.Timeout:
    """Bound connect, read, write, and pool time for one call."""
    connect = min(5.0, seconds)
    return httpx.Timeout(seconds, connect=connect)


def open_client(
    timeout: httpx.Timeout,
    transport: httpx.AsyncBaseTransport | None,
) -> httpx.AsyncClient:
    """Open a client that does not read proxy or certificate settings from the environment."""
    return httpx.AsyncClient(
        timeout=timeout,
        transport=transport,
        trust_env=False,
        follow_redirects=False,
        proxy=None,
    )


def status_error(status_code: int, headers: httpx.Headers) -> ProviderError:
    """Map an HTTP status to a provider error. The body is not copied into the message."""
    if status_code == 429 or status_code in {432, 433}:
        return ProviderError(
            "provider rate limited the request",
            code="provider_rate_limited",
            retryable=status_code == 429,
            status_code=status_code,
            retry_after_seconds=_retry_after(headers.get("retry-after")),
        )
    if status_code in _AUTH_STATUS:
        return ProviderError(
            "provider rejected the credentials",
            code="provider_auth",
            retryable=False,
            status_code=status_code,
        )
    if status_code in _PERMANENT_STATUS:
        return ProviderError(
            "provider rejected the request",
            code="provider_upstream",
            retryable=False,
            status_code=status_code,
        )
    if status_code in _RETRYABLE_STATUS:
        return ProviderError(
            "provider temporarily failed",
            code="provider_upstream",
            retryable=True,
            status_code=status_code,
        )
    return ProviderError(
        "provider returned an unexpected status",
        code="provider_upstream",
        retryable=status_code >= 500,
        status_code=status_code,
    )


def transport_error(exc: Exception) -> ProviderError:
    """Map a transport failure without copying the exception text."""
    if isinstance(exc, httpx.TimeoutException):
        return ProviderError("provider timed out", code="provider_timeout", retryable=True)
    return ProviderError("provider upstream error", code="provider_upstream", retryable=True)


def read_json(response: httpx.Response) -> object:
    """Parse a JSON body or raise a non-retryable provider error."""
    try:
        loaded: object = response.json()
    except ValueError as exc:
        message = "malformed provider result"
        raise ProviderError(message, code="provider_upstream", retryable=False) from exc
    return loaded


def _retry_after(value: str | None) -> float | None:
    if value is None or value.strip() == "":
        return None
    try:
        seconds = float(value.strip())
    except ValueError:
        try:
            moment = parsedate_to_datetime(value)
        except (TypeError, ValueError, IndexError, OverflowError):
            return None
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=UTC)
        seconds = (moment - datetime.now(UTC)).total_seconds()
    if seconds < 0:
        return None
    return seconds
