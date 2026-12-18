import json

from qc.deepseek import (
    DeepSeekClient,
    DeepSeekError,
    build_messages,
    deepseek_concurrency_limit,
    parse_corrections,
)
from qc.settings import DeepSeekSettings
from qc.subtitle import parse_srt


class FakeTransport:
    def __init__(self, payload):
        self.payload = payload
        self.requests = []

    def post_chat_completion(self, *, base_url, api_key, model, messages, timeout):
        self.requests.append(
            {
                "base_url": base_url,
                "api_key": api_key,
                "model": model,
                "messages": messages,
                "timeout": timeout,
            }
        )
        return self.payload


def test_parse_corrections_returns_valid_items_only():
    payload = {
        "corrections": [
            {
                "subtitle_index": 1,
                "issue_types": ["person_name"],
                "original_text": "张山来了",
                "corrected_segments": ["张三来了"],
                "reason": "剧本人物为张三。",
            },
            {
                "subtitle_index": 99,
                "issue_types": ["typo"],
                "original_text": "不存在",
                "corrected_segments": ["不存在"],
                "reason": "无效编号。",
            },
        ]
    }

    corrections, errors = parse_corrections(payload, valid_indexes={1})

    assert list(corrections) == [1]
    assert corrections[1].corrected_segments == ("张三来了",)
    assert errors[0]["issue_types"] == ["format_error"]


def test_deepseek_concurrency_limit_matches_current_official_model_limits():
    assert deepseek_concurrency_limit("deepseek-v4-flash") == 2500
    assert deepseek_concurrency_limit("deepseek-v4-pro") == 500
    assert deepseek_concurrency_limit("deepseek-chat") == 2500
    assert deepseek_concurrency_limit("deepseek-reasoner") == 2500


def test_unknown_deepseek_model_uses_conservative_limit():
    assert deepseek_concurrency_limit("custom-deepseek-model") == 1


def test_parse_corrections_rejects_missing_segments():
    payload = {
        "corrections": [
            {
                "subtitle_index": 1,
                "issue_types": ["typo"],
                "original_text": "错字",
                "corrected_segments": [],
                "reason": "空修正。",
            }
        ]
    }

    corrections, errors = parse_corrections(payload, valid_indexes={1})

    assert corrections == {}
    assert errors[0]["subtitle_index"] == 1
    assert errors[0]["issue_types"] == ["format_error"]


def test_parse_corrections_accepts_deepseek_corrected_text_fallback():
    payload = {
        "corrections": [
            {
                "subtitle_index": 1,
                "original_text": "张山来了",
                "corrected_text": "张三来了",
            }
        ]
    }

    corrections, errors = parse_corrections(payload, valid_indexes={1})

    assert errors == []
    assert corrections[1].corrected_segments == ("张三来了",)
    assert corrections[1].issue_types == ("uncertain",)


def test_build_messages_marks_line_length_violations_for_model():
    entries = parse_srt("""1
00:00:01,000 --> 00:00:06,000
张三你马上去青云镇找李四
""")

    messages = build_messages("张三你马上去青云镇找李四。", entries)
    payload = json.loads(messages[1]["content"])

    subtitle = payload["subtitles"][0]
    assert payload["subtitle_rules"] == {"max_effective_chars_per_segment": 9}
    assert subtitle["effective_chars"] == 12
    assert subtitle["line_length_violation"] is True


def test_deepseek_client_builds_request_and_parses_response():
    transport = FakeTransport(
        {
            "choices": [
                {
                    "message": {
                        "content": '{"corrections":[{"subtitle_index":1,"issue_types":["person_name"],"original_text":"张山来了","corrected_segments":["张三来了"],"reason":"剧本人物为张三。"}]}'
                    }
                }
            ]
        }
    )
    client = DeepSeekClient(transport=transport)
    settings = DeepSeekSettings(api_key="sk-test", base_url="https://api.deepseek.com", model="deepseek-v4-flash")
    entries = parse_srt("""1
00:00:01,000 --> 00:00:03,000
张山来了
""")

    result = client.proofread_batch(settings=settings, script_text="张三来了。", entries=entries)

    assert list(result.corrections) == [1]
    assert result.corrections[1].corrected_segments == ("张三来了",)
    assert transport.requests[0]["api_key"] == "sk-test"
    assert "张三来了。" in transport.requests[0]["messages"][1]["content"]


def test_deepseek_client_raises_for_non_json_model_content():
    transport = FakeTransport({"choices": [{"message": {"content": "not json"}}]})
    client = DeepSeekClient(transport=transport)
    settings = DeepSeekSettings(api_key="sk-test")
    entries = parse_srt("""1
00:00:01,000 --> 00:00:03,000
张山来了
""")

    try:
        client.proofread_batch(settings=settings, script_text="张三来了。", entries=entries)
    except DeepSeekError as exc:
        assert "JSON" in str(exc)
    else:
        raise AssertionError("Expected DeepSeekError")
