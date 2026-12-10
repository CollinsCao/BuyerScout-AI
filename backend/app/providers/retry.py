"""Bounded retries. Permanent statuses and policy errors are not retried.

Each attempt reserves one budget unit. A started attempt is settled exactly
once, including cancellation and unexpected exceptions, and is not refunded.
Cancellation is not turned into another try. When Retry-After is present, the
wait is capped at 30 seconds and is skipped when it does not fit the remaining
deadline. A deadline that has already passed does not start an attempt.
`with_timeout` is the per-request limit and is separate from that deadline.
The offline default jitter is supplied by the caller; tests pass a zero jitter
and a fake sleep.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Protocol

from app.providers.budget import BudgetLedger
from app.providers.errors import ProviderError
from app.providers.policy import RequestPolicy

_PERMANENT_STATUS = {400, 401, 403, 404}
_NO_RETRY = {
    "fetch_blocked",
    "budget_exhausted",
    "validation_error",
    "llm_schema_invalid",
    "live_providers_disabled",
}
_RETRYABLE = {"provider_timeout", "provider_rate_limited", "provider_upstream"}
_BACKOFF_SECONDS = 0.1


class Clock(Protocol):
    """Monotonic clock used to decide whether a retry still fits the deadline."""

    def monotonic(self) -> float:
        """Return seconds from an arbitrary start."""


class SystemClock:
    """Process monotonic clock."""

    def monotonic(self) -> float:
        return time.monotonic()


async def call_with_retry[T](
    operation: Callable[[int], Awaitable[T]],
    *,
    policy: RequestPolicy,
    budget: BudgetLedger,
    budget_operation: str,
    clock: Clock,
    sleep: Callable[[float], Awaitable[None]],
    jitter: Callable[[], float],
    deadline: float | None,
    attempt_limit: int | None = None,
) -> T:
    """Run an operation until it succeeds, the budget ends, or retries stop.

    `attempt_limit` can be lower than the policy maximum. It cannot raise it.
    A started attempt is still not refunded.
    """
    last_error: ProviderError | None = None
    ceiling = policy.max_attempts
    if attempt_limit is not None:
        ceiling = max(1, min(attempt_limit, policy.max_attempts))
    for attempt in range(1, ceiling + 1):
        if deadline is not None and clock.monotonic() >= deadline:
            message = "run deadline exceeded"
            raise ProviderError(message, code="budget_exhausted")
        reservation = await budget.reserve(budget_operation)
        try:
            await budget.start(reservation)
        except BaseException:
            # start() did not finish, so this hold is not an attempt.
            await asyncio.shield(budget.release(reservation))
            raise
        try:
            result = await operation(attempt)
        except ProviderError as exc:
            await _settle_failure(budget, budget_operation)
            last_error = exc
            if not _should_retry(exc, attempt, policy, limit=ceiling):
                raise
            delay = _retry_delay(exc, attempt, policy, clock, deadline, jitter)
            if delay is None:
                raise
            await sleep(delay)
            continue
        except BaseException:
            await _settle_failure(budget, budget_operation)
            raise
        await _settle_success(budget, budget_operation)
        return result
    if last_error is None:
        message = "provider failed"
        raise ProviderError(message, code="provider_upstream")
    raise last_error


async def with_timeout[T](awaitable: Awaitable[T], timeout: float) -> T:
    """Stop an operation that outlives its timeout."""
    if timeout <= 0:
        message = "timeout must be greater than zero"
        raise ProviderError(message, code="provider_timeout")
    try:
        return await asyncio.wait_for(awaitable, timeout)
    except TimeoutError as exc:
        message = "provider timed out"
        raise ProviderError(message, code="provider_timeout", retryable=True) from exc


async def _settle_failure(budget: BudgetLedger, operation: str) -> None:
    """Record one failed attempt even if the surrounding task is cancelling."""
    await asyncio.shield(budget.fail(operation))


async def _settle_success(budget: BudgetLedger, operation: str) -> None:
    """Record one successful attempt even if the surrounding task is cancelling."""
    await asyncio.shield(budget.succeed(operation))


def _should_retry(
    exc: ProviderError,
    attempt: int,
    policy: RequestPolicy,
    *,
    limit: int | None = None,
) -> bool:
    ceiling = policy.max_attempts if limit is None else min(policy.max_attempts, limit)
    if attempt >= ceiling:
        return False
    if exc.status_code in _PERMANENT_STATUS:
        return False
    if exc.code in _NO_RETRY or not exc.retryable:
        return False
    return exc.code in _RETRYABLE


def _retry_delay(
    exc: ProviderError,
    attempt: int,
    policy: RequestPolicy,
    clock: Clock,
    deadline: float | None,
    jitter: Callable[[], float],
) -> float | None:
    if exc.retry_after_seconds is not None:
        delay = min(exc.retry_after_seconds, policy.max_retry_after_seconds)
    else:
        backoff = _BACKOFF_SECONDS * (2 ** (attempt - 1))
        delay = min(backoff, policy.max_retry_after_seconds) + jitter()
    if delay < 0:
        return None
    if deadline is not None and delay > deadline - clock.monotonic():
        return None
    return delay
