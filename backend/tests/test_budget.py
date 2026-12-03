"""Per-run budgets fail closed, including under concurrency."""

from __future__ import annotations

import asyncio

import pytest
from pydantic import ValidationError

from app.providers.budget import BudgetLedger, BudgetLimits
from app.providers.errors import ProviderError


def test_limits_preserve_the_architecture_defaults_and_cannot_be_raised() -> None:
    limits = BudgetLimits()

    assert limits.max_search_queries == 12
    assert limits.max_llm_calls == 40
    assert limits.max_page_bytes == 1_000_000
    assert limits.max_attempts == 3
    assert limits.operation_limit("search") == 12
    assert limits.operation_limit("llm") == 40
    assert limits.operation_limit("fetch") == 100
    assert limits.operation_limit("procurement") == 12
    with pytest.raises(ValidationError):
        BudgetLimits(max_llm_calls=41)
    with pytest.raises(ValidationError):
        BudgetLimits(max_search_queries=13)


def test_lowered_page_caps_lower_the_fetch_ceiling() -> None:
    limits = BudgetLimits(max_pages_per_company=1, max_discovered_companies=2)

    assert limits.operation_limit("fetch") == 2


@pytest.mark.asyncio
async def test_reservation_attempt_success_and_failure_are_distinct() -> None:
    ledger = BudgetLedger(BudgetLimits(max_search_queries=2))
    held = await ledger.reserve("search")

    assert ledger.reserved["search"] == 1
    assert ledger.attempted["search"] == 0
    await ledger.start(held)
    assert ledger.reserved["search"] == 0
    assert ledger.attempted["search"] == 1
    await ledger.succeed("search")
    assert ledger.succeeded["search"] == 1
    assert ledger.failed["search"] == 0

    failed = await ledger.reserve("search")
    await ledger.start(failed)
    await ledger.fail("search")

    assert ledger.attempted["search"] == 2
    assert ledger.failed["search"] == 1
    with pytest.raises(ProviderError) as captured:
        await ledger.reserve("search")
    assert captured.value.code == "budget_exhausted"
    assert captured.value.retryable is False


@pytest.mark.asyncio
async def test_a_released_reservation_does_not_count_as_an_attempt() -> None:
    ledger = BudgetLedger(BudgetLimits(max_search_queries=1))
    held = await ledger.reserve("search")
    await ledger.release(held)

    assert ledger.reserved["search"] == 0
    assert ledger.attempted["search"] == 0
    await ledger.reserve("search")
    assert ledger.reserved["search"] == 1


@pytest.mark.asyncio
async def test_concurrent_reservations_cannot_bypass_the_ceiling() -> None:
    ledger = BudgetLedger(BudgetLimits(max_search_queries=5))

    async def once() -> str:
        try:
            await ledger.reserve("search")
        except ProviderError as exc:
            return exc.code
        return "reserved"

    results = await asyncio.gather(*[once() for _ in range(20)])

    assert results.count("reserved") == 5
    assert results.count("budget_exhausted") == 15
    assert ledger.reserved["search"] == 5
    assert ledger.attempted["search"] == 0
