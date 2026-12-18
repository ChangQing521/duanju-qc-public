"""Async dispatch boundary for ASR work."""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from qc.asr_languages import DEFAULT_ASR_LANGUAGE
from .runner import TaskRunner


class AsrWorker:
    def __init__(self, semaphore, queued_ids: set[str], run_sync: Callable[..., None]) -> None:
        self._runner = TaskRunner(semaphore, queued_ids)
        self._run_sync = run_sync

    async def run(self, job_id: str, video_path: Path, use_ai: bool, script_text: str, hotwords: str, max_chars: int, language: str = DEFAULT_ASR_LANGUAGE) -> None:
        await self._runner.run_sync(
            job_id,
            lambda: self._run_sync(
                job_id, video_path, use_ai, script_text, hotwords=hotwords, max_chars=max_chars,
                language=language,
            ),
        )
