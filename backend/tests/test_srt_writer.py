from qc.srt_writer import SubtitleCorrection, build_corrected_srt
from qc.settings import RewriteRule
from qc.subtitle import parse_srt


def test_build_corrected_srt_keeps_timing_for_single_segment():
    entries = parse_srt("""1
00:00:01,000 --> 00:00:03,000
张山来了
""")
    corrections = {
        1: SubtitleCorrection(
            subtitle_index=1,
            issue_types=["person_name"],
            original_text="张山来了",
            corrected_segments=["张三来了"],
            reason="剧本人物为张三。",
        )
    }

    result = build_corrected_srt(entries, corrections)

    assert result.srt_text == "1\n00:00:01,000 --> 00:00:03,000\n张三来了\n"
    assert result.subtitles[0]["review_flags"] == []


def test_build_corrected_srt_splits_time_by_effective_character_count():
    entries = parse_srt("""1
00:00:10,000 --> 00:00:14,000
张三你马上去青云镇找李四
""")
    corrections = {
        1: SubtitleCorrection(
            subtitle_index=1,
            issue_types=["line_too_long"],
            original_text="张三你马上去青云镇找李四",
            corrected_segments=["张三你马上去", "青云镇找李四"],
            reason="按语义拆分。",
        )
    }

    result = build_corrected_srt(entries, corrections)

    assert "1\n00:00:10,000 --> 00:00:12,000\n张三你马上去\n" in result.srt_text
    assert "2\n00:00:12,000 --> 00:00:14,000\n青云镇找李四\n" in result.srt_text
    assert result.subtitles[0]["source_subtitle_index"] == 1
    assert result.subtitles[1]["source_subtitle_index"] == 1


def test_build_corrected_srt_keeps_original_when_no_correction_exists():
    entries = parse_srt("""1
00:00:01,000 --> 00:00:03,000
原字幕
""")

    result = build_corrected_srt(entries, {})

    assert result.srt_text == "1\n00:00:01,000 --> 00:00:03,000\n原字幕\n"
    assert result.subtitles[0]["text"] == "原字幕"


def test_build_corrected_srt_rewrites_sensitive_dead_character_without_ai_correction():
    entries = parse_srt("""1
00:00:01,000 --> 00:00:03,000
你死定了
""")

    result = build_corrected_srt(entries, {})

    assert "你亖定了" in result.srt_text
    assert result.subtitles[0]["text"] == "你亖定了"


def test_build_corrected_srt_removes_punctuation_and_converts_arabic_digits():
    entries = parse_srt("""1
00:00:01,000 --> 00:00:03,000
你好，30岁了！
""")

    result = build_corrected_srt(entries, {})

    assert result.srt_text == "1\n00:00:01,000 --> 00:00:03,000\n你好三十岁了\n"
    assert result.subtitles[0]["text"] == "你好三十岁了"


def test_build_corrected_srt_force_splits_line_too_long_after_number_conversion():
    entries = parse_srt("""1
00:00:01,000 --> 00:00:03,000
我有88个好朋友啊
""")

    result = build_corrected_srt(entries, {})

    # "我有八十八个好朋友啊" 10字，强制拆为 9+1
    assert len(result.subtitles) == 2
    assert result.subtitles[0]["text"] == "我有八十八个好朋友"
    assert result.subtitles[1]["text"] == "啊"
    assert result.subtitles[0]["review_flags"] == []
    assert "line_too_long" not in result.subtitles[1]["review_flags"]


def test_build_corrected_srt_uses_custom_phrase_rewrite_rules():
    entries = parse_srt("""1
00:00:01,000 --> 00:00:03,000
垃圾30岁了！
""")

    result = build_corrected_srt(entries, {}, rewrite_rules=[RewriteRule(source="垃圾", target="拙物")])

    assert result.srt_text == "1\n00:00:01,000 --> 00:00:03,000\n拙物三十岁了\n"
    assert result.subtitles[0]["text"] == "拙物三十岁了"


def test_build_corrected_srt_rewrites_sensitive_dead_character_in_ai_segments():
    entries = parse_srt("""1
00:00:01,000 --> 00:00:03,000
你完了
""")
    corrections = {
        1: SubtitleCorrection(
            subtitle_index=1,
            issue_types=["typo"],
            original_text="你完了",
            corrected_segments=["你死定了"],
            reason="剧本原文。",
        )
    }

    result = build_corrected_srt(entries, corrections)

    assert "你亖定了" in result.srt_text
    assert result.subtitles[0]["text"] == "你亖定了"


def test_build_corrected_srt_flags_short_split_for_review():
    entries = parse_srt("""1
00:00:01,000 --> 00:00:01,600
张三你马上去青云镇
""")
    corrections = {
        1: SubtitleCorrection(
            subtitle_index=1,
            issue_types=["line_too_long"],
            original_text="张三你马上去青云镇",
            corrected_segments=["张三你", "马上去", "青云镇"],
            reason="按语义拆分。",
        )
    }

    result = build_corrected_srt(entries, corrections)

    assert all("short_duration" in item["review_flags"] for item in result.subtitles)
    assert result.subtitles[-1]["end_ms"] == 1600
