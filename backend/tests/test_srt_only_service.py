import threading

from qc.jobs import CancelledJobError
from qc.services.srt_only import SrtOnlyJobService


class FakeJobs:
    def __init__(self, cancelled: bool = False) -> None:
        self.event = threading.Event()
        if cancelled:
            self.event.set()
        self.completed = None
        self.failed = None
        self.was_cancelled = False

    def start(self, _job_id: str) -> None: pass
    def get_cancel_event(self, _job_id: str) -> threading.Event: return self.event
    def is_cancelled(self, _job_id: str) -> bool: return self.was_cancelled
    def complete(self, _job_id: str, result: dict[str, object]) -> None: self.completed = result
    def fail(self, _job_id: str, error: str) -> None: self.failed = error
    def cancel(self, _job_id: str) -> None: self.was_cancelled = True


def wait_all(pending, _event, *, timeout):
    return pending, set()


def test_service_publishes_compatible_summary() -> None:
    jobs = FakeJobs()
    service = SrtOnlyJobService(
        jobs=jobs, completed_status="completed",
        subtitle_step=lambda *_args: {"subtitle_length_violations": [1], "subtitle_count": 2},
        ai_subtitle_step=lambda *_args, **_kwargs: {"subtitle_qc": {"corrections": [1], "status": "ok", "diagnostics": {"needs_review": [1]}}},
        wait_with_cancel=wait_all,
    )
    service.run("job", "srt", "script", True)
    assert jobs.failed is None
    assert jobs.completed["summary"] == {
        "subtitle_length_violations": 1, "subtitle_count": 2,
        "subtitle_qc_corrections": 1, "subtitle_qc_status": "ok", "subtitle_qc_needs_review": 1,
    }


def test_service_cancels_before_submitting_work() -> None:
    jobs = FakeJobs(cancelled=True)
    service = SrtOnlyJobService(
        jobs=jobs, completed_status="completed",
        subtitle_step=lambda *_args: {},
        ai_subtitle_step=lambda *_args, **_kwargs: {}, wait_with_cancel=wait_all,
    )
    service.run("job", "srt")
    assert jobs.was_cancelled
    assert jobs.completed is None
