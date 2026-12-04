"""In-process per-run budget ledger.

Search uses max_search_queries. LLM calls use max_llm_calls. Fetch calls use
max_pages_per_company times max_discovered_companies. Procurement calls use
max_search_queries because the architecture table has no separate procurement cap.
Settings may lower a limit and cannot raise it. This ledger does not estimate dollars.
"""

from __future__ import annotations

import asyncio
from typing import Literal

from pydantic import BaseModel, ConfigDict, model_validator

from app.providers.errors import ProviderError

Operation = Literal["search", "fetch", "procurement", "llm"]
_OPERATIONS: tuple[Operation, ...] = ("search", "fetch", "procurement", "llm")
_CEILINGS: dict[str, int] = {
    "max_iterations": 3,
    "target_qualified": 10,
    "max_discovered_companies": 25,
    "max_search_queries": 12,
    "max_results_per_query": 5,
    "max_pages_per_company": 4,
    "max_page_bytes": 1_000_000,
    "max_llm_calls": 40,
    "max_runtime_seconds": 600,
    "fetch_concurrency": 4,
    "llm_concurrency": 2,
    "http_connect_timeout_seconds": 5,
    "http_read_timeout_seconds": 20,
    "max_redirects": 3,
    "max_attempts": 3,
    "llm_timeout_seconds": 60,
}


class BudgetLimits(BaseModel):
    """Copy of the architecture budget table."""

    model_config = ConfigDict(extra="forbid")

    max_iterations: int = 3
    target_qualified: int = 10
    max_discovered_companies: int = 25
    max_search_queries: int = 12
    max_results_per_query: int = 5
    max_pages_per_company: int = 4
    max_page_bytes: int = 1_000_000
    max_llm_calls: int = 40
    max_runtime_seconds: int = 600
    fetch_concurrency: int = 4
    llm_concurrency: int = 2
    http_connect_timeout_seconds: int = 5
    http_read_timeout_seconds: int = 20
    max_redirects: int = 3
    max_attempts: int = 3
    llm_timeout_seconds: int = 60

    @model_validator(mode="after")
    def within_ceilings(self) -> BudgetLimits:
        for name, ceiling in _CEILINGS.items():
            value = int(getattr(self, name))
            if value < 0 or value > ceiling:
                message = f"{name} cannot exceed {ceiling}"
                raise ValueError(message)
        return self

    def operation_limit(self, operation: str) -> int:
        """Return the call ceiling for one operation."""
        if operation == "search":
            return self.max_search_queries
        if operation == "llm":
            return self.max_llm_calls
        if operation == "fetch":
            return self.max_pages_per_company * self.max_discovered_companies
        if operation == "procurement":
            return self.max_search_queries
        message = "unknown budget operation"
        raise ValueError(message)


class Reservation:
    """A held budget unit that has not yet become an attempt."""

    def __init__(self, operation: Operation) -> None:
        self.operation = operation
        self.state = "reserved"


class BudgetLedger:
    """Count reserved, attempted, successful, and failed provider operations."""

    def __init__(self, limits: BudgetLimits | None = None) -> None:
        self.limits = limits or BudgetLimits()
        self._lock = asyncio.Lock()
        self.reserved = _zeros()
        self.attempted = _zeros()
        self.succeeded = _zeros()
        self.failed = _zeros()

    async def reserve(self, operation: str) -> Reservation:
        """Hold one unit. Concurrent callers cannot pass the ceiling."""
        kind = _operation(operation)
        async with self._lock:
            limit = self.limits.operation_limit(kind)
            if self.reserved[kind] + self.attempted[kind] >= limit:
                message = f"{kind} budget exhausted"
                raise ProviderError(message, code="budget_exhausted")
            self.reserved[kind] += 1
            return Reservation(kind)

    async def start(self, reservation: Reservation) -> None:
        """Convert a reservation into an attempt. Attempts are not refunded."""
        async with self._lock:
            if reservation.state != "reserved":
                message = "reservation is not open"
                raise RuntimeError(message)
            self.reserved[reservation.operation] -= 1
            self.attempted[reservation.operation] += 1
            reservation.state = "started"

    async def release(self, reservation: Reservation) -> None:
        """Drop a reservation that never started. This is not an attempt."""
        async with self._lock:
            if reservation.state != "reserved":
                return
            self.reserved[reservation.operation] -= 1
            reservation.state = "released"

    async def succeed(self, operation: str) -> None:
        """Record a completed attempt. This does not consume another unit."""
        kind = _operation(operation)
        async with self._lock:
            self.succeeded[kind] += 1

    async def fail(self, operation: str) -> None:
        """Record a failed attempt. The attempt remains consumed."""
        kind = _operation(operation)
        async with self._lock:
            self.failed[kind] += 1


def _zeros() -> dict[str, int]:
    return {name: 0 for name in _OPERATIONS}


def _operation(operation: str) -> Operation:
    if operation == "search":
        return "search"
    if operation == "fetch":
        return "fetch"
    if operation == "procurement":
        return "procurement"
    if operation == "llm":
        return "llm"
    message = "unknown budget operation"
    raise ProviderError(message, code="validation_error")
