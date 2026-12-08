"""Typed provider requests and responses.

`provider_mode` is `fake` for ordinary offline results, `demo` for the
checked-in catalog, and `live` for a real provider response. Adapters do not
invent URLs or source metadata.
"""

from __future__ import annotations

import ipaddress
from datetime import date, datetime
from typing import Literal, Protocol
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.providers.errors import ProviderError

ProviderMode = Literal["fake", "demo", "live"]

_HTTP = {"http", "https"}


class ProviderUsage(BaseModel):
    """Counters reported by one provider call. This is not a dollar cost."""

    model_config = ConfigDict(extra="forbid")

    operation: Literal["search", "fetch", "procurement", "llm"]
    provider: str = Field(min_length=1, max_length=80)
    attempted: int = Field(ge=0)
    succeeded: int = Field(ge=0)
    failed: int = Field(ge=0)
    reported_units: int | None = Field(default=None, ge=0)


class SearchRequest(BaseModel):
    """One search call. The result limit cannot exceed the architecture ceiling."""

    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1, max_length=300)
    limit: int = Field(ge=1, le=5)
    timeout_seconds: float = Field(gt=0, le=20)
    run_id: str | None = Field(default=None, max_length=80)


class SearchResult(BaseModel):
    """A URL returned by a provider. The workflow does not invent this URL."""

    model_config = ConfigDict(extra="forbid")

    url: str = Field(min_length=1, max_length=2048)
    title: str = Field(min_length=1, max_length=300)
    snippet: str = Field(min_length=1, max_length=1000)
    provider: str = Field(min_length=1, max_length=80)
    provider_mode: ProviderMode
    retrieved_at: datetime
    rank: int | None = Field(default=None, ge=1)
    source_metadata: dict[str, str] = Field(default_factory=dict)

    @field_validator("url")
    @classmethod
    def url_is_http(cls, value: str) -> str:
        parts = urlsplit(value)
        if parts.scheme not in _HTTP or parts.hostname is None:
            message = "source URL must be http or https"
            raise ValueError(message)
        return value


class SearchResponse(BaseModel):
    """Search output. Duplicate URLs are preserved for a later deduplication phase."""

    model_config = ConfigDict(extra="forbid")

    provider: str = Field(min_length=1, max_length=80)
    provider_mode: ProviderMode
    query: str
    results: list[SearchResult]
    usage: ProviderUsage


class RedirectHop(BaseModel):
    """One redirect that the safety policy already accepted."""

    model_config = ConfigDict(extra="forbid")

    status_code: int = Field(ge=100, le=599)
    url: str = Field(min_length=1, max_length=2048)


class ConnectionTarget(BaseModel):
    """Immutable peer for one future connection.

    `host` is the original hostname for the Host header and TLS server name.
    `pinned_addresses` are the only addresses that connection may use.
    This object does not open a socket and is not complete SSRF protection.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    url: str = Field(min_length=1, max_length=2048)
    scheme: Literal["http", "https"]
    host: str = Field(min_length=1, max_length=253)
    port: int = Field(ge=1, le=65535)
    pinned_addresses: tuple[str, ...] = Field(min_length=1)

    @field_validator("pinned_addresses")
    @classmethod
    def addresses_are_ip_literals(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        for item in value:
            try:
                ipaddress.ip_address(item)
            except ValueError as exc:
                message = "pinned address must be an IP literal"
                raise ValueError(message) from exc
        return value


class FetchRequest(BaseModel):
    """One page fetch. The composition root supplies the pinned connection."""

    model_config = ConfigDict(extra="forbid")

    url: str = Field(min_length=1, max_length=2048)
    timeout_seconds: float = Field(gt=0, le=20)
    max_bytes: int = Field(ge=1, le=1_000_000)
    run_id: str | None = Field(default=None, max_length=80)
    connection: ConnectionTarget | None = None
    skip_robots: bool = False


class FetchResponse(BaseModel):
    """One fetched document or a single redirect hop the adapter did not follow."""

    model_config = ConfigDict(extra="forbid")

    requested_url: str = Field(min_length=1, max_length=2048)
    final_url: str = Field(min_length=1, max_length=2048)
    http_status: int = Field(ge=100, le=599)
    content_type: str | None = Field(default=None, max_length=200)
    retrieved_at: datetime
    content: str = Field(default="", max_length=1_000_000)
    redirects: list[RedirectHop] = Field(default_factory=list)
    location: str | None = Field(default=None, max_length=2048)
    provider: str = Field(min_length=1, max_length=80)
    provider_mode: ProviderMode
    usage: ProviderUsage


class ProcurementRequest(BaseModel):
    """A federal-notice search. Dates are inclusive bounds when both are set."""

    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1, max_length=300)
    posted_from: date | None = None
    posted_to: date | None = None
    limit: int = Field(ge=1, le=5)
    timeout_seconds: float = Field(gt=0, le=20)
    run_id: str | None = Field(default=None, max_length=80)

    @model_validator(mode="after")
    def dates_are_ordered(self) -> ProcurementRequest:
        if (
            self.posted_from is not None
            and self.posted_to is not None
            and self.posted_from > self.posted_to
        ):
            message = "posted_from must not be after posted_to"
            raise ValueError(message)
        return self


class ProcurementNotice(BaseModel):
    """A notice the procurement provider returned. The URL is not invented."""

    model_config = ConfigDict(extra="forbid")

    notice_id: str = Field(min_length=1, max_length=120)
    title: str = Field(min_length=1, max_length=300)
    url: str = Field(min_length=1, max_length=2048)
    posted_at: date | None = None
    excerpt: str = Field(min_length=1, max_length=1000)
    provider: str = Field(min_length=1, max_length=80)
    provider_mode: ProviderMode
    retrieved_at: datetime
    source_metadata: dict[str, str] = Field(default_factory=dict)

    @field_validator("url")
    @classmethod
    def url_is_http(cls, value: str) -> str:
        parts = urlsplit(value)
        if parts.scheme not in _HTTP or parts.hostname is None:
            message = "notice URL must be http or https"
            raise ValueError(message)
        return value


class ProcurementResponse(BaseModel):
    """Procurement output. An empty notice list is a valid provider result."""

    model_config = ConfigDict(extra="forbid")

    provider: str = Field(min_length=1, max_length=80)
    provider_mode: ProviderMode
    query: str
    notices: list[ProcurementNotice]
    usage: ProviderUsage


class SearchProvider(Protocol):
    """Search port. Live adapters are a later phase."""

    async def search(self, request: SearchRequest) -> SearchResponse:
        """Return provider results or raise ProviderError."""


class PageFetchProvider(Protocol):
    """Fetch port. Adapters return one response and do not follow redirects."""

    async def fetch(self, request: FetchRequest) -> FetchResponse:
        """Return one response or raise ProviderError."""


class ProcurementProvider(Protocol):
    """Federal procurement port."""

    async def search_opportunities(self, request: ProcurementRequest) -> ProcurementResponse:
        """Return notices or raise ProviderError."""


def provider_failure(scenario: str) -> ProviderError | None:
    """Build a fresh error for a scripted failure scenario."""
    if scenario == "timeout":
        return ProviderError("provider timed out", code="provider_timeout", retryable=True)
    if scenario == "rate_limit":
        return ProviderError(
            "provider rate limited the request",
            code="provider_rate_limited",
            retryable=True,
            status_code=429,
            retry_after_seconds=1,
        )
    if scenario == "temporary_failure":
        return ProviderError(
            "provider temporarily failed",
            code="provider_upstream",
            retryable=True,
            status_code=503,
        )
    if scenario == "permanent_failure":
        return ProviderError(
            "provider rejected the request",
            code="provider_upstream",
            retryable=False,
            status_code=404,
        )
    if scenario == "malformed":
        return ProviderError(
            "malformed provider result",
            code="provider_upstream",
            retryable=False,
        )
    return None
