"""Operator commands for a bounded live check.

From `backend/`:

    uv run python -m app.live_smoke
    uv run python -m app.live_smoke check tavily
    uv run python -m app.live_smoke check anthropic
    uv run python -m app.live_smoke research

The default command only prints a preflight report. It does not open a provider
connection. `check` and `research` are separate. Both fail closed unless live
mode, credentials, and BUYERSCOUT_LIVE_SMOKE_APPROVED=yes are set. Research
also requires PostgreSQL. Tests call the functions with injected fakes and do
not use these commands against the network.
"""

from __future__ import annotations

import asyncio
import os
import sys
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict

from app.core.config import Settings
from app.domain.contracts import GeographicConstraint, ProductInput
from app.industry.loader import default_industry_pack_dir, load_industry_pack
from app.persistence.records import NewResearchRun
from app.persistence.store import build_engine, build_session_factory
from app.providers.budget import BudgetLimits
from app.providers.contracts import SearchRequest
from app.providers.credentials import require_live_credentials
from app.providers.errors import ProviderError
from app.providers.llm import LlmMessage
from app.providers.policy import RequestPolicy
from app.providers.registry import ProviderRegistry, build_providers
from app.workflow.research import (
    DatabaseSessions,
    ResearchOutcome,
    SessionOpener,
    run_research,
)

_APPROVAL = "yes"
_CONNECT_OUTPUT_TOKENS = 64
_SCENARIO = "residential dishwashers for export to the United States"


class _Ping(BaseModel):
    """One boolean. The connectivity check does not ask for buyer data."""

    model_config = ConfigDict(extra="forbid")

    ok: bool


def smoke_limits() -> BudgetLimits:
    """Ceilings for one small research smoke. They are below the ordinary table."""
    return BudgetLimits(
        max_iterations=2,
        target_qualified=2,
        max_discovered_companies=3,
        max_search_queries=2,
        max_results_per_query=2,
        max_pages_per_company=1,
        max_page_bytes=200_000,
        max_llm_calls=8,
        max_runtime_seconds=120,
        fetch_concurrency=1,
        llm_concurrency=1,
        http_read_timeout_seconds=10,
        max_redirects=2,
        max_attempts=2,
        llm_timeout_seconds=30,
    )


def smoke_policy() -> RequestPolicy:
    """Per-call limits that match the research-smoke budget."""
    return RequestPolicy(
        read_timeout_seconds=10,
        max_response_bytes=200_000,
        max_redirects=2,
        max_attempts=2,
        max_results_per_query=2,
        llm_timeout_seconds=30,
    )


def connectivity_limits() -> BudgetLimits:
    """One provider call. A retry is not allowed."""
    return BudgetLimits(
        max_iterations=1,
        target_qualified=1,
        max_discovered_companies=1,
        max_search_queries=1,
        max_results_per_query=1,
        max_pages_per_company=1,
        max_page_bytes=100_000,
        max_llm_calls=1,
        max_runtime_seconds=30,
        fetch_concurrency=1,
        llm_concurrency=1,
        http_read_timeout_seconds=10,
        max_redirects=1,
        max_attempts=1,
        llm_timeout_seconds=20,
    )


def connectivity_policy() -> RequestPolicy:
    """One attempt and a short timeout for a connectivity check."""
    return RequestPolicy(
        read_timeout_seconds=10,
        max_response_bytes=100_000,
        max_redirects=1,
        max_attempts=1,
        max_results_per_query=1,
        llm_timeout_seconds=20,
    )


class SmokeReport:
    """Preflight text. `pending` means no provider call is authorized."""

    def __init__(self, lines: tuple[str, ...], pending: bool) -> None:
        self.lines = lines
        self.pending = pending


def build_report(settings: Settings) -> SmokeReport:
    """Describe the smoke scenario without reading or printing secret values."""
    smoke = smoke_limits()
    ordinary = BudgetLimits()
    approved = _approved()
    ready = _credentials_ready(settings)
    enabled = _enabled_providers(settings)
    model = settings.anthropic_model if settings.anthropic_model else "unset"
    lines = (
        f"scenario: {_SCENARIO}",
        "buyers: importers, distributors, wholesalers, private-label buyers",
        "required providers: tavily, anthropic",
        "optional providers: firecrawl, sam.gov",
        f"enabled_providers: {', '.join(enabled)}",
        f"live_mode: {settings.live_mode}",
        f"demo_mode: {settings.demo_mode}",
        f"tavily_key_present: {_present(settings.tavily_api_key)}",
        f"anthropic_key_present: {_present(settings.anthropic_api_key)}",
        f"anthropic_model: {model}",
        f"firecrawl_enabled: {settings.firecrawl_enabled}",
        f"firecrawl_key_present: {_present(settings.firecrawl_api_key)}",
        f"sam_gov_enabled: {settings.sam_gov_enabled}",
        f"sam_gov_key_present: {_present(settings.sam_gov_api_key)}",
        f"database_url_present: {settings.database_url is not None}",
        f"live_smoke_approved: {approved}",
        f"smoke_max_search_queries: {smoke.max_search_queries}",
        f"smoke_max_results_per_query: {smoke.max_results_per_query}",
        f"smoke_max_pages_per_company: {smoke.max_pages_per_company}",
        "smoke_distinct_page_urls_per_company: 1",
        (
            "smoke_fetch_attempt_budget: "
            f"{smoke.max_pages_per_company * smoke.max_discovered_companies}"
        ),
        f"smoke_max_attempts_per_operation: {smoke.max_attempts}",
        f"smoke_max_redirects: {smoke.max_redirects}",
        "smoke_robots: one cached request per origin inside the page attempt",
        "smoke_firecrawl: disabled",
        f"smoke_max_llm_calls: {smoke.max_llm_calls}",
        f"smoke_max_runtime_seconds: {smoke.max_runtime_seconds}",
        f"ordinary_max_search_queries: {ordinary.max_search_queries}",
        f"ordinary_max_llm_calls: {ordinary.max_llm_calls}",
        f"ordinary_max_runtime_seconds: {ordinary.max_runtime_seconds}",
        "connectivity_max_requests_per_provider: 1",
        f"connectivity_anthropic_max_output_tokens: {_CONNECT_OUTPUT_TOKENS}",
        "tavily_published_unit: 1 API credit per basic search",
        "tavily_published_payg_usd_per_credit: 0.008",
        "tavily_price_date: 2026-12-08",
        "tavily_account_cost_usd: unknown",
        "anthropic_token_price_usd: unknown",
        "firecrawl_published_unit: 1 credit per markdown scrape",
        "firecrawl_dollar_price_usd: unknown",
        "sam_gov_dollar_price_usd: unknown",
        "estimated_max_cost_usd: unknown",
    )
    redacted = tuple(_redact(line, settings) for line in lines)
    return SmokeReport(lines=redacted, pending=not (approved and ready))


def main(argv: list[str] | None = None) -> int:
    """Print the preflight report, or run one explicitly named live check."""
    args = list(sys.argv[1:] if argv is None else argv)
    settings = Settings()
    report = build_report(settings)
    _write("\n".join(report.lines))
    if not args:
        if report.pending:
            _write("LIVE_SMOKE_PENDING")
        else:
            _write("LIVE_SMOKE_AUTHORIZED")
            _write("next: python -m app.live_smoke check tavily")
            _write("next: python -m app.live_smoke check anthropic")
            _write("next: python -m app.live_smoke research")
        return 0
    if report.pending:
        _write("LIVE_SMOKE_PENDING")
        return 2
    if args == ["check", "tavily"]:
        return asyncio.run(check_provider(settings, "tavily"))
    if args == ["check", "anthropic"]:
        return asyncio.run(check_provider(settings, "anthropic"))
    if args == ["research"]:
        return asyncio.run(execute_research_smoke(settings))
    _write("usage: python -m app.live_smoke [check tavily|check anthropic|research]")
    return 2


async def check_provider(
    settings: Settings,
    provider: str,
    *,
    registry: ProviderRegistry | None = None,
) -> int:
    """Place one Tavily or Anthropic call. The response body is not printed."""
    if provider not in {"tavily", "anthropic"}:
        _write("LIVE_SMOKE_PENDING")
        return 2
    if not _approved() or not _credentials_ready(settings):
        _write("LIVE_SMOKE_PENDING")
        return 2
    selected = registry if registry is not None else _connectivity_registry(settings, provider)
    run = selected.open_run(f"smoke-{provider}", limits=connectivity_limits())
    try:
        reported: int | None = None
        if provider == "tavily":
            response = await run.search(
                SearchRequest(
                    query="BuyerScout connectivity check",
                    limit=1,
                    timeout_seconds=10,
                    run_id=run.run_id,
                )
            )
            reported = response.usage.reported_units
        else:
            await run.complete_structured(
                "smoke_ping",
                _Ping,
                [LlmMessage(role="user", content="Return ok as true.")],
                20,
            )
    except ProviderError as exc:
        _write(f"connectivity_provider: {provider}")
        _write(f"error_code: {exc.code}")
        _write(f"attempts: {run.budget.attempted['search' if provider == 'tavily' else 'llm']}")
        _write("LIVE_SMOKE_CONNECTIVITY_FAILED")
        return 1
    operation = "search" if provider == "tavily" else "llm"
    _write(f"connectivity_provider: {provider}")
    _write(f"attempts: {run.budget.attempted[operation]}")
    _write(f"succeeded: {run.budget.succeeded[operation]}")
    if provider == "tavily":
        _write(f"reported_units: {reported if reported is not None else 'unknown'}")
    else:
        if run.tokens_known:
            _write(f"input_tokens: {run.input_tokens}")
            _write(f"output_tokens: {run.output_tokens}")
        else:
            _write("input_tokens: unknown")
            _write("output_tokens: unknown")
    _write("LIVE_SMOKE_CONNECTIVITY_OK")
    return 0


async def execute_research_smoke(
    settings: Settings,
    *,
    registry: ProviderRegistry | None = None,
    sessions: SessionOpener | None = None,
    runner: Callable[..., Awaitable[ResearchOutcome]] | None = None,
) -> int:
    """Run one small research workflow. An empty shortlist is a successful result."""
    if not _approved() or not _credentials_ready(settings):
        _write("LIVE_SMOKE_PENDING")
        return 2
    close: Callable[[], None] | None = None
    if sessions is None:
        if settings.database_url is None:
            _write("database_url_present: False")
            _write("LIVE_SMOKE_PENDING")
            return 2
        sessions, close = _database_sessions(settings)
    selected = registry if registry is not None else _research_registry(settings)
    limits = smoke_limits()
    pack = load_industry_pack(default_industry_pack_dir() / "home_appliances.yaml")
    product = ProductInput(
        industry_id="home_appliances",
        product_description=_SCENARIO,
        geography=GeographicConstraint(country="US"),
        buyer_categories=["importer", "distributor", "wholesaler", "private_label_brand"],
    )
    try:
        with sessions.transaction() as store:
            created = store.create_run(
                NewResearchRun(
                    industry_id=pack.id,
                    industry_pack_version=pack.version,
                    industry_pack_hash=pack.content_hash,
                    status="queued",
                    provider_mode="live",
                    input_payload={
                        "industry_id": product.industry_id,
                        "product_description": product.product_description[:500],
                        "buyer_categories": ",".join(product.buyer_categories),
                    },
                    budgets={
                        key: value
                        for key, value in limits.model_dump().items()
                        if isinstance(value, int)
                    },
                    progress_stage="queued",
                )
            )
        provider_run = selected.open_run(str(created.id), limits=limits)
        research = runner if runner is not None else run_research
        outcome = await research(
            product=product,
            pack=pack,
            run=provider_run,
            sessions=sessions,
            now=datetime.now(UTC),
            existing_run_id=created.id,
        )
    except ProviderError as exc:
        _write(f"error_code: {_redact(exc.code, settings)}")
        _write("LIVE_SMOKE_RESEARCH_FAILED")
        return 1
    finally:
        if close is not None:
            close()
    _write(f"run_id: {outcome.run_id}")
    _write(f"status: {outcome.status}")
    _write(f"stop_reason: {outcome.stop_reason}")
    _write(f"qualified_count: {len(outcome.qualified)}")
    _write(f"company_count: {len(outcome.companies)}")
    _write(f"error_count: {len(outcome.errors)}")
    for item in outcome.errors:
        _write(f"error: {_redact(item, settings)}")
    _write(f"search_attempts: {provider_run.budget.attempted['search']}")
    _write(f"fetch_attempts: {provider_run.budget.attempted['fetch']}")
    _write(f"llm_attempts: {provider_run.budget.attempted['llm']}")
    if provider_run.tokens_known:
        _write(f"input_tokens: {provider_run.input_tokens}")
        _write(f"output_tokens: {provider_run.output_tokens}")
    else:
        _write("input_tokens: unknown")
        _write("output_tokens: unknown")
    if outcome.status in {"completed", "completed_partial"}:
        _write("LIVE_SMOKE_RESEARCH_OK")
        return 0
    _write("LIVE_SMOKE_RESEARCH_FAILED")
    return 1


def _connectivity_registry(settings: Settings, provider: str) -> ProviderRegistry:
    limits = connectivity_limits()
    policy = connectivity_policy()
    if provider == "anthropic":
        from app.providers.anthropic import AnthropicLlmProvider

        credentials = require_live_credentials(settings)
        llm = AnthropicLlmProvider(
            credentials.anthropic_api_key,
            credentials.anthropic_model,
            max_output_tokens=_CONNECT_OUTPUT_TOKENS,
        )
        return build_providers(settings, llm=llm, limits=limits, request_policy=policy)
    return build_providers(settings, limits=limits, request_policy=policy)


def _research_registry(settings: Settings) -> ProviderRegistry:
    return build_providers(settings, limits=smoke_limits(), request_policy=smoke_policy())


def _database_sessions(settings: Settings) -> tuple[DatabaseSessions, Callable[[], None]]:
    if settings.database_url is None:
        message = "BUYERSCOUT_DATABASE_URL is required for a live research smoke"
        raise ProviderError(message, code="live_providers_disabled")
    engine = build_engine(settings.database_url.get_secret_value())
    return DatabaseSessions(build_session_factory(engine)), engine.dispose


def _enabled_providers(settings: Settings) -> list[str]:
    enabled = ["tavily", "direct_fetch", "anthropic"]
    if settings.firecrawl_enabled:
        enabled.append("firecrawl")
    if settings.sam_gov_enabled:
        enabled.append("sam.gov")
    return enabled


def _approved() -> bool:
    return os.environ.get("BUYERSCOUT_LIVE_SMOKE_APPROVED") == _APPROVAL


def _credentials_ready(settings: Settings) -> bool:
    if not settings.live_mode:
        return False
    try:
        require_live_credentials(settings)
    except ProviderError:
        return False
    return True


def _present(value: object) -> bool:
    if value is None:
        return False
    getter = getattr(value, "get_secret_value", None)
    if callable(getter):
        loaded = getter()
        return isinstance(loaded, str) and loaded.strip() != ""
    return isinstance(value, str) and value.strip() != ""


def _redact(text: str, settings: Settings) -> str:
    cleaned = text
    for secret in settings.secret_values():
        if secret:
            cleaned = cleaned.replace(secret, "[redacted]")
    return cleaned


def _write(line: str) -> None:
    sys.stdout.write(line + "\n")


if __name__ == "__main__":
    raise SystemExit(main())
