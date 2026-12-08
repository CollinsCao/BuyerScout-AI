"""Operator command for one small live research check.

Run it with `uv run python -m app.live_smoke` from `backend/`. It prints which
providers are required, whether credentials are present, and the request
ceilings. It does not print secret values. It does not call a provider unless
live mode is configured and BUYERSCOUT_LIVE_SMOKE_APPROVED is exactly `yes`.
Dollar cost stays unknown because the reviewed provider pages did not state a
dollar rate. Tests and CI call `build_report` only.
"""

from __future__ import annotations

import asyncio
import os
import sys
from dataclasses import dataclass

from app.core.config import Settings
from app.providers.budget import BudgetLimits
from app.providers.credentials import require_live_credentials
from app.providers.errors import ProviderError

_APPROVAL = "yes"


@dataclass(frozen=True)
class SmokeReport:
    """Text for the operator and whether the command must stop before any call."""

    lines: tuple[str, ...]
    pending: bool


def build_report(settings: Settings) -> SmokeReport:
    """Describe the smoke scenario without reading or printing secret values."""
    limits = BudgetLimits()
    ready = _credentials_ready(settings)
    approved = os.environ.get("BUYERSCOUT_LIVE_SMOKE_APPROVED") == _APPROVAL
    lines = (
        "scenario: residential dishwashers for export to the United States",
        "buyers: importers, distributors, wholesalers, private-label buyers",
        "required providers: tavily, anthropic",
        "optional providers: firecrawl, sam.gov",
        f"live_mode: {settings.live_mode}",
        f"demo_mode: {settings.demo_mode}",
        f"tavily_key_present: {_present(settings.tavily_api_key)}",
        f"anthropic_key_present: {_present(settings.anthropic_api_key)}",
        f"anthropic_model_set: {settings.anthropic_model != ''}",
        f"firecrawl_enabled: {settings.firecrawl_enabled}",
        f"firecrawl_key_present: {_present(settings.firecrawl_api_key)}",
        f"sam_gov_enabled: {settings.sam_gov_enabled}",
        f"sam_gov_key_present: {_present(settings.sam_gov_api_key)}",
        f"max_search_queries: {limits.max_search_queries}",
        f"max_results_per_query: {limits.max_results_per_query}",
        f"max_pages_per_company: {limits.max_pages_per_company}",
        f"max_llm_calls: {limits.max_llm_calls}",
        f"max_runtime_seconds: {limits.max_runtime_seconds}",
        "estimated_max_cost_usd: unknown",
        "dollar prices were not stated on the provider pages reviewed on 2026-12-08",
    )
    return SmokeReport(lines=lines, pending=not (approved and ready))


def main() -> int:
    """Print the report. Paid calls stay behind the explicit approval gate."""
    report = build_report(Settings())
    sys.stdout.write("\n".join(report.lines) + "\n")
    if report.pending:
        sys.stdout.write("LIVE_SMOKE_PENDING\n")
        return 0
    return asyncio.run(_execute_approved_smoke())


async def _execute_approved_smoke() -> int:
    """Reserved for an operator who set the approval variable. Tests do not call this."""
    message = "live smoke execution is not run by the implementation session"
    raise RuntimeError(message)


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


if __name__ == "__main__":
    raise SystemExit(main())
