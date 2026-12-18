# -*- coding: utf-8 -*-
"""AI Client 抽象：让 Agent 不直接绑死 DeepSeekClient。

通过 ChatClient 协议解耦：默认适配 DeepSeekClient.transport，
测试或未来可注入任意实现。
"""
from __future__ import annotations

from typing import Any

from ..deepseek import DeepSeekClient, _extract_content, _extract_json_from_text
from ..settings import DeepSeekSettings


class DeepSeekChatAdapter:
    """把 DeepSeekClient.transport 适配成 ChatClient 协议。"""

    def __init__(self, client: DeepSeekClient | None = None):
        self._client = client or DeepSeekClient()

    def complete(
        self,
        messages: list[dict[str, str]],
        *,
        base_url: str,
        api_key: str,
        model: str,
        timeout: float | None = None,
    ) -> str:
        payload = self._client.transport.post_chat_completion(
            base_url=base_url,
            api_key=api_key,
            model=model,
            messages=messages,
            timeout=timeout,
        )
        return _extract_content(payload)

    def complete_json(
        self,
        messages: list[dict[str, str]],
        *,
        base_url: str,
        api_key: str,
        model: str,
        timeout: float | None = None,
        allow_truncated_list: bool = False,
    ) -> dict | list:
        content = self.complete(messages, base_url=base_url, api_key=api_key, model=model, timeout=timeout)
        import json
        try:
            return json.loads(content)
        except json.JSONDecodeError:
            pass
        json_content = _extract_json_from_text(content)
        try:
            return json.loads(json_content)
        except json.JSONDecodeError as exc:
            if allow_truncated_list and "[" in content:
                import re
                values = re.findall(r'"((?:\\.|[^"\\])*)"', content)
                if values:
                    return [json.loads(f'"{v}"') for v in values]
            raise
