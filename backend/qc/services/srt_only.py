"""SRT-only quality-control task orchestration."""
from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from qc.jobs import CancelledJobError, JobStoreProtocol
from qc.subtitle import sanitize_srt_output


class SrtOnlyJobService:
    def __init__(
        self,
        *,
        jobs: JobStoreProtocol,
        completed_status: str,
        subtitle_step: Callable[..., dict[str, object]],
        ai_subtitle_step: Callable[..., dict[str, object]],
        wait_with_cancel: Callable[..., tuple[set[object], set[object]]],
    ) -> None:
        self._jobs = jobs
        self._completed_status = completed_status
        self._subtitle_step = subtitle_step
        self._ai_subtitle_step = ai_subtitle_step
        self._wait_with_cancel = wait_with_cancel

    def run(self, job_id: str, srt_text: str, script_text: str = "", use_ai: bool = False, *, max_chars: int = 9, hotwords: list[str] | None = None) -> None:
        self._jobs.start(job_id)
        cancel_event = self._jobs.get_cancel_event(job_id)
        result: dict[str, object] = {"summary": {}, "subtitle_length_violations": [], "corrected_srt": "", "subtitle_qc": None}
        try:
            with ThreadPoolExecutor(max_workers=2) as executor:
                futures = {executor.submit(self._subtitle_step, job_id, srt_text, max_chars): "subtitle"}
                if use_ai and script_text:
                    futures[executor.submit(self._ai_subtitle_step, job_id, srt_text, script_text, hotwords, max_chars=max_chars)] = "ai_subtitle"
                if cancel_event.is_set():
                    raise CancelledJobError()
                pending = set(futures)
                while pending:
                    if cancel_event.is_set():
                        raise CancelledJobError()
                    done, pending = self._wait_with_cancel(pending, cancel_event, timeout=0.5)
                    for future in done:
                        result.update(future.result())
            if cancel_event.is_set() or self._jobs.is_cancelled(job_id):
                raise CancelledJobError()
            corrected_srt = result.get("corrected_srt")
            if isinstance(corrected_srt, str):
                result["corrected_srt"] = sanitize_srt_output(corrected_srt)
            subtitle_qc = result.get("subtitle_qc") or {}
            diagnostics = subtitle_qc.get("diagnostics") or {}
            result["summary"] = {
                "subtitle_length_violations": len(result["subtitle_length_violations"]),
                "subtitle_count": result.get("subtitle_count", 0),
                "subtitle_qc_corrections": len(subtitle_qc.get("corrections") or []),
                "subtitle_qc_status": subtitle_qc.get("status"),
                "subtitle_qc_needs_review": len(diagnostics.get("needs_review") or []),
            }
            result.pop("subtitle_count", None)
            self._jobs.complete(job_id, result)
        except CancelledJobError:
            self._jobs.cancel(job_id)
        except Exception as exc:
            self._jobs.fail(job_id, str(exc))
