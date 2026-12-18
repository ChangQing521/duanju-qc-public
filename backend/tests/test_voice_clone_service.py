import asyncio
from pathlib import Path

from qc.services.voice_clone import VoiceCloneTaskService


class FakeJobs:
    def __init__(self): self.result = None; self.error = None
    def start(self, _job): pass
    def update_step(self, *_args, **_kwargs): pass
    def complete(self, _job, result): self.result = result
    def fail(self, _job, error): self.error = error


class InlineRunner:
    async def run(self, _job_id, operation): return await operation()


def test_voice_clone_service_publishes_result(monkeypatch, tmp_path: Path) -> None:
    from qc import voice_clone
    def synthesize(**kwargs):
        target = Path(kwargs["output_path"]); target.parent.mkdir(parents=True, exist_ok=True); target.write_bytes(b"wav")
    monkeypatch.setattr(voice_clone, "synthesize", synthesize)
    jobs = FakeJobs()
    service = VoiceCloneTaskService(jobs=jobs, running_status="running", output_root=tmp_path, runner=InlineRunner())
    asyncio.run(service.run("job", {"id": "profile", "reference_path": "ref.wav", "reference_text": "参考文本"}, "这是一个足够长的测试文本", "alice"))
    assert jobs.error is None
    assert Path(jobs.result["audio_path"]).read_bytes() == b"wav"
    assert jobs.result["profile_id"] == "profile"


def test_voice_clone_resolves_its_dedicated_local_model_cache(monkeypatch, tmp_path: Path) -> None:
    from qc import voice_clone

    model_id = "Qwen/Qwen3-TTS-12Hz-0.6B-Base"
    snapshot_id = "local-snapshot"
    repository = tmp_path / "huggingface" / "hub" / "models--Qwen--Qwen3-TTS-12Hz-0.6B-Base"
    snapshot = repository / "snapshots" / snapshot_id
    snapshot.mkdir(parents=True)
    (snapshot / "config.json").write_text("{}", encoding="utf-8")
    (repository / "refs").mkdir()
    (repository / "refs" / "main").write_text(snapshot_id, encoding="utf-8")

    monkeypatch.setattr(voice_clone, "MODEL_CACHE_DIR", tmp_path)
    monkeypatch.setattr(voice_clone, "MODEL_ID", model_id)

    assert voice_clone._model_source() == str(snapshot)


def test_voice_clone_uses_sdpa_without_flash_attention(monkeypatch) -> None:
    from qc import voice_clone

    monkeypatch.delenv("QC_TTS_ATTENTION", raising=False)
    assert voice_clone._attention_implementation() == "sdpa"


def test_voice_clone_clamps_out_of_range_samples() -> None:
    import numpy as np

    from qc.voice_clone import _safe_waveform

    samples = _safe_waveform(np.array([-1.005, 0.0, 1.02], dtype=np.float32))
    assert float(np.max(np.abs(samples))) <= 0.9991
