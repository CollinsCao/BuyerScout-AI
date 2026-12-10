"""Fail-closed provider composition.

Live mode does not construct an adapter and does not fall back to a fake.
Fake providers are used only when live mode is off. This module does not import
a vendor SDK.

Each research run gets its own budget ledger from `open_run`. Concurrent calls
on that run share the ledger. Another run does not. Per-request timeouts stay
on the request. The run deadline is the separate monotonic ceiling from
`max_runtime_seconds`.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
from collections.abc import Awaitable, Callable
from typing import Literal, cast

from pydantic import BaseModel

from app.core.config import Settings
from app.core.logging import log_provider_operation
from app.providers.budget import BudgetLedger, BudgetLimits
from app.providers.contracts import (
    ConnectionTarget,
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
from app.providers.llm import (
    FakeLlmProvider,
    LlmMessage,
    LlmProvider,
    LlmProviderError,
    StructuredCompletion,
)
from app.providers.policy import RequestPolicy, content_exceeds, media_type_allowed
from app.providers.retry import Clock, SystemClock, call_with_retry, with_timeout
from app.providers.url_policy import (
    ExampleDnsResolver,
    UrlPolicy,
    ValidatedTarget,
    resolve_redirect,
)

logger = logging.getLogger("buyerscout.providers")
_LIVE_NAMES = {"tavily", "firecrawl", "sam_gov", "sam.gov", "anthropic"}
_REDIRECTS = {301, 302, 303, 307, 308}


class ProviderRegistry:
    """Explicit fake providers and the factory for one run's budget."""

    def __init__(
        self,
        *,
        search: SearchProvider,
        fetch: PageFetchProvider,
        procurement: ProcurementProvider,
        llm: LlmProvider,
        url_policy: UrlPolicy,
        request_policy: RequestPolicy,
        limits: BudgetLimits,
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
        self.limits = limits
        self.clock = clock
        self.sleep = sleep
        self.jitter = jitter
        self.mode = "fake"
        self.search_label = "fake_search"
        self.fetch_label = "fake_fetch"
        self.procurement_label = "fake_procurement"
        self.llm_label = "fake_llm"
        self.procurement_enabled = False
        self.model_name: str | None = None
        self.fallback_fetch: PageFetchProvider | None = None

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

    def open_run(
        self,
        run_id: str,
        *,
        limits: BudgetLimits | None = None,
        deadline: float | None = None,
    ) -> ProviderRun:
        """Create one independent run. Reuse the result for that run's calls."""
        if run_id.strip() == "" or len(run_id) > 80:
            message = "run id is invalid"
            raise ProviderError(message, code="validation_error")
        requested = limits or self.limits
        _require_within_approved(requested, self.limits)
        budget = BudgetLedger(requested)
        ceiling = self.clock.monotonic() + budget.limits.max_runtime_seconds
        resolved_deadline = ceiling if deadline is None or deadline > ceiling else deadline
        return ProviderRun(self, run_id, budget, resolved_deadline)


class ProviderRun:
    """One research run: its ledger, its deadline, and the shared providers."""

    def __init__(
        self,
        registry: ProviderRegistry,
        run_id: str,
        budget: BudgetLedger,
        deadline: float,
    ) -> None:
        self._registry = registry
        self.run_id = run_id
        self.budget = budget
        self.deadline = deadline
        self.input_tokens = 0
        self.output_tokens = 0
        self.tokens_known = False
        self.reported_units: dict[str, int] = {}

    async def search(self, request: SearchRequest) -> SearchResponse:
        """Search with the configured provider and consume one attempt per try."""
        if request.limit > self._registry.request_policy.max_results_per_query:
            message = "search limit exceeds the configured maximum"
            raise ProviderError(message, code="validation_error")
        owned = _bind_run(request, self.run_id)

        async def invoke(_attempt: int) -> SearchResponse:
            return await with_timeout(
                self._registry.search_provider.search(owned),
                owned.timeout_seconds,
            )

        response = await self._run("search", self._registry.search_label, None, invoke)
        units = response.usage.reported_units
        if units is not None:
            self.reported_units["search"] = self.reported_units.get("search", 0) + units
        return response

    async def complete_structured(
        self,
        task: str,
        schema: type[BaseModel],
        messages: list[LlmMessage],
        timeout: float,
    ) -> StructuredCompletion:
        """Run one structured LLM call through this run's budget."""
        if timeout <= 0 or timeout > self.request_policy.llm_timeout_seconds:
            message = "LLM timeout is outside the request policy"
            raise ProviderError(message, code="validation_error")

        async def invoke(_attempt: int) -> StructuredCompletion:
            try:
                return await with_timeout(
                    self._registry.llm.complete_structured(task, schema, messages, timeout),
                    timeout,
                )
            except LlmProviderError as exc:
                self._remember_tokens(getattr(exc, "usage", None))
                raise ProviderError(str(exc), code=exc.code, retryable=exc.retryable) from exc

        completion = await self._run("llm", self._registry.llm_label, None, invoke)
        self._remember_tokens(completion.usage)
        return completion

    def _remember_tokens(self, usage: object) -> None:
        """Store token counts when a response includes them, including a rejected payload."""
        if usage is None:
            return
        incoming = getattr(usage, "input_tokens", None)
        outgoing = getattr(usage, "output_tokens", None)
        if incoming is None and outgoing is None:
            return
        self.tokens_known = True
        if isinstance(incoming, int) and not isinstance(incoming, bool) and incoming >= 0:
            self.input_tokens += incoming
        if isinstance(outgoing, int) and not isinstance(outgoing, bool) and outgoing >= 0:
            self.output_tokens += outgoing

    def remaining_seconds(self) -> float:
        """Seconds left before the run deadline. This is not a hard preemption."""
        return self.deadline - self._registry.clock.monotonic()

    def accept_url(self, url: str) -> str | None:
        """Return the normalized URL, or None when the safety policy rejects it."""
        try:
            return self._registry.url_policy.validate(url).url
        except ProviderError:
            return None

    @property
    def request_policy(self) -> RequestPolicy:
        return self._registry.request_policy

    async def fetch(self, url: str, *, attempt_limit: int | None = None) -> FetchResponse:
        """Validate every hop, pin it, then fetch. A blocked URL is not fetched.

        `attempt_limit` caps retries for this page. It cannot exceed the policy
        and does not refund a started attempt or a redirect hop.
        """
        hops: list[RedirectHop] = []
        current = url
        policy = self._registry.request_policy
        for hop in range(policy.max_redirects + 1):
            target = self._registry.url_policy.validate(current)
            request = FetchRequest(
                url=target.url,
                timeout_seconds=policy.read_timeout_seconds,
                max_bytes=policy.max_response_bytes,
                run_id=self.run_id,
                connection=_connection_target(target),
            )

            async def invoke(
                _attempt: int,
                fetch_request: FetchRequest = request,
            ) -> FetchResponse:
                return await with_timeout(
                    self._registry.fetch_provider.fetch(fetch_request),
                    fetch_request.timeout_seconds,
                )

            try:
                response = await self._run(
                    "fetch",
                    self._registry.fetch_label,
                    target.host,
                    invoke,
                    attempt_limit=attempt_limit,
                )
            except ProviderError as exc:
                fallback = self._registry.fallback_fetch
                if fallback is None or not _fallback_allowed(exc):
                    raise
                response = await self._run_fallback(request, target.host, fallback)
            if response.http_status in _REDIRECTS and response.location:
                if hop == policy.max_redirects:
                    message = "redirect limit exceeded"
                    raise ProviderError(message, code="fetch_blocked")
                hops.append(RedirectHop(status_code=response.http_status, url=response.final_url))
                current = resolve_redirect(target.url, response.location)
                continue
            allowed = policy.allowed_content_types
            if not media_type_allowed(response.content_type, allowed):
                message = "content type is not allowed"
                raise ProviderError(message, code="fetch_blocked")
            if content_exceeds(response.content, policy.max_response_bytes):
                message = "response exceeds the size limit"
                raise ProviderError(message, code="fetch_blocked")
            if response.provider == "firecrawl" and self.accept_url(response.final_url) is None:
                message = "rendered page final URL is not allowed"
                raise ProviderError(message, code="fetch_blocked")
            units = response.usage.reported_units
            if units is not None:
                self.reported_units["fetch"] = self.reported_units.get("fetch", 0) + units
            return response.model_copy(update={"redirects": hops, "requested_url": url})
        message = "redirect limit exceeded"
        raise ProviderError(message, code="fetch_blocked")

    async def search_opportunities(self, request: ProcurementRequest) -> ProcurementResponse:
        """Query the configured procurement provider."""
        owned = _bind_run(request, self.run_id)

        async def invoke(_attempt: int) -> ProcurementResponse:
            return await with_timeout(
                self._registry.procurement_provider.search_opportunities(owned),
                owned.timeout_seconds,
            )

        return await self._run("procurement", self._registry.procurement_label, None, invoke)

    @property
    def mode(self) -> str:
        """fake, demo, or live. Stored on the run so later settings cannot relabel it."""
        return self._registry.mode

    @property
    def procurement_enabled(self) -> bool:
        """True only when the operator enabled SAM.gov for this live process."""
        return self._registry.procurement_enabled

    @property
    def model_name(self) -> str | None:
        """Documented model id for a live run, otherwise empty."""
        return self._registry.model_name

    async def _run_fallback(
        self,
        request: FetchRequest,
        host: str,
        fallback: PageFetchProvider,
    ) -> FetchResponse:
        """Spend a second fetch attempt on the explicit rendered-page provider."""

        async def invoke(_attempt: int) -> FetchResponse:
            return await with_timeout(fallback.fetch(request), request.timeout_seconds)

        return await self._run("fetch", "firecrawl", host, invoke)

    async def _run[T](
        self,
        operation: str,
        provider: str,
        host: str | None,
        invoke: Callable[[int], Awaitable[T]],
        *,
        attempt_limit: int | None = None,
    ) -> T:
        started = self._registry.clock.monotonic()
        attempt_number = 0

        async def tracked(attempt: int) -> T:
            nonlocal attempt_number
            attempt_number = attempt
            return await invoke(attempt)

        try:
            result = await call_with_retry(
                tracked,
                policy=self._registry.request_policy,
                budget=self.budget,
                budget_operation=operation,
                clock=self._registry.clock,
                sleep=self._registry.sleep,
                jitter=self._registry.jitter,
                deadline=self.deadline,
                attempt_limit=attempt_limit,
            )
        except ProviderError as exc:
            if attempt_number:
                self._log(
                    provider,
                    operation,
                    _outcome(exc),
                    started,
                    host,
                    None,
                    None,
                    attempt_number,
                )
            raise
        status = getattr(result, "http_status", None)
        body = getattr(result, "content", None)
        self._log(
            provider,
            operation,
            "ok",
            started,
            host,
            status if isinstance(status, int) else None,
            body if isinstance(body, str) else None,
            attempt_number,
        )
        return result

    def _log(
        self,
        provider: str,
        operation: str,
        outcome: str,
        started: float,
        host: str | None,
        http_status: int | None,
        content: str | None,
        attempt: int,
    ) -> None:
        duration_ms = max(int((self._registry.clock.monotonic() - started) * 1000), 0)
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
            attempt=attempt,
            budget_consumed=self.budget.attempted[operation],
            duration_ms=duration_ms,
            run_id=self.run_id,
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
    limits: BudgetLimits | None = None,
    sleep: Callable[[float], Awaitable[None]] | None = None,
    jitter: Callable[[], float] | None = None,
    clock: Clock | None = None,
) -> ProviderRegistry:
    """Build fakes when live mode is off. Live mode never falls back to a fake."""
    if settings.live_mode:
        return _live_registry(
            settings,
            search=search,
            fetch=fetch,
            procurement=procurement,
            llm=llm,
            url_policy=url_policy,
            request_policy=request_policy,
            limits=limits,
            sleep=sleep,
            jitter=jitter,
            clock=clock,
        )
    # The checked-in catalog is opt-in. Ordinary fake mode searches return nothing.
    scenario = "offline_demo" if settings.demo_mode else "empty"
    selected_search = search
    if selected_search is None:
        selected_search = (
            search_factory()
            if search_factory is not None
            else FakeSearchProvider(scenario=scenario)
        )
    fetch_scenario = "offline_demo" if settings.demo_mode else "success"
    registry = ProviderRegistry(
        search=selected_search,
        fetch=fetch if fetch is not None else FakePageFetchProvider(scenario=fetch_scenario),
        procurement=procurement if procurement is not None else FakeProcurementProvider(),
        llm=llm if llm is not None else FakeLlmProvider(),
        url_policy=url_policy if url_policy is not None else UrlPolicy(ExampleDnsResolver()),
        request_policy=request_policy if request_policy is not None else RequestPolicy(),
        limits=limits if limits is not None else BudgetLimits(),
        clock=clock if clock is not None else SystemClock(),
        sleep=sleep if sleep is not None else asyncio.sleep,
        jitter=jitter if jitter is not None else _no_jitter,
    )
    registry.mode = "demo" if settings.demo_mode else "fake"
    return registry


def _live_registry(
    settings: Settings,
    *,
    search: SearchProvider | None,
    fetch: PageFetchProvider | None,
    procurement: ProcurementProvider | None,
    llm: LlmProvider | None,
    url_policy: UrlPolicy | None,
    request_policy: RequestPolicy | None,
    limits: BudgetLimits | None,
    sleep: Callable[[float], Awaitable[None]] | None,
    jitter: Callable[[], float] | None,
    clock: Clock | None,
) -> ProviderRegistry:
    """Construct live adapters only after required credentials are present."""
    from app.providers.credentials import require_live_credentials

    credentials = require_live_credentials(settings)
    from app.providers.anthropic import AnthropicLlmProvider
    from app.providers.direct_fetch import DirectPageFetcher
    from app.providers.firecrawl import FirecrawlPageFetcher
    from app.providers.pinned_transport import pinning_supported
    from app.providers.samgov import DisabledProcurementProvider, SamGovProcurementProvider
    from app.providers.tavily import TavilySearchProvider
    from app.providers.url_policy import SystemDnsResolver
    if not pinning_supported() and credentials.firecrawl_api_key is None and fetch is None:
        message = "direct fetch cannot pin connections and Firecrawl is not enabled"
        raise ProviderError(message, code="live_providers_disabled")
    selected_fetch = fetch
    fallback: PageFetchProvider | None = None
    if selected_fetch is None:
        if pinning_supported():
            selected_fetch = DirectPageFetcher()
            if credentials.firecrawl_api_key is not None:
                fallback = FirecrawlPageFetcher(credentials.firecrawl_api_key)
        elif credentials.firecrawl_api_key is not None:
            selected_fetch = FirecrawlPageFetcher(credentials.firecrawl_api_key)
        else:
            message = "no page fetcher is available"
            raise ProviderError(message, code="live_providers_disabled")
    selected_procurement = procurement
    procurement_enabled = credentials.sam_gov_api_key is not None
    if selected_procurement is None:
        if credentials.sam_gov_api_key is not None:
            selected_procurement = SamGovProcurementProvider(credentials.sam_gov_api_key)
        else:
            selected_procurement = DisabledProcurementProvider()
    registry = ProviderRegistry(
        search=search if search is not None else TavilySearchProvider(credentials.tavily_api_key),
        fetch=selected_fetch,
        procurement=selected_procurement,
        llm=llm
        if llm is not None
        else AnthropicLlmProvider(credentials.anthropic_api_key, credentials.anthropic_model),
        url_policy=url_policy if url_policy is not None else UrlPolicy(SystemDnsResolver()),
        request_policy=request_policy if request_policy is not None else RequestPolicy(),
        limits=limits if limits is not None else BudgetLimits(),
        clock=clock if clock is not None else SystemClock(),
        sleep=sleep if sleep is not None else asyncio.sleep,
        jitter=jitter if jitter is not None else _no_jitter,
    )
    registry.mode = "live"
    registry.search_label = "tavily"
    registry.fetch_label = "direct_fetch" if pinning_supported() and fetch is None else "firecrawl"
    if fetch is not None:
        registry.fetch_label = "fetch"
    registry.procurement_label = "sam_gov"
    registry.llm_label = "anthropic"
    registry.procurement_enabled = procurement_enabled
    registry.model_name = credentials.anthropic_model
    registry.fallback_fetch = fallback
    return registry


def _fallback_allowed(exc: ProviderError) -> bool:
    """Use Firecrawl only after an eligible public fetch failed for a transport reason."""
    if getattr(exc, "fallback_allowed", True) is False:
        return False
    if exc.code in {"fetch_blocked", "provider_auth"}:
        return False
    if exc.status_code in {401, 403}:
        return False
    return exc.code in {"provider_timeout", "provider_upstream"}


def _bind_run[T: SearchRequest | ProcurementRequest](request: T, run_id: str) -> T:
    """Keep the provider request on the run that owns the budget."""
    if request.run_id is None:
        return cast(T, request.model_copy(update={"run_id": run_id}))
    if request.run_id != run_id:
        message = "request run id does not match the owning run"
        raise ProviderError(message, code="validation_error")
    return request


def _require_within_approved(requested: BudgetLimits, approved: BudgetLimits) -> None:
    """Reject a run limit that is higher than the limit approved for the registry."""
    for name in type(requested).model_fields:
        requested_value = getattr(requested, name)
        approved_value = getattr(approved, name)
        if isinstance(requested_value, int) and requested_value > approved_value:
            message = f"{name} exceeds the approved limit"
            raise ProviderError(message, code="validation_error")


def _connection_target(target: ValidatedTarget) -> ConnectionTarget:
    """Copy one validated hop into the immutable target the adapter receives."""
    scheme: Literal["http", "https"]
    if target.scheme == "http":
        scheme = "http"
    elif target.scheme == "https":
        scheme = "https"
    else:
        message = "URL scheme is not allowed"
        raise ProviderError(message, code="fetch_blocked")
    return ConnectionTarget(
        url=target.url,
        scheme=scheme,
        host=target.host,
        port=target.port,
        pinned_addresses=tuple(target.pinned_addresses),
    )


def _no_jitter() -> float:
    return 0.0


def _outcome(exc: ProviderError) -> str:
    if exc.code == "fetch_blocked":
        return "blocked"
    if exc.code == "budget_exhausted":
        return "budget_exhausted"
    return "error"
