"""Voice-cloning task orchestration and result publication."""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any


class VoiceCloneTaskService:
    def __init__(self, *, jobs: Any, running_status: object, output_root: Path, runner: Any) -> None:
        self._jobs = jobs
        self._running_status = running_status
        self._output_root = output_root
        self._runner = runner

    async def run(self, job_id: str, profile: dict[str, object], text: str, output_user: str) -> None:
        async def execute() -> None:
            self._jobs.start(job_id)
            target = self._output_root / output_user / f"{job_id}.wav"
            try:
                def progress(value: float, _message: str) -> None:
                    step = "加载模型" if value < 0.5 else "生成克隆语音" if value < 0.9 else "保存结果"
                    self._jobs.update_step(job_id, step, status=self._running_status, progress=min(0.99, value * 2 if step == "加载模型" else value), eta_seconds=None)
                from qc.voice_clone import synthesize
                await asyncio.to_thread(
                    synthesize,
                    text=text,
                    reference_audio=str(profile["reference_path"]),
                    reference_text=str(profile["reference_text"]),
                    output_path=target,
                    progress=progress,
                )
                self._jobs.complete(job_id, {"audio_path": str(target), "profile_id": profile["id"], "engine": "qwen3", "sample_format": "wav"})
            except Exception as exc:
                target.unlink(missing_ok=True)
                self._jobs.fail(job_id, str(exc))
        await self._runner.run(job_id, execute)
