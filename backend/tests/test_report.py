from qc.report import build_text_report
from qc.srt_writer import SubtitleCorrection


def test_build_text_report_groups_subtitle_length_issues():
    srt_text = """1
00:00:01,000 --> 00:00:03,000
这句，确实超过九个字了！

2
00:00:04,000 --> 00:00:06,000
你在干吗
"""

    report = build_text_report(srt_text)

    assert report["summary"]["subtitle_count"] == 2
    assert report["summary"]["subtitle_length_violations"] == 1
    assert report["subtitle_length_violations"][0]["subtitle_index"] == 1


class FakeAiClient:
    def proofread_batch(self, *, settings, script_text, entries):
        return type(
            "Result",
            (),
            {
                "corrections": {
                    1: SubtitleCorrection(
                        subtitle_index=1,
                        issue_types=["person_name"],
                        original_text="张山来了",
                        corrected_segments=["张三来了"],
                        reason="剧本人物为张三。",
                    )
                },
                "errors": [],
            },
        )()


def test_build_ai_subtitle_report_returns_issues_and_corrected_srt():
    from qc.report import build_ai_subtitle_report
    from qc.settings import DeepSeekSettings

    srt_text = """1
00:00:01,000 --> 00:00:03,000
张山来了
"""

    report = build_ai_subtitle_report(
        srt_text,
        script_text="张三来了。",
        settings=DeepSeekSettings(api_key="sk-test"),
        ai_client=FakeAiClient(),
        batch_size=20,
    )

    assert report["ai_subtitle_issues"][0]["subtitle_index"] == 1
    assert report["ai_subtitle_issues"][0]["corrected_segments"] == ["张三来了"]
    assert "张三来了" in report["corrected_srt"]
    assert report["corrected_subtitles"][0]["text"] == "张三来了"


class NoopAiClient:
    def proofread_batch(self, *, settings, script_text, entries):
        return type("Result", (), {"corrections": {}, "errors": []})()


class DeadWordAiClient:
    def proofread_batch(self, *, settings, script_text, entries):
        return type(
            "Result",
            (),
            {
                "corrections": {
                    1: SubtitleCorrection(
                        subtitle_index=1,
                        issue_types=["typo"],
                        original_text="你死定了",
                        corrected_segments=["你死定了。"],
                        reason="脚本结尾有句号，字幕缺失。",
                    )
                },
                "errors": [],
            },
        )()


class NumberPunctuationAiClient:
    def proofread_batch(self, *, settings, script_text, entries):
        return type(
            "Result",
            (),
            {
                "corrections": {
                    1: SubtitleCorrection(
                        subtitle_index=1,
                        issue_types=["typo"],
                        original_text="你好30岁了",
                        corrected_segments=["你好，30岁了！"],
                        reason="脚本含完整表述。",
                    )
                },
                "errors": [],
            },
        )()


class PhraseNumberPunctuationAiClient:
    def proofread_batch(self, *, settings, script_text, entries):
        return type(
            "Result",
            (),
            {
                "corrections": {
                    1: SubtitleCorrection(
                        subtitle_index=1,
                        issue_types=["typo"],
                        original_text="垃圾30岁了",
                        corrected_segments=["垃圾，30岁了！"],
                        reason="脚本含完整表述。",
                    )
                },
                "errors": [],
            },
        )()


def test_build_ai_subtitle_report_adds_issue_for_sensitive_word_rewrite():
    from qc.report import build_ai_subtitle_report
    from qc.settings import DeepSeekSettings

    srt_text = """1
00:00:01,000 --> 00:00:03,000
你死定了
"""

    report = build_ai_subtitle_report(
        srt_text,
        script_text="你死定了。",
        settings=DeepSeekSettings(api_key="sk-test"),
        ai_client=NoopAiClient(),
        batch_size=20,
    )

    assert report["ai_subtitle_issues"][0]["issue_types"] == ["rewrite_rule"]
    assert report["ai_subtitle_issues"][0]["corrected_segments"] == ["你亖定了"]
    assert "你亖定了" in report["corrected_srt"]


def test_build_ai_subtitle_report_normalizes_issue_segments_and_corrected_srt():
    from qc.report import build_ai_subtitle_report
    from qc.settings import DeepSeekSettings

    srt_text = """1
00:00:01,000 --> 00:00:03,000
你好30岁了
"""

    report = build_ai_subtitle_report(
        srt_text,
        script_text="你好，30岁了！",
        settings=DeepSeekSettings(api_key="sk-test"),
        ai_client=NumberPunctuationAiClient(),
        batch_size=20,
    )

    issue = report["ai_subtitle_issues"][0]
    assert issue["corrected_segments"] == ["你好三十岁了"]
    assert report["corrected_subtitles"][0]["text"] == "你好三十岁了"
    assert "你好三十岁了" in report["corrected_srt"]


def test_build_ai_subtitle_report_force_splits_when_normalized_output_exceeds_nine_chars():
    from qc.report import build_ai_subtitle_report
    from qc.settings import DeepSeekSettings

    srt_text = """1
00:00:01,000 --> 00:00:03,000
我有88个好朋友啊
"""

    report = build_ai_subtitle_report(
        srt_text,
        script_text="我有88个好朋友啊",
        settings=DeepSeekSettings(api_key="sk-test"),
        ai_client=NoopAiClient(),
        batch_size=20,
    )

    # "我有八十八个好朋友啊" 10字，强制拆为 9+1
    assert len(report["corrected_subtitles"]) == 2
    assert report["corrected_subtitles"][0]["text"] == "我有八十八个好朋友"
    assert report["corrected_subtitles"][1]["text"] == "啊"
    # 强制拆分后不再有超长标记
    for sub in report["corrected_subtitles"]:
        assert "line_too_long" not in sub.get("review_flags", [])



def test_build_ai_subtitle_report_uses_custom_phrase_rewrite_rules():
    from qc.report import build_ai_subtitle_report
    from qc.settings import DeepSeekSettings, RewriteRule

    srt_text = """1
00:00:01,000 --> 00:00:03,000
垃圾30岁了
"""

    report = build_ai_subtitle_report(
        srt_text,
        script_text="垃圾，30岁了！",
        settings=DeepSeekSettings(api_key="sk-test"),
        ai_client=PhraseNumberPunctuationAiClient(),
        batch_size=20,
        rewrite_rules=[RewriteRule(source="垃圾", target="拙物")],
    )

    issue = report["ai_subtitle_issues"][0]
    assert issue["corrected_segments"] == ["拙物三十岁了"]
    assert report["corrected_subtitles"][0]["text"] == "拙物三十岁了"
    assert "拙物三十岁了" in report["corrected_srt"]


def test_build_ai_subtitle_report_merges_sensitive_rewrite_into_ai_issue():
    from qc.report import build_ai_subtitle_report
    from qc.settings import DeepSeekSettings

    srt_text = """1
00:00:01,000 --> 00:00:03,000
你死定了
"""

    report = build_ai_subtitle_report(
        srt_text,
        script_text="你死定了。",
        settings=DeepSeekSettings(api_key="sk-test"),
        ai_client=DeadWordAiClient(),
        batch_size=20,
    )

    issue = report["ai_subtitle_issues"][0]
    assert issue["issue_types"] == ["typo", "rewrite_rule"]
    assert issue["corrected_segments"] == ["你亖定了"]
    assert "你亖定了" in report["corrected_srt"]
