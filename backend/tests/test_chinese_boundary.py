from qc.asr import layout_subtitles
from qc.chinese_boundary import analyze_chinese_boundaries


def _chars(text: str):
    return [
        {"char": char, "start_ms": index * 120, "end_ms": index * 120 + 100}
        for index, char in enumerate(text)
    ]


def test_model_words_become_hard_spans_for_nine_character_layout():
    text = "这种守城法子真的没有别的办法"
    tokens = ["这种", "守城", "法子", "真的", "没有", "别的", "办法"]
    analysis = analyze_chinese_boundaries(text, tokenizer=lambda _text: tokens)

    segments = layout_subtitles(
        _chars(text),
        max_chars=9,
        max_cps=99,
        boundary_analysis=analysis,
    )
    boundaries = {int(segment["char_end"]) for segment in segments[:-1]}

    assert analysis.degraded is False
    assert all(len(segment["text"]) <= 9 for segment in segments)
    for word in tokens:
        start = text.index(word)
        assert not any(start < boundary < start + len(word) for boundary in boundaries)


def test_hanlp_failure_is_reported_and_degrades_to_jieba(monkeypatch):
    import qc.chinese_boundary as boundary

    monkeypatch.setattr(
        boundary,
        "_load_hanlp_tokenizer",
        lambda: (_ for _ in ()).throw(RuntimeError("model unavailable")),
    )

    analysis = analyze_chinese_boundaries("还有别的办法")

    assert analysis.degraded is True
    assert analysis.provider == "jieba"
    assert "model unavailable" in analysis.error
    assert any(span.text == "办法" and span.hard for span in analysis.spans)


def test_environment_switch_provides_immediate_jieba_rollback(monkeypatch):
    import qc.chinese_boundary as boundary

    monkeypatch.setenv("QC_BOUNDARY_PROVIDER", "jieba")
    monkeypatch.setattr(
        boundary,
        "_load_hanlp_tokenizer",
        lambda: (_ for _ in ()).throw(AssertionError("HanLP must not load")),
    )

    analysis = analyze_chinese_boundaries("还有别的办法")

    assert analysis.degraded is True
    assert analysis.provider == "jieba"
    assert "disabled by QC_BOUNDARY_PROVIDER" in analysis.error


def test_tokens_must_map_exactly_back_to_aligned_text():
    analysis = analyze_chinese_boundaries(
        "没有办法",
        tokenizer=lambda _text: ["没有", "法子"],
    )

    assert analysis.degraded is True
    assert analysis.provider == "jieba"
    assert "cannot be mapped" in analysis.error
