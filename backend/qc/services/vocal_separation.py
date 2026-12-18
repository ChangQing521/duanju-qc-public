"""Vocal-separation task orchestration."""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from qc.jobs import CancelledJobError


class VocalSeparationTaskService:
    def __init__(self, *, jobs: Any, running_status: object, completed_status: object, runner: Any) -> None:
        self.jobs, self.running_status, self.completed_status, self.runner = jobs, running_status, completed_status, runner

    async def run(self, job_id: str, video_path: Path, mode: str, model: str) -> None:
        async def execute() -> None:
            from qc.asr import extract_audio
            self.jobs.start(job_id); cancel_event = self.jobs.get_cancel_event(job_id); audio_path = None
            try:
                self.jobs.update_step(job_id, "音频提取", status=self.running_status, progress=.1)
                if cancel_event.is_set(): raise CancelledJobError()
                audio_path = extract_audio(video_path)
                self.jobs.update_step(job_id, "音频提取", status=self.completed_status, progress=1, eta_seconds=0)
                self.jobs.update_step(job_id, "人声分离", status=self.running_status, progress=.1, eta_seconds=None)
                if cancel_event.is_set(): raise CancelledJobError()
                from qc.vocal_separator import get_separator
                separator = get_separator(); separator.load_model(model)
                def progress(value, _message):
                    if cancel_event.is_set(): raise CancelledJobError()
                    self.jobs.update_step(job_id, "人声分离", status=self.running_status, progress=.1 + value * .8)
                output_dir = video_path.parent / job_id; output_dir.mkdir(parents=True, exist_ok=True)
                result = await asyncio.to_thread(separator.separate, audio_path=audio_path, output_dir=str(output_dir), mode=mode, model_name=model, progress_callback=progress)
                if result.error: raise RuntimeError(result.error)
                self.jobs.update_step(job_id, "人声分离", status=self.completed_status, progress=1, eta_seconds=0)
                self.jobs.complete(job_id, {"summary": {"mode": mode, "model": model, "has_vocals": result.vocals is not None, "has_no_vocals": result.no_vocals is not None, "has_drums": result.drums is not None, "has_bass": result.bass is not None, "has_other": result.other is not None}, "files": {"vocals": result.vocals, "no_vocals": result.no_vocals, "drums": result.drums, "bass": result.bass, "other": result.other}})
            except CancelledJobError: self.jobs.cancel(job_id)
            except Exception as exc: self.jobs.fail(job_id, str(exc))
            finally:
                video_path.unlink(missing_ok=True)
                if audio_path: Path(audio_path).unlink(missing_ok=True)
        await self.runner.run(job_id, execute)
