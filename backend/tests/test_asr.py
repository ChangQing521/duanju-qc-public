import sys

import pytest

from qc.asr import SubtitleLayoutError, _flatten_alignment, _repair_alignment_tail, _rewrite_anchors, layout_subtitles, merge_short_subtitle_segments, segments_to_srt


def _chars(text: str, start: int = 1000, step: int = 150):
    return [{"char": char, "start_ms": start + step * index, "end_ms": start + step * index + 100} for index, char in enumerate(text)]


def test_layout_preserves_exact_aligned_bounds():
    chars = _chars("你好，欢迎回来。", 500)
    segments = layout_subtitles(chars, max_chars=4)
    assert "".join(item["text"] for item in segments) == "你好，欢迎回来。"
    assert segments[0]["start_ms"] == 500
    assert segments[-1]["end_ms"] == chars[-1]["end_ms"]


def test_layout_prefers_punctuation_boundary():
    segments = layout_subtitles(_chars("你先回去吧，我随后就到。"), max_chars=6)
    assert any(item["text"].endswith("，") for item in segments)



def test_layout_never_starts_with_punctuation():
    segments = layout_subtitles(_chars("甲乙丙丁，戊己庚辛。", step=80), max_chars=4, max_cps=99)
    assert all(item["text"][0] not in "，。！？；：" for item in segments)


def test_layout_prefers_semantic_phrase_boundary_when_speed_split_is_needed():
    chars = _chars("贵公子以后前途不可限量啊！", step=80)
    segments = layout_subtitles(chars, max_chars=9, max_cps=8)
    assert segments[0]["text"] == "贵公子以后"
    assert "不可限量" in "".join(item["text"] for item in segments[1:])


def test_layout_keeps_hard_pause_ahead_of_semantic_break():
    chars = _chars("贵公子以后前途不可限量啊！")
    chars[5]["start_ms"] += 700
    chars[5]["end_ms"] += 700
    segments = layout_subtitles(chars, max_chars=9, max_cps=99)

    assert segments[0]["text"] == "贵公子以后"
    assert segments[1]["start_ms"] == chars[5]["start_ms"]


def test_layout_never_splits_agent_terms_and_keeps_nine_char_hard_limit():
    text = "林统领有所不知这个世界的星铁矿都被大部落占领着"
    terms = ["林统领", "星铁矿", "大部落"]

    segments = layout_subtitles(_chars(text), max_chars=9, max_cps=99, protected_terms=terms)
    boundaries = {int(item["char_end"]) for item in segments[:-1]}

    assert all(len(item["text"]) <= 9 for item in segments)
    for term in terms:
        start = text.index(term)
        assert not any(start < boundary < start + len(term) for boundary in boundaries)


def test_layout_protects_common_compounds_without_tokenizer(monkeypatch):
    """Core dialogue words stay intact even when optional jieba is unavailable."""
    text = "这种守城法子真的没有别的办法"
    monkeypatch.setitem(sys.modules, "jieba", None)

    segments = layout_subtitles(_chars(text), max_chars=9, max_cps=99)
    boundaries = {int(item["char_end"]) for item in segments[:-1]}

    for term in ("法子", "办法"):
        start = text.index(term)
        assert not any(start < boundary < start + len(term) for boundary in boundaries)


def test_layout_protects_domain_compounds_from_the_manual_regression_sample():
    text = "连夜打造了一尊巨型攻城锤主防区弩机的关键部位防御工事"
    terms = ["攻城锤", "主防区", "关键部位", "防御工事"]

    segments = layout_subtitles(_chars(text), max_chars=9, max_cps=99, protected_terms=terms)
    rendered = "|".join(item["text"] for item in segments)

    assert all(len(item["text"]) <= 9 for item in segments)
    assert all(term in rendered.replace("|", "") for term in terms)
    assert not any(
        left.endswith(term[:split]) and right.startswith(term[split:])
        for left, right in zip(rendered.split("|"), rendered.split("|")[1:])
        for term in terms
        for split in range(1, len(term))
    )


def test_layout_fails_instead_of_silently_splitting_a_protected_term():
    with pytest.raises(SubtitleLayoutError, match="不拆词"):
        layout_subtitles(
            _chars("请启动超长术语名"),
            max_chars=4,
            max_cps=99,
            protected_terms=["超长术语名"],
        )


def test_short_layout_residue_is_rebalanced_into_two_readable_subtitles():
    chars = _chars("甲乙丙丁戊己庚辛壬子", step=120)
    raw = [
        {"text": "甲乙丙丁戊己庚辛壬", "start_ms": chars[0]["start_ms"], "end_ms": chars[8]["end_ms"], "char_start": 0, "char_end": 9},
        {"text": "子", "start_ms": chars[9]["start_ms"], "end_ms": chars[9]["end_ms"], "char_start": 9, "char_end": 10},
    ]
    repaired = merge_short_subtitle_segments(chars, raw, max_chars=9)

    assert [item["text"] for item in repaired] == ["甲乙丙丁戊", "己庚辛壬子"]


def test_short_layout_residue_prefers_a_script_break_when_available():
    chars = _chars("甲乙丙丁戊己庚辛壬子", step=120)
    raw = [
        {"text": "甲乙丙丁戊己庚辛壬", "start_ms": chars[0]["start_ms"], "end_ms": chars[8]["end_ms"], "char_start": 0, "char_end": 9},
        {"text": "子", "start_ms": chars[9]["start_ms"], "end_ms": chars[9]["end_ms"], "char_start": 9, "char_end": 10},
    ]
    repaired = merge_short_subtitle_segments(chars, raw, max_chars=9, preferred_breaks={4})

    assert [item["text"] for item in repaired] == ["甲乙丙丁", "戊己庚辛壬子"]


def test_isolated_one_character_utterance_is_not_merged():
    chars = _chars("甲乙丙丁戊己庚辛壬子", step=120)
    raw = [
        {"text": "甲乙丙丁戊己庚辛壬", "start_ms": chars[0]["start_ms"], "end_ms": chars[8]["end_ms"], "char_start": 0, "char_end": 9},
        {"text": "子", "start_ms": chars[9]["start_ms"] + 1_000, "end_ms": chars[9]["end_ms"] + 1_000, "char_start": 9, "char_end": 10},
    ]
    repaired = merge_short_subtitle_segments(chars, raw, max_chars=9)

    assert [item["text"] for item in repaired] == ["甲乙丙丁戊己庚辛壬", "子"]


def test_alignment_rejects_mismatched_text():
    result = {"time_stamps": [{"text": "你好", "start": 0.0, "end": 0.2}]}
    try:
        _flatten_alignment(result, "再见")
    except RuntimeError as exc:
        assert "不一致" in str(exc)
    else:
        raise AssertionError("must reject mismatched forced-alignment output")


def test_srt_has_aligned_timestamps():
    srt = segments_to_srt(layout_subtitles(_chars("你好"), max_chars=9))
    assert "00:00:01,000 --> 00:00:01,250" in srt


def test_srt_output_removes_unicode_punctuation_from_caption_text():
    srt = segments_to_srt([{
        "start_ms": 0,
        "end_ms": 1000,
        "text": "你好，世界！“测试”…——_（）",
    }])

    assert "你好世界测试" in srt
    assert "，" not in srt
    assert "！" not in srt
    assert "“" not in srt
    assert "”" not in srt
    assert "…" not in srt


def test_agent_rewrite_stays_inside_vad_window():
    anchors = [
        {"text": "你好世界", "start_ms": 0, "end_ms": 1000},
        {"text": "欢迎回来", "start_ms": 1100, "end_ms": 2000},
    ]
    rewritten = _rewrite_anchors(anchors, "你好世杰，欢迎回来")
    assert [item["text"] for item in rewritten] == ["你好世杰，", "欢迎回来"]


def test_agent_cross_window_rewrite_is_rejected():
    anchors = [
        {"text": "你好", "start_ms": 0, "end_ms": 1000},
        {"text": "世界", "start_ms": 1100, "end_ms": 2000},
    ]
    with pytest.raises(RuntimeError, match="跨越"):
        _rewrite_anchors(anchors, "你们")


def test_alignment_tail_silence_is_capped():
    chars = _repair_alignment_tail([
        {"char": "你", "start_ms": 0, "end_ms": 100},
        {"char": "好", "start_ms": 100, "end_ms": 4100},
        {"char": "。", "start_ms": 4100, "end_ms": 4100},
    ])
    assert chars[-1]["end_ms"] == 700


def test_alignment_tail_stranded_final_character_is_repaired():
    chars = _repair_alignment_tail([
        {"char": "不", "start_ms": 100, "end_ms": 260},
        {"char": "同", "start_ms": 4300, "end_ms": 4301},
        {"char": "。", "start_ms": 4301, "end_ms": 4301},
    ])
    assert chars[1]["start_ms"] == 420
    assert chars[-1]["end_ms"] == 580
