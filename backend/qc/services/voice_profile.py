"""Background creation of a voice profile from a reference recording."""
from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import Any


class VoiceProfileTaskService:
    def __init__(self, *, jobs: Any, running_status: object, runner: Any) -> None:
        self._jobs = jobs
        self._running_status = running_status
        self._runner = runner

    async def run(self, job_id: str, profile: dict[str, object], reference_path: Path) -> None:
        async def execute() -> None:
            self._jobs.start(job_id)
            profile_created = False
            try:
                self._jobs.update_step(
                    job_id, "保存参考音频", status="completed", progress=1.0,
                )

                def progress(value: float, message: str) -> None:
                    self._jobs.update_step(
                        job_id,
                        "识别参考文本",
                        status=self._running_status,
                        progress=min(0.99, max(0.0, value)),
                        message=message,
                    )

                self._jobs.update_step(
                    job_id, "识别参考文本", status=self._running_status, progress=0.0,
                )
                from qc.asr import recognize

                recognition = await asyncio.to_thread(recognize, reference_path, progress)
                reference_text = str(recognition.text or "").strip()
                if not reference_text:
                    raise RuntimeError("未能从参考音频识别出有效文本")
                self._jobs.update_step(
                    job_id, "识别参考文本", status="completed", progress=1.0,
                )

                current = self._jobs.get(job_id)
                if current is None or str(current.status) == "cancelled":
                    reference_path.unlink(missing_ok=True)
                    return

                self._jobs.update_step(
                    job_id, "创建音色档案", status=self._running_status, progress=0.0,
                )
                profile["reference_text"] = reference_text
                profile["updated_at"] = time.time()
                from qc import db as qc_db

                qc_db.create_voice_profile(profile)
                profile_created = True
                public_profile = {
                    key: value for key, value in profile.items() if key != "reference_path"
                }
                self._jobs.complete(job_id, {"profile": public_profile})
            except Exception as exc:
                if not profile_created:
                    reference_path.unlink(missing_ok=True)
                self._jobs.fail(job_id, str(exc))

        await self._runner.run(job_id, execute)
