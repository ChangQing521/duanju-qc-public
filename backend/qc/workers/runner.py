"""Reusable concurrency boundary for long-running jobs."""
from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import TypeVar


Result = TypeVar("Result")


class TaskRunner:
    """Run work under a semaphore and keep the visible queue in sync."""

    def __init__(self, semaphore: asyncio.Semaphore, queued_ids: set[str] | None = None) -> None:
        self._semaphore = semaphore
        self._queued_ids = queued_ids

    async def run(self, job_id: str, operation: Callable[[], Awaitable[Result]]) -> Result:
        await self._semaphore.acquire()
        try:
            if self._queued_ids is not None:
                self._queued_ids.discard(job_id)
            return await operation()
        finally:
            self._semaphore.release()

    async def run_sync(self, job_id: str, operation: Callable[[], Result]) -> Result:
        return await self.run(job_id, lambda: asyncio.get_running_loop().run_in_executor(None, operation))
