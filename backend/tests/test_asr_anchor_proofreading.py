from __future__ import annotations


def test_anchor_proofreading_keeps_each_vad_window_independently_alignable(monkeypatch):
    from main import _proofread_recognition_anchors

    captured = {}

    class Service:
        def proofread(self, **kwargs):
            captured.update(kwargs)
            return {
                "status": "success",
                "subtitles": [
                    {"source_subtitle_index": 1, "text": "苏棠来了"},
                    {"source_subtitle_index": 2, "text": "霍大山别怕"},
                ],
                "corrections": [{"subtitle_index": 1}],
            }

    monkeypatch.setattr("qc.agents.integration.get_service", lambda: Service())
    anchors = [
        {"text": "苏唐来了", "start_ms": 100, "end_ms": 900},
        {"text": "霍大山别怕", "start_ms": 1_000, "end_ms": 1_900},
    ]

    corrected, result, fallback = _proofread_recognition_anchors(
        anchors,
        "人物：苏棠、霍大山\n苏棠：我来了。",
        rewrite_rules=[],
    )

    assert [item["text"] for item in corrected] == ["苏棠来了", "霍大山别怕"]
    assert fallback == []
    assert captured["max_chars"] == 10_000
    assert captured["hotwords"] == ["霍大山", "苏棠"]
    assert "1\n00:00:00,100 --> 00:00:00,900" in captured["srt_text"]
    assert result["status"] == "success"


def test_anchor_proofreading_falls_back_only_for_duplicate_source_cues(monkeypatch):
    from main import _proofread_recognition_anchors

    class Service:
        def proofread(self, **kwargs):
            return {
                "status": "partial",
                "subtitles": [
                    {"source_subtitle_index": 1, "text": "错误拆分一"},
                    {"source_subtitle_index": 1, "text": "错误拆分二"},
                    {"source_subtitle_index": 2, "text": "安全修正"},
                ],
            }

    monkeypatch.setattr("qc.agents.integration.get_service", lambda: Service())
    anchors = [
        {"text": "原始一", "start_ms": 0, "end_ms": 500},
        {"text": "原始二", "start_ms": 500, "end_ms": 1_000},
    ]

    corrected, _, fallback = _proofread_recognition_anchors(anchors, "人物：甲、乙", rewrite_rules=[])

    assert [item["text"] for item in corrected] == ["原始一", "安全修正"]
    assert fallback == [1]


def test_anchor_proofreading_rejects_large_script_rewrites(monkeypatch):
    from main import _proofread_recognition_anchors

    class Service:
        def proofread(self, **kwargs):
            return {
                "status": "success",
                "subtitles": [{"source_subtitle_index": 1, "text": "删短了"}],
            }

    monkeypatch.setattr("qc.agents.integration.get_service", lambda: Service())
    anchors = [{"text": "这是一个不能被大段删改的完整语音片段", "start_ms": 0, "end_ms": 2_000}]

    corrected, _, fallback = _proofread_recognition_anchors(anchors, "人物：甲", rewrite_rules=[])

    assert corrected[0]["text"] == anchors[0]["text"]
    assert fallback == [1]


def test_script_consistency_filter_removes_only_small_unscripted_insertions():
    from main import _script_consistency_filter

    anchors = [
        {"text": "甲说嗯你好", "start_ms": 0, "end_ms": 900},
        {"text": "乙说这是怎么回事", "start_ms": 1_000, "end_ms": 1_900},
    ]
    script = "甲：甲说你好\n乙：乙说"

    filtered, summary = _script_consistency_filter(anchors, script)

    assert [item["text"] for item in filtered] == ["甲说你好", "乙说"]
    assert summary == {"deleted_chars": 7, "replaced_chars": 0}


def test_script_consistency_filter_corrects_short_homophone_without_deleting_lines():
    from main import _script_consistency_filter

    anchors = [{"text": "这是品质", "start_ms": 0, "end_ms": 900}]
    filtered, summary = _script_consistency_filter(anchors, "甲：这是品峙")

    assert filtered[0]["text"] == "这是品峙"
    assert summary == {"deleted_chars": 0, "replaced_chars": 1}


def test_script_punctuation_break_hints_keep_only_contiguous_text_matches():
    from main import _script_punctuation_break_hints

    anchors = [{"text": "你好我是王小明今天回家", "start_ms": 0, "end_ms": 1_000}]
    assert _script_punctuation_break_hints(anchors, "甲：你好，我是王小明。今天回家。") == {2, 7}


def test_asr_protected_terms_merge_explicit_terms_and_script_speakers():
    from main import _asr_protected_terms

    terms = _asr_protected_terms(
        "人物：林统领、月绫\n林统领：去查看星铁矿和攻城锤。",
        "星铁矿 攻城锤",
        use_ai=True,
    )

    assert terms == ["星铁矿", "攻城锤", "林统领", "月绫"]
