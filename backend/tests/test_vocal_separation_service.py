import asyncio
from pathlib import Path
from types import SimpleNamespace

from qc.services.vocal_separation import VocalSeparationTaskService


class FakeJobs:
    def __init__(self, cancelled=False):
        self.cancel_event = SimpleNamespace(is_set=lambda: cancelled)
        self.result = self.error = None
        self.cancelled = False
        self.steps = []

    def start(self, _job_id): pass
    def get_cancel_event(self, _job_id): return self.cancel_event
    def update_step(self, _job_id, step, **values): self.steps.append((step, values))
    def complete(self, _job_id, result): self.result = result
    def fail(self, _job_id, error): self.error = error
    def cancel(self, _job_id): self.cancelled = True


class InlineRunner:
    async def run(self, _job_id, operation): return await operation()


def test_vocal_separation_service_publishes_result_and_cleans_inputs(monkeypatch, tmp_path: Path) -> None:
    import qc.asr as asr
    import qc.vocal_separator as vocal_separator
    video, audio = tmp_path / "source.mp4", tmp_path / "source.wav"
    video.write_bytes(b"video")
    audio.write_bytes(b"audio")
    monkeypatch.setattr(asr, "extract_audio", lambda _path: audio)
    separator = SimpleNamespace(
        load_model=lambda _model: None,
        separate=lambda **kwargs: SimpleNamespace(error=None, vocals="vocals.wav", no_vocals="music.wav", drums=None, bass=None, other=None),
    )
    monkeypatch.setattr(vocal_separator, "get_separator", lambda: separator)
    jobs = FakeJobs()
    service = VocalSeparationTaskService(jobs=jobs, running_status="running", completed_status="completed", runner=InlineRunner())

    asyncio.run(service.run("job", video, "vocals", "htdemucs"))

    assert jobs.error is None
    assert jobs.result["files"]["vocals"] == "vocals.wav"
    assert not video.exists() and not audio.exists()


def test_vocal_separation_service_cancels_before_audio_extraction(tmp_path: Path) -> None:
    video = tmp_path / "source.mp4"
    video.write_bytes(b"video")
    jobs = FakeJobs(cancelled=True)
    service = VocalSeparationTaskService(jobs=jobs, running_status="running", completed_status="completed", runner=InlineRunner())

    asyncio.run(service.run("job", video, "vocals", "htdemucs"))

    assert jobs.cancelled is True
    assert jobs.error is None
    assert not video.exists()
