"""Fail-closed provider composition.

Live mode does not construct an adapter and does not fall back to a fake.
Fake providers are used only when live mode is off. This module does not import
a vendor SDK.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
from collections.abc import Awaitable, Callable

from app.core.config import Settings
from app.core.logging import log_provider_operation
from app.providers.budget import BudgetLedger
from app.providers.contracts import (
    FetchRequest,
    FetchResponse,
    PageFetchProvider,
    ProcurementProvider,
    ProcurementRequest,
    ProcurementResponse,
    RedirectHop,
    SearchProvider,
    SearchRequest,
    SearchResponse,
)
from app.providers.errors import ProviderError
from app.providers.fakes import (
    FakePageFetchProvider,
    FakeProcurementProvider,
    FakeSearchProvider,
)
from app.providers.llm import FakeLlmProvider, LlmProvider
from app.providers.policy import RequestPolicy, content_exceeds, media_type_allowed
from app.providers.retry import Clock, SystemClock, call_with_retry, with_timeout
from app.providers.url_policy import ExampleDnsResolver, UrlPolicy, resolve_redirect

logger = logging.getLogger("buyerscout.providers")
_LIVE_NAMES = {"tavily", "firecrawl", "sam_gov", "sam.gov", "anthropic"}
_REDIRECTS = {301, 302, 303, 307, 308}


class ProviderRegistry:
    """Explicit fake providers, URL policy, and the run budget."""

    def __init__(
        self,
        *,
        search: SearchProvider,
        fetch: PageFetchProvider,
        procurement: ProcurementProvider,
        llm: LlmProvider,
        url_policy: UrlPolicy,
        request_policy: RequestPolicy,
        budget: BudgetLedger,
        clock: Clock,
        sleep: Callable[[float], Awaitable[None]],
        jitter: Callable[[], float],
    ) -> None:
        self.search_provider = search
        self.fetch_provider = fetch
        self.procurement_provider = procurement
        self.llm = llm
        self.url_policy = url_policy
        self.request_policy = request_policy
        self.budget = budget
        self.clock = clock
        self.sleep = sleep
        self.jitter = jitter
        self.mode = "fake"

    def require(self, name: str) -> object:
        """Return a configured fake provider. Live names are rejected."""
        if name in _LIVE_NAMES:
            message = "live providers are not available"
            raise ProviderError(message, code="live_providers_disabled")
        known: dict[str, object] = {
            "fake_search": self.search_provider,
            "fake_fetch": self.fetch_provider,
            "fake_procurement": self.procurement_provider,
            "fake_llm": self.llm,
        }
        if name not in known:
            message = "provider is not configured"
            raise ProviderError(message, code="validation_error")
        return known[name]

    async def search(self, request: SearchRequest) -> SearchResponse:
        """Search with the configured provider and consume one attempt per try."""
        if request.limit > self.request_policy.max_results_per_query:
            message = "search limit exceeds the configured maximum"
            raise ProviderError(message, code="validation_error")

        async def invoke(_attempt: int) -> SearchResponse:
            return await with_timeout(
                self.search_provider.search(request),
                request.timeout_seconds,
            )

        return await self._run("search", "fake_search", request.run_id, None, invoke)

    async def fetch(self, url: str, *, run_id: str | None = None) -> FetchResponse:
        """Validate every hop, then fetch. A blocked URL does not call the adapter."""
        hops: list[RedirectHop] = []
        current = url
        for hop in range(self.request_policy.max_redirects + 1):
            target = self.url_policy.validate(current)
            request = FetchRequest(
                url=target.url,
                timeout_seconds=self.request_policy.read_timeout_seconds,
                max_bytes=self.request_policy.max_response_bytes,
                run_id=run_id,
            )

            async def invoke(_attempt: int, fetch_request: FetchRequest = request) -> FetchResponse:
                return await with_timeout(
                    self.fetch_provider.fetch(fetch_request),
                    fetch_request.timeout_seconds,
                )

            response = await self._run("fetch", "fake_fetch", run_id, target.host, invoke)
            if response.http_status in _REDIRECTS and response.location:
                if hop == self.request_policy.max_redirects:
                    message = "redirect limit exceeded"
                    raise ProviderError(message, code="fetch_blocked")
                hops.append(RedirectHop(status_code=response.http_status, url=response.final_url))
                current = resolve_redirect(target.url, response.location)
                continue
            allowed = self.request_policy.allowed_content_types
            if not media_type_allowed(response.content_type, allowed):
                message = "content type is not allowed"
                raise ProviderError(message, code="fetch_blocked")
            if content_exceeds(response.content, self.request_policy.max_response_bytes):
                message = "response exceeds the size limit"
                raise ProviderError(message, code="fetch_blocked")
            return response.model_copy(update={"redirects": hops, "requested_url": url})
        message = "redirect limit exceeded"
        raise ProviderError(message, code="fetch_blocked")

    async def search_opportunities(self, request: ProcurementRequest) -> ProcurementResponse:
        """Query the configured procurement provider."""

        async def invoke(_attempt: int) -> ProcurementResponse:
            return await with_timeout(
                self.procurement_provider.search_opportunities(request),
                request.timeout_seconds,
            )

        return await self._run(
            "procurement",
            "fake_procurement",
            request.run_id,
            None,
            invoke,
        )

    async def _run[T](
        self,
        operation: str,
        provider: str,
        run_id: str | None,
        host: str | None,
        invoke: Callable[[int], Awaitable[T]],
    ) -> T:
        started = self.clock.monotonic()
        try:
            result = await call_with_retry(
                invoke,
                policy=self.request_policy,
                budget=self.budget,
                budget_operation=operation,
                clock=self.clock,
                sleep=self.sleep,
                jitter=self.jitter,
                deadline=None,
            )
        except ProviderError as exc:
            self._log(provider, operation, _outcome(exc), started, run_id, host, None, None)
            raise
        status = getattr(result, "http_status", None)
        body = getattr(result, "content", None)
        self._log(
            provider,
            operation,
            "ok",
            started,
            run_id,
            host,
            status if isinstance(status, int) else None,
            body if isinstance(body, str) else None,
        )
        return result

    def _log(
        self,
        provider: str,
        operation: str,
        outcome: str,
        started: float,
        run_id: str | None,
        host: str | None,
        http_status: int | None,
        content: str | None,
    ) -> None:
        duration_ms = max(int((self.clock.monotonic() - started) * 1000), 0)
        byte_length = None
        content_hash = None
        if content is not None:
            encoded = content.encode("utf-8")
            byte_length = len(encoded)
            content_hash = hashlib.sha256(encoded).hexdigest()
        log_provider_operation(
            logger,
            provider=provider,
            operation=operation,
            outcome=outcome,
            attempt=self.budget.attempted[operation],
            budget_consumed=self.budget.attempted[operation],
            duration_ms=duration_ms,
            run_id=run_id,
            host=host,
            http_status=http_status,
            byte_length=byte_length,
            content_hash=content_hash,
        )


def build_providers(
    settings: Settings,
    *,
    search: SearchProvider | None = None,
    fetch: PageFetchProvider | None = None,
    procurement: ProcurementProvider | None = None,
    llm: LlmProvider | None = None,
    search_factory: Callable[[], SearchProvider] | None = None,
    url_policy: UrlPolicy | None = None,
    request_policy: RequestPolicy | None = None,
    budget: BudgetLedger | None = None,
    sleep: Callable[[float], Awaitable[None]] | None = None,
    jitter: Callable[[], float] | None = None,
    clock: Clock | None = None,
) -> ProviderRegistry:
    """Build fakes when live mode is off. Reject live mode before any factory runs."""
    if settings.live_mode:
        message = "live providers are not available"
        raise ProviderError(message, code="live_providers_disabled")
    selected_search = search
    if selected_search is None:
        selected_search = search_factory() if search_factory is not None else FakeSearchProvider()
    return ProviderRegistry(
        search=selected_search,
        fetch=fetch if fetch is not None else FakePageFetchProvider(),
        procurement=procurement if procurement is not None else FakeProcurementProvider(),
        llm=llm if llm is not None else FakeLlmProvider(),
        url_policy=url_policy if url_policy is not None else UrlPolicy(ExampleDnsResolver()),
        request_policy=request_policy if request_policy is not None else RequestPolicy(),
        budget=budget if budget is not None else BudgetLedger(),
        clock=clock if clock is not None else SystemClock(),
        sleep=sleep if sleep is not None else asyncio.sleep,
        jitter=jitter if jitter is not None else _no_jitter,
    )


def _no_jitter() -> float:
    return 0.0


def _outcome(exc: ProviderError) -> str:
    if exc.code == "fetch_blocked":
        return "blocked"
    if exc.code == "budget_exhausted":
        return "budget_exhausted"
    return "error"
