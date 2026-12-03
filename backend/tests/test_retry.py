"""Retries stop on permanent errors and consume the run budget."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

import pytest

from app.providers.budget import BudgetLedger, BudgetLimits
from app.providers.errors import ProviderError
from app.providers.policy import RequestPolicy
from app.providers.retry import Clock, call_with_retry, with_timeout


class ManualClock:
    def __init__(self) -> None:
        self.now = 0.0

    def monotonic(self) -> float:
        return self.now


@dataclass
class RetryOutcome:
    result: str | None
    error: ProviderError | None
    delays: list[float]
    ledger: BudgetLedger


def _policy(**overrides: object) -> RequestPolicy:
    payload: dict[str, object] = {"max_attempts": 3}
    payload.update(overrides)
    return RequestPolicy.model_validate(payload)


def _timeout() -> ProviderError:
    return ProviderError("timed out", code="provider_timeout", retryable=True)


async def _run(
    errors: list[ProviderError],
    *,
    policy: RequestPolicy | None = None,
    limits: BudgetLimits | None = None,
    clock: Clock | None = None,
    deadline: float | None = None,
) -> RetryOutcome:
    delays: list[float] = []
    remaining = list(errors)
    used_clock = clock or ManualClock()
    ledger = BudgetLedger(limits or BudgetLimits())

    async def operation(_attempt: int) -> str:
        if remaining:
            raise remaining.pop(0)
        return "ok"

    async def sleep(seconds: float) -> None:
        delays.append(seconds)
        if isinstance(used_clock, ManualClock):
            used_clock.now += seconds

    try:
        result = await call_with_retry(
            operation,
            policy=policy or _policy(),
            budget=ledger,
            budget_operation="search",
            clock=used_clock,
            sleep=sleep,
            jitter=lambda: 0.0,
            deadline=deadline,
        )
    except ProviderError as exc:
        return RetryOutcome(None, exc, delays, ledger)
    return RetryOutcome(result, None, delays, ledger)


@pytest.mark.asyncio
async def test_timeout_retries_until_max_attempts_and_each_attempt_is_spent() -> None:
    exhausted = await _run([_timeout(), _timeout(), _timeout()])
    recovered = await _run([_timeout(), _timeout()])

    assert exhausted.error is not None
    assert exhausted.error.code == "provider_timeout"
    assert exhausted.ledger.attempted["search"] == 3
    assert exhausted.ledger.failed["search"] == 3
    assert exhausted.ledger.succeeded["search"] == 0
    assert recovered.result == "ok"
    assert recovered.ledger.attempted["search"] == 3
    assert recovered.ledger.failed["search"] == 2
    assert recovered.ledger.succeeded["search"] == 1
    assert recovered.delays == [0.1, 0.2]


@pytest.mark.asyncio
@pytest.mark.parametrize("status_code", [400, 401, 403, 404])
async def test_permanent_http_statuses_are_not_retried(status_code: int) -> None:
    outcome = await _run(
        [
            ProviderError(
                "rejected",
                code="provider_upstream",
                retryable=True,
                status_code=status_code,
            )
        ]
    )

    assert outcome.error is not None
    assert outcome.delays == []
    assert outcome.ledger.attempted["search"] == 1
    assert outcome.ledger.failed["search"] == 1


@pytest.mark.asyncio
async def test_validation_and_blocked_fetches_are_not_retried() -> None:
    blocked = ProviderError("blocked", code="fetch_blocked", retryable=True)
    outcome = await _run([blocked, blocked])

    assert outcome.error is not None
    assert outcome.error.code == "fetch_blocked"
    assert outcome.ledger.attempted["search"] == 1


@pytest.mark.asyncio
async def test_retry_after_is_capped_and_must_fit_the_remaining_budget() -> None:
    limited = ProviderError(
        "slow down",
        code="provider_rate_limited",
        retryable=True,
        status_code=429,
        retry_after_seconds=45,
    )
    clock = ManualClock()
    waited = await _run([limited], clock=clock, deadline=100)

    assert waited.result == "ok"
    assert waited.delays == [30.0]

    clock = ManualClock()
    stopped = await _run([limited], clock=clock, deadline=5)
    assert stopped.error is not None
    assert stopped.error.code == "provider_rate_limited"
    assert stopped.delays == []
    assert clock.now == 0.0


@pytest.mark.asyncio
async def test_a_retry_stops_when_the_operation_budget_is_exhausted() -> None:
    outcome = await _run(
        [_timeout(), _timeout(), _timeout()],
        limits=BudgetLimits(max_search_queries=2),
    )

    assert outcome.error is not None
    assert outcome.error.code == "budget_exhausted"
    assert outcome.ledger.attempted["search"] == 2


@pytest.mark.asyncio
async def test_with_timeout_cancels_a_slow_operation() -> None:
    async def slow() -> str:
        await asyncio.sleep(5)
        return "late"

    with pytest.raises(ProviderError) as captured:
        await with_timeout(slow(), 0.05)

    assert captured.value.code == "provider_timeout"
    assert captured.value.retryable is True


@pytest.mark.asyncio
async def test_unexpected_exceptions_settle_the_started_attempt_once() -> None:
    ledger = BudgetLedger()
    calls = 0

    async def operation(_attempt: int) -> str:
        nonlocal calls
        calls += 1
        message = "provider bug"
        raise RuntimeError(message)

    with pytest.raises(RuntimeError, match="provider bug"):
        await call_with_retry(
            operation,
            policy=_policy(),
            budget=ledger,
            budget_operation="search",
            clock=ManualClock(),
            sleep=_unused_sleep,
            jitter=lambda: 0.0,
            deadline=None,
        )

    assert calls == 1
    assert ledger.reserved["search"] == 0
    assert ledger.attempted["search"] == 1
    assert ledger.failed["search"] == 1
    assert ledger.succeeded["search"] == 0


@pytest.mark.asyncio
async def test_cancellation_settles_the_started_attempt_and_does_not_retry() -> None:
    ledger = BudgetLedger()
    calls = 0

    async def operation(_attempt: int) -> str:
        nonlocal calls
        calls += 1
        raise asyncio.CancelledError

    with pytest.raises(asyncio.CancelledError):
        await call_with_retry(
            operation,
            policy=_policy(),
            budget=ledger,
            budget_operation="search",
            clock=ManualClock(),
            sleep=_unused_sleep,
            jitter=lambda: 0.0,
            deadline=None,
        )

    assert calls == 1
    assert ledger.reserved["search"] == 0
    assert ledger.attempted["search"] == 1
    assert ledger.failed["search"] == 1
    assert ledger.succeeded["search"] == 0


@pytest.mark.asyncio
async def test_cancelling_the_task_after_start_is_not_retried_or_refunded() -> None:
    ledger = BudgetLedger()
    started = asyncio.Event()

    async def operation(_attempt: int) -> str:
        started.set()
        await asyncio.Event().wait()
        return "late"

    task = asyncio.create_task(
        call_with_retry(
            operation,
            policy=_policy(),
            budget=ledger,
            budget_operation="fetch",
            clock=ManualClock(),
            sleep=_unused_sleep,
            jitter=lambda: 0.0,
            deadline=None,
        )
    )
    await started.wait()
    task.cancel()

    with pytest.raises(asyncio.CancelledError):
        await task

    assert ledger.reserved["fetch"] == 0
    assert ledger.attempted["fetch"] == 1
    assert ledger.failed["fetch"] == 1
    assert ledger.succeeded["fetch"] == 0


@pytest.mark.asyncio
async def test_cancellation_during_backoff_does_not_start_another_attempt() -> None:
    ledger = BudgetLedger()
    calls = 0

    async def operation(_attempt: int) -> str:
        nonlocal calls
        calls += 1
        raise _timeout()

    async def sleep(_seconds: float) -> None:
        raise asyncio.CancelledError

    with pytest.raises(asyncio.CancelledError):
        await call_with_retry(
            operation,
            policy=_policy(),
            budget=ledger,
            budget_operation="search",
            clock=ManualClock(),
            sleep=sleep,
            jitter=lambda: 0.0,
            deadline=100,
        )

    assert calls == 1
    assert ledger.attempted["search"] == 1
    assert ledger.failed["search"] == 1


@pytest.mark.asyncio
async def test_a_passed_deadline_does_not_start_an_attempt() -> None:
    ledger = BudgetLedger()
    calls = 0

    async def operation(_attempt: int) -> str:
        nonlocal calls
        calls += 1
        return "late"

    with pytest.raises(ProviderError) as captured:
        await call_with_retry(
            operation,
            policy=_policy(),
            budget=ledger,
            budget_operation="search",
            clock=ManualClock(),
            sleep=_unused_sleep,
            jitter=lambda: 0.0,
            deadline=0,
        )

    assert captured.value.code == "budget_exhausted"
    assert calls == 0
    assert ledger.attempted["search"] == 0
    assert ledger.reserved["search"] == 0


async def _unused_sleep(_seconds: float) -> None:
    message = "sleep was not expected"
    raise AssertionError(message)
