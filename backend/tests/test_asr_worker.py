import asyncio
from pathlib import Path

import pytest

from qc.workers.asr import AsrWorker


def test_asr_worker_dispatches_sync_job_and_clears_queue(tmp_path: Path) -> None:
    calls: list[tuple[tuple[object, ...], dict[str, object]]] = []

    async def scenario() -> None:
        semaphore = asyncio.Semaphore(1)
        worker = AsrWorker(semaphore, {"job-1"}, lambda *args, **kwargs: calls.append((args, kwargs)))
        await worker.run("job-1", tmp_path / "input.mp4", True, "script", "names", 42, "English")
        assert not semaphore.locked()

    asyncio.run(scenario())
    assert calls == [
        (("job-1", tmp_path / "input.mp4", True, "script"), {"hotwords": "names", "max_chars": 42, "language": "English"})
    ]


def test_asr_worker_releases_slot_when_sync_job_fails(tmp_path: Path) -> None:
    def fail(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("worker failed")

    async def scenario() -> None:
        semaphore = asyncio.Semaphore(1)
        worker = AsrWorker(semaphore, {"job-1"}, fail)
        with pytest.raises(RuntimeError, match="worker failed"):
            await worker.run("job-1", tmp_path / "input.mp4", False, "", "", 10)
        assert not semaphore.locked()

    asyncio.run(scenario())
