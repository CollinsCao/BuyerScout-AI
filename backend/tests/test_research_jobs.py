"""The in-process task manager does not need PostgreSQL."""

from __future__ import annotations

import asyncio
from uuid import uuid4

import pytest

from app.api.jobs import ResearchJobs


@pytest.mark.asyncio
async def test_one_task_per_run_and_a_bounded_number_of_active_runs() -> None:
    jobs = ResearchJobs(max_active=1)
    started = asyncio.Event()
    release = asyncio.Event()

    async def block() -> None:
        started.set()
        await release.wait()

    first = uuid4()
    second = uuid4()
    assert await jobs.submit(first, block)
    await started.wait()
    assert jobs.active_count == 1
    assert await jobs.submit(first, block) is False
    assert await jobs.submit(second, block) is False
    release.set()
    await jobs.wait(first)
    assert jobs.active_count == 0
    assert await jobs.submit(second, block)
    await jobs.wait(second)


@pytest.mark.asyncio
async def test_shutdown_cancels_active_work_and_observes_the_task() -> None:
    jobs = ResearchJobs(max_active=1)
    started = asyncio.Event()

    async def block() -> None:
        started.set()
        await asyncio.Event().wait()

    run_id = uuid4()
    assert await jobs.submit(run_id, block)
    await started.wait()
    await jobs.shutdown()

    assert jobs.active_count == 0
    task = jobs.get(run_id)
    assert task is not None
    assert task.cancelled() or task.done()


@pytest.mark.asyncio
async def test_a_failed_task_is_retrieved() -> None:
    jobs = ResearchJobs(max_active=1)

    async def explode() -> None:
        message = "boom"
        raise RuntimeError(message)

    run_id = uuid4()
    assert await jobs.submit(run_id, explode)
    task = jobs.get(run_id)
    assert task is not None
    with pytest.raises(RuntimeError, match="boom"):
        await task
    assert task.done()
    assert isinstance(task.exception(), RuntimeError)
