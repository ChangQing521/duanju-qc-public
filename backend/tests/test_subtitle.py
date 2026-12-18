from qc.subtitle import clean_subtitle_text, find_line_length_violations, parse_srt, sanitize_srt_output


SRT_TEXT = """1
00:00:01,000 --> 00:00:03,000
这句刚好九个字

2
00:00:04,500 --> 00:00:06,000
这句，确实超过九个字了！
第二行合规
"""


def test_parse_srt_keeps_timing_and_lines():
    entries = parse_srt(SRT_TEXT)

    assert len(entries) == 2
    assert entries[0].index == 1
    assert entries[0].start_ms == 1000
    assert entries[0].end_ms == 3000
    assert entries[1].lines == ["这句，确实超过九个字了！", "第二行合规"]


def test_find_line_length_violations_ignores_punctuation():
    entries = parse_srt(SRT_TEXT)

    violations = find_line_length_violations(entries, max_chars=9)

    assert len(violations) == 1
    assert violations[0]["subtitle_index"] == 2
    assert violations[0]["timecode"] == "00:00:04,500 --> 00:00:06,000"
    assert violations[0]["display_range"] == "0分04.500秒 - 0分06.000秒"
    assert violations[0]["line"] == "这句，确实超过九个字了！"
    assert violations[0]["effective_chars"] == 10


def test_find_line_length_violations_ignores_html_tags():
    entries = parse_srt("""1
00:00:01,000 --> 00:00:03,000
<b>这句刚好九个字</b>

2
00:00:04,000 --> 00:00:06,000
<b>这句确实超过九个字了</b>
""")

    violations = find_line_length_violations(entries, max_chars=9)

    assert len(violations) == 1
    assert violations[0]["subtitle_index"] == 2
    assert violations[0]["line"] == "这句确实超过九个字了"
    assert violations[0]["effective_chars"] == 10


def test_clean_subtitle_text_removes_all_unicode_punctuation():
    assert clean_subtitle_text("你好，世界！“测试”…——_（）") == "你好世界测试"


def test_sanitize_srt_output_preserves_timecodes_but_cleans_caption_lines():
    content = """1
00:00:01,000 --> 00:00:03,000
你好，世界！
"""

    assert sanitize_srt_output(content) == """1
00:00:01,000 --> 00:00:03,000
你好世界
"""
