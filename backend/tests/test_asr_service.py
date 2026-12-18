from pathlib import Path
from types import SimpleNamespace

from qc.services.asr import AsrTaskService


class FakeJobs:
    def __init__(self, cancelled: bool = False) -> None:
        self.cancel_event = SimpleNamespace(is_set=lambda: cancelled)
        self.result = self.error = None
        self.cancelled = False

    def start(self, _job_id): pass
    def get_cancel_event(self, _job_id): return self.cancel_event
    def update_step(self, *_args, **_kwargs): pass
    def complete(self, _job_id, result): self.result = result
    def fail(self, _job_id, error): self.error = error
    def cancel(self, _job_id): self.cancelled = True


def make_service(jobs: FakeJobs, settings_configured: bool = False, proofread=None, boundary_analyzer=None) -> AsrTaskService:
    settings = SimpleNamespace(
        load_deepseek=lambda: SimpleNamespace(configured=settings_configured),
        load_rewrite_rules=lambda: [],
    )
    return AsrTaskService(
        jobs=jobs, running_status="running", completed_status="completed", settings_store=settings,
        proofread_anchors=proofread or (lambda anchors, *_args, **_kwargs: (anchors, {"corrections": []}, [])),
        script_filter=lambda anchors, _script: (anchors, {"deleted_chars": 0, "replaced_chars": 0}),
        break_hints=lambda *_args: set(), logger=SimpleNamespace(warning=lambda *_args: None),
        boundary_analyzer=boundary_analyzer,
    )


def test_asr_service_publishes_result_and_cleans_inputs(monkeypatch, tmp_path: Path) -> None:
    import qc.asr as asr
    video, audio = tmp_path / "source.mp4", tmp_path / "source.wav"
    video.write_bytes(b"video"); audio.write_bytes(b"audio")
    monkeypatch.setattr(asr, "extract_audio", lambda _path: audio)
    monkeypatch.setattr(asr, "recognize", lambda *_args, **_kwargs: SimpleNamespace(text="测试", chunks=[{"text": "测试"}], language="zh"))
    monkeypatch.setattr(asr, "align", lambda *_args, **_kwargs: [{"char": "测"}])
    layout_call = {}
    def fake_layout(*_args, **kwargs):
        layout_call.update(kwargs)
        return [{"text": "测试"}]
    monkeypatch.setattr(asr, "layout_subtitles", fake_layout)
    monkeypatch.setattr(asr, "merge_short_subtitle_segments", lambda _chars, segments, **_kwargs: segments)
    monkeypatch.setattr(asr, "segments_to_srt", lambda _segments, **_kwargs: "1\n00:00:00,000 --> 00:00:01,000\n测试\n")
    jobs = FakeJobs()

    boundary_call = {}
    boundary_analysis = SimpleNamespace(summary=lambda: {
        "provider": "test", "model": "fake", "degraded": False,
        "error": "", "token_count": 1, "protected_span_count": 1,
    })
    def fake_boundary_analyzer(text):
        boundary_call["text"] = text
        return boundary_analysis

    make_service(jobs, boundary_analyzer=fake_boundary_analyzer).run("job", video, hotwords="林统领 星铁矿")

    assert jobs.error is None
    assert jobs.result["asr"]["language"] == "zh"
    assert jobs.result["summary"]["segment_count"] == 1
    assert jobs.result["summary"]["protected_terms"] == 2
    assert layout_call["protected_terms"] == ["林统领", "星铁矿"]
    assert layout_call["boundary_analysis"] is boundary_analysis
    assert boundary_call["text"] == "测"
    assert jobs.result["summary"]["word_boundary"]["model"] == "fake"
    # 视频现在保留供预览/重试使用，只有音频临时文件被清理
    assert video.exists() and not audio.exists()


def test_asr_service_cancels_before_extracting_audio(tmp_path: Path) -> None:
    video = tmp_path / "source.mp4"
    video.write_bytes(b"video")
    jobs = FakeJobs(cancelled=True)

    make_service(jobs).run("job", video)

    assert jobs.cancelled is True
    assert jobs.error is None
    # 取消时视频也不删除，由调用方决定生命周期
    assert video.exists()


def test_direct_asr_uses_english_for_both_models_and_preserves_text(monkeypatch, tmp_path: Path):
    import qc.asr as asr

    video, audio = tmp_path / "source.mp4", tmp_path / "source.wav"
    audio.touch()
    monkeypatch.setattr(asr, "extract_audio", lambda _path: audio)
    monkeypatch.setattr(asr, "_speech_windows", lambda _path: [])
    monkeypatch.setattr(asr, "release_recognizer", lambda: None)
    monkeypatch.setattr(asr, "release_aligner", lambda: None)
    calls = []

    def transcribe(**kwargs):
        calls.append(kwargs["language"])
        return [{"language": "English", "text": "It's ready!"}]

    def align(**kwargs):
        calls.append(kwargs["language"])
        assert kwargs["text"] == "It's ready!"
        return [{"items": [
            {"text": "It's", "start": 0.1, "end": 0.4},
            {"text": "ready", "start": 0.5, "end": 0.9},
        ]}]

    monkeypatch.setattr(asr, "_load_recognizer", lambda: SimpleNamespace(transcribe=transcribe))
    monkeypatch.setattr(asr, "_load_aligner", lambda: SimpleNamespace(align=align))
    jobs = FakeJobs()
    make_service(jobs).run("job", video, max_chars=30, language="English")

    assert jobs.error is None
    assert calls == [["English"], "English"]
    assert jobs.result["asr"]["requested_language"] == "English"
    assert "It's ready!" in jobs.result["corrected_srt"]
    assert not audio.exists()


def test_asr_service_falls_back_when_ai_proofreading_fails(monkeypatch, tmp_path: Path) -> None:
    import qc.asr as asr
    video, audio = tmp_path / "source.mp4", tmp_path / "source.wav"
    video.write_bytes(b"video"); audio.write_bytes(b"audio")
    monkeypatch.setattr(asr, "extract_audio", lambda _path: audio)
    monkeypatch.setattr(asr, "recognize", lambda *_args, **_kwargs: SimpleNamespace(text="原文", chunks=[{"text": "原文"}], language="zh"))
    monkeypatch.setattr(asr, "align", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(asr, "layout_subtitles", lambda *_args, **_kwargs: [{"text": "原文"}])
    monkeypatch.setattr(asr, "merge_short_subtitle_segments", lambda _chars, segments, **_kwargs: segments)
    monkeypatch.setattr(asr, "segments_to_srt", lambda _segments, **_kwargs: "1\n00:00:00,000 --> 00:00:01,000\n原文\n")
    jobs = FakeJobs()

    make_service(jobs, settings_configured=True, proofread=lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("provider down"))).run("job", video, use_ai=True, script_text="剧本")

    assert jobs.error is None
    assert jobs.result["summary"]["ai_resolution_fallback"] is True
    assert jobs.result["ai_resolution_error"] == "provider down"
