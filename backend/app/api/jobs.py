"""In-process research tasks for one API process.

This is not a durable worker. A second process cannot see these tasks, and a
restart does not resume them. The set below keeps a strong reference to every
task so an exception is observed instead of being dropped.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from uuid import UUID

logger = logging.getLogger("buyerscout.jobs")


class ResearchJobs:
    """Own the tasks for the research runs created by this process."""

    def __init__(self, max_active: int) -> None:
        if max_active < 1:
            message = "max_active must be positive"
            raise ValueError(message)
        self.max_active = max_active
        self._tasks: dict[UUID, asyncio.Task[None]] = {}
        self._lock = asyncio.Lock()

    @property
    def active_count(self) -> int:
        """Return tasks that have not finished."""
        return sum(1 for task in self._tasks.values() if not task.done())

    def get(self, run_id: UUID) -> asyncio.Task[None] | None:
        """Return the task for a run, if this process started it."""
        return self._tasks.get(run_id)

    async def submit(self, run_id: UUID, work: Callable[[], Awaitable[None]]) -> bool:
        """Start one task. A second start for the same run is refused."""
        async with self._lock:
            existing = self._tasks.get(run_id)
            if existing is not None:
                return False
            if self.active_count >= self.max_active:
                return False
            task = asyncio.create_task(self._guard(run_id, work), name=f"research-{run_id}")
            self._tasks[run_id] = task
            task.add_done_callback(self._observe)
            return True

    async def shutdown(self) -> None:
        """Cancel active tasks and wait until each one has settled."""
        pending = [task for task in self._tasks.values() if not task.done()]
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)

    async def wait(self, run_id: UUID) -> None:
        """Wait until the run's task finishes. Cancellation of that task returns."""
        task = self._tasks.get(run_id)
        if task is None:
            return
        try:
            await task
        except asyncio.CancelledError:
            return

    async def _guard(self, run_id: UUID, work: Callable[[], Awaitable[None]]) -> None:
        try:
            await work()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.error(
                "research task failed",
                extra={"run_id": str(run_id), "error_type": "workflow_error"},
            )
            raise

    def _observe(self, task: asyncio.Task[None]) -> None:
        if task.cancelled():
            return
        try:
            task.exception()
        except asyncio.CancelledError:
            return
