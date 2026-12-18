import asyncio

import pytest

from qc.workers.runner import TaskRunner


def test_task_runner_clears_queue_only_when_work_starts() -> None:
    async def scenario() -> None:
        semaphore = asyncio.Semaphore(0)
        queued = {"job-1"}
        runner = TaskRunner(semaphore, queued)
        task = asyncio.create_task(runner.run("job-1", lambda: asyncio.sleep(0)))
        await asyncio.sleep(0)
        assert queued == {"job-1"}
        semaphore.release()
        await task
        assert queued == set()

    asyncio.run(scenario())


def test_task_runner_releases_slot_after_cancellation() -> None:
    async def scenario() -> None:
        semaphore = asyncio.Semaphore(1)
        runner = TaskRunner(semaphore)

        async def cancel() -> None:
            raise asyncio.CancelledError()

        with pytest.raises(asyncio.CancelledError):
            await runner.run("job-1", cancel)
        assert not semaphore.locked()

    asyncio.run(scenario())
