from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import json
import threading
import time
from typing import Any, Iterator, Protocol

import httpx

from .settings import DeepSeekSettings
from .srt_writer import SubtitleCorrection
from .subtitle import SubtitleEntry, effective_char_count


MAX_EFFECTIVE_CHARS_PER_SEGMENT = 9
_MAX_RETRIES = 3
_RETRY_DELAY = 2.0  # 绉掞紝鎸囨暟閫€閬垮熀鏁?

# DeepSeek's documented concurrency limits are account-level and model-specific.
# Keep legacy model names mapped to v4-flash because DeepSeek currently aliases
# them to that model. The semaphore is process-wide so every client and route
# in this backend shares the same in-flight request budget.
DEEPSEEK_MODEL_CONCURRENCY_LIMITS: dict[str, int] = {
    "deepseek-v4-flash": 2500,
    "deepseek-v4-pro": 500,
    "deepseek-chat": 2500,
    "deepseek-reasoner": 2500,
}
DEFAULT_DEEPSEEK_CONCURRENCY_LIMIT = 1
_DEEPSEEK_SEMAPHORE_LOCK = threading.Lock()
_DEEPSEEK_SEMAPHORES: dict[tuple[str, int], threading.BoundedSemaphore] = {}


def deepseek_concurrency_limit(model: str) -> int:
    """Return the current official in-flight limit for a DeepSeek model.

    Unknown model identifiers are deliberately capped at one request until
    their provider limit is explicitly added here. This avoids accidentally
    exceeding a provider-specific quota when a custom model is configured.
    """
    normalized_model = model.strip().lower()
    return DEEPSEEK_MODEL_CONCURRENCY_LIMITS.get(
        normalized_model,
        DEFAULT_DEEPSEEK_CONCURRENCY_LIMIT,
    )


@contextmanager
def deepseek_concurrency_slot(model: str) -> Iterator[None]:
    """Hold one shared slot for the duration of one DeepSeek HTTP request."""
    normalized_model = model.strip().lower()
    limit = deepseek_concurrency_limit(normalized_model)
    key = (normalized_model, limit)
    with _DEEPSEEK_SEMAPHORE_LOCK:
        semaphore = _DEEPSEEK_SEMAPHORES.get(key)
        if semaphore is None:
            semaphore = threading.BoundedSemaphore(limit)
            _DEEPSEEK_SEMAPHORES[key] = semaphore

    semaphore.acquire()
    try:
        yield
    finally:
        semaphore.release()


def deepseek_http_post(model: str, *args: Any, **kwargs: Any) -> httpx.Response:
    """Send one HTTP request while enforcing the shared model limit."""
    with deepseek_concurrency_slot(model):
        return httpx.post(*args, **kwargs)


class DeepSeekError(RuntimeError):
    """AI 服务调用失败。

    ``retryable`` lets callers avoid retrying deterministic request errors such
    as HTTP 400, while retaining retries for transient network failures.
    """

    def __init__(self, message: str, *, retryable: bool = True) -> None:
        super().__init__(message)
        self.retryable = retryable


class ChatTransport(Protocol):
    def post_chat_completion(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        messages: list[dict[str, str]],
        timeout: float,
    ) -> dict[str, Any]:
        ...


class HttpxChatTransport:
    def post_chat_completion(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        messages: list[dict[str, str]],
        timeout: float,
    ) -> dict[str, Any]:
        # 支持不同的API端点格式
        base = base_url.rstrip('/')
        if base.endswith('/v1'):
            # 如果base_url已经包含/v1，直接拼接/chat/completions
            url = f"{base}/chat/completions"
        elif '/v1' in base:
            # 如果base_url包含/v1但不是以它结尾，可能是完整路径
            url = f"{base}/chat/completions"
        else:
            # 默认尝试/v1/chat/completions（兼容小米等API）
            url = f"{base}/v1/chat/completions"

        last_exc = None
        for attempt in range(_MAX_RETRIES):
            try:
                response = deepseek_http_post(
                    model,
                    url,
                    headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                    json={
                        "model": model,
                        "messages": messages,
                        "temperature": 0.1,
                        "response_format": {"type": "json_object"},
                        "max_tokens": 8000,
                    },
                    timeout=timeout,
                )
                response.raise_for_status()
                return response.json()
            except httpx.HTTPStatusError as exc:
                last_exc = exc
                if exc.response.status_code == 429:
                    # 限流，指数退避
                    time.sleep(_RETRY_DELAY * (2 ** attempt))
                    continue
                # 如果是404错误，尝试另一个端点
                if exc.response.status_code == 404 and attempt == 0:
                    if '/v1' in url:
                        url = url.replace('/v1/chat/completions', '/chat/completions')
                    else:
                        url = url.replace('/chat/completions', '/v1/chat/completions')
                    continue
                # The provider's error body is essential for diagnosing bad
                # model names or unsupported request fields.  Keep it bounded
                # so a proxy cannot flood application logs.
                response_text = exc.response.text.strip().replace("\n", " ")[:500]
                detail = f": {response_text}" if response_text else ""
                raise DeepSeekError(
                    f"DeepSeek API error: HTTP {exc.response.status_code}{detail}",
                    retryable=exc.response.status_code in {408, 409, 425, 429, 500, 502, 503, 504},
                ) from exc
            except httpx.HTTPError as exc:
                last_exc = exc
                # 网络错误，指数退避重试
                time.sleep(_RETRY_DELAY * (2 ** attempt))
                continue
        raise DeepSeekError(f"DeepSeek 请求失败（重试 {_MAX_RETRIES} 次）: {last_exc}") from last_exc


@dataclass(frozen=True)
class ProofreadBatchResult:
    corrections: dict[int, SubtitleCorrection]
    errors: list[dict[str, object]]


class DeepSeekClient:
    def __init__(self, transport: ChatTransport | None = None, timeout: float = 120.0) -> None:
        self.transport = transport or HttpxChatTransport()
        self.timeout = timeout

    def proofread_batch(
        self,
        *,
        settings: DeepSeekSettings,
        script_text: str,
        entries: list[SubtitleEntry],
    ) -> ProofreadBatchResult:
        payload = self.transport.post_chat_completion(
            base_url=settings.base_url,
            api_key=settings.api_key,
            model=settings.model,
            messages=build_messages(script_text, entries),
            timeout=self.timeout,
        )
        content = _extract_content(payload)
        # 提取JSON（可能包含额外文本）
        json_content = _extract_json_from_text(content)
        try:
            parsed = json.loads(json_content)
        except json.JSONDecodeError as exc:
            raise DeepSeekError(f"DeepSeek returned invalid JSON content: {content[:200]}") from exc

        # 处理模型返回非预期格式的情况
        errors: list[dict[str, object]] = []
        if not isinstance(parsed, dict):
            # 模型返回了非对象格式（如数组），记录警告
            errors.append({
                "subtitle_index": None,
                "issue_types": ["format_warning"],
                "original_text": "",
                "corrected_segments": [],
                "reason": f"模型返回了非预期格式: {str(parsed)[:100]}...",
            })
            # 尝试从数组中提取有用信息（如 segments）
            if isinstance(parsed, list) and parsed and all(isinstance(s, str) for s in parsed):
                # 模型可能返回了 segments 数组，将其包装成 corrections 格式
                parsed = {"corrections": []}
            else:
                parsed = {"corrections": []}
        elif "corrections" not in parsed:
            # 对象格式但缺少 corrections 字段
            errors.append({
                "subtitle_index": None,
                "issue_types": ["format_warning"],
                "original_text": "",
                "corrected_segments": [],
                "reason": f"模型返回的对象缺少corrections字段: {str(parsed)[:100]}...",
            })
            parsed = {"corrections": []}

        corrections, parse_errors = parse_corrections(parsed, valid_indexes={entry.index for entry in entries})
        errors.extend(parse_errors)
        return ProofreadBatchResult(corrections=corrections, errors=errors)

    def check_hotwords(
        self,
        *,
        settings: DeepSeekSettings,
        entries: list[SubtitleEntry],
        hotwords: list[str],
    ) -> list[dict[str, object]]:
        """检查字幕中的热词（人名、地名、专有名词）是否正确。"""
        if not entries or not hotwords:
            return []
        subtitle_lines = [
            {"subtitle_index": entry.index, "timecode": entry.timecode, "text": entry.text}
            for entry in entries
        ]
        messages = [
            {
                "role": "system",
                "content": (
                    "你是字幕校对助手。用户会提供一组热词（人名、地名、专有名词）和字幕文本。\n"
                    "请检查每条字幕中是否包含热词的错误写法（如同音字、形近字误识别）。\n\n"
                    "判断规则：\n"
                    "1. 如果字幕中出现了与热词读音相近但写法不同的词，很可能是语音识别错误，标记出来。\n"
                    "2. 如果字幕中的词与热词完全一致，说明正确，不要标记。\n"
                    "3. 只标记确实有问题的字幕，不要标记正确的。\n\n"
                    "只返回 JSON：\n"
                    '{"issues":[{"subtitle_index":数字,"original_text":"原字幕","wrong_word":"错误的词",'
                    '"correct_word":"正确的热词","reason":"说明"}]}\n'
                    "如果没有问题，返回 {\"issues\":[]}"
                ),
            },
            {
                "role": "user",
                "content": json.dumps(
                    {"hotwords": hotwords, "subtitles": subtitle_lines},
                    ensure_ascii=False,
                ),
            },
        ]
        payload = self.transport.post_chat_completion(
            base_url=settings.base_url,
            api_key=settings.api_key,
            model=settings.model,
            messages=messages,
            timeout=self.timeout,
        )
        content = _extract_content(payload)
        json_content = _extract_json_from_text(content)
        try:
            parsed = json.loads(json_content)
        except json.JSONDecodeError:
            return []

        # 处理模型返回非预期格式的情况
        if isinstance(parsed, list):
            # 模型返回了数组而非对象，无法提取 issues
            return []
        elif not isinstance(parsed, dict):
            return []

        raw_issues = parsed.get("issues", [])
        if not isinstance(raw_issues, list):
            return []
        return [
            {
                "subtitle_index": int(issue.get("subtitle_index", 0)),
                "original_text": str(issue.get("original_text", "")),
                "wrong_word": str(issue.get("wrong_word", "")),
                "correct_word": str(issue.get("correct_word", "")),
                "reason": str(issue.get("reason", "")),
            }
            for issue in raw_issues
            if isinstance(issue, dict) and issue.get("wrong_word")
        ]

    def resplit_segments(
        self,
        *,
        settings: DeepSeekSettings,
        segments: list[str],
    ) -> list[str]:
        """把超长段落发回 AI 重新断句，返回合规的新段落列表。"""
        if not segments:
            return segments
        messages = build_resplit_messages(segments)
        payload = self.transport.post_chat_completion(
            base_url=settings.base_url,
            api_key=settings.api_key,
            model=settings.model,
            messages=messages,
            timeout=self.timeout,
        )
        content = _extract_content(payload)
        json_content = _extract_json_from_text(content)
        try:
            parsed = json.loads(json_content)
        except json.JSONDecodeError as exc:
            raise DeepSeekError(f"DeepSeek resplit returned invalid JSON: {content[:200]}") from exc

        # 处理模型返回非预期格式的情况
        if isinstance(parsed, list):
            # 模型直接返回了数组格式的 segments
            if parsed and all(isinstance(s, str) for s in parsed):
                return [str(s).strip() for s in parsed if str(s).strip()]
            return segments
        elif isinstance(parsed, dict):
            result_segments = parsed.get("segments", [])
            if isinstance(result_segments, list) and result_segments:
                return [str(s).strip() for s in result_segments if str(s).strip()]
            return segments
        else:
            return segments


def build_messages(script_text: str, entries: list[SubtitleEntry]) -> list[dict[str, str]]:
    subtitle_lines = [
        {
            "subtitle_index": entry.index,
            "timecode": entry.timecode,
            "text": entry.text,
            "effective_chars": effective_char_count(entry.text),
            "line_length_violation": effective_char_count(entry.text) > MAX_EFFECTIVE_CHARS_PER_SEGMENT,
        }
        for entry in entries
    ]
    user_payload = {
        "subtitle_rules": {"max_effective_chars_per_segment": MAX_EFFECTIVE_CHARS_PER_SEGMENT},
        "script_text": script_text,
        "subtitles": subtitle_lines,
    }
    return [
        {
            "role": "system",
            "content": (
                "## 输出格式要求（最重要！必须严格遵守！）\n"
                "**你必须返回一个JSON对象，格式如下：**\n"
                '{"corrections":[{"subtitle_index":数字,"issue_types":["typo"或"line_split"],'
                '"original_text":"原字幕","corrected_segments":["段1","段2"],'
                '"reason":"修改依据"}]}\n\n'
                "**绝对禁止：**\n"
                "- 禁止返回数组格式如 [\"段1\",\"段2\"]\n"
                "- 禁止返回任何非JSON格式的文本\n"
                "- 如果没有需要修正的字幕，返回 {\"corrections\":[]}\n\n"
                "---\n\n"
                "你是短剧字幕校对助手。\n\n"
                "## 校对任务\n"
                "对照剧本检查字幕中的错字、人名、地名和专有名词错误。"
                "只在剧本提供充分依据时修正，不新增剧情，不删除有效信息。\n\n"
                "## 断句规则（核心）\n"
                "当 line_length_violation 为 true 时，必须将该条字幕拆分为多段，"
                "每段放入 corrected_segments 数组。\n\n"
                "### 绝对约束（违反即为错误）\n"
                "- **每段不超过9个有效字**，这是硬性上限，没有例外。\n"
                "- **不得输出任何标点符号**：逗号、句号、感叹号、问号、省略号、引号、顿号、分号、冒号、括号等一律不要出现。\n"
                "- **不得输出空格**。\n"
                "- 只输出纯汉字和数字。\n\n"
                "### 词语保护（最重要）\n"
                "**绝对不能拆散任何词语和词组，包括但不限于：**\n"
                "1. **人名**：萧尘、韩福隆、张江河、王珂、萧福、周氏等\n"
                "2. **称谓**：韩将军、张县令、萧县尉、大人、将军等\n"
                "3. **地名**：青云县、东胡、朝廷、公堂、大牢等\n"
                "4. **部族/国家名**：东胡人、东胡军队等\n"
                "5. **普通词语**：平民、百姓、军队、边界、居住、东西、父母、朋友等\n"
                "6. **成语/固定搭配**：八十八个朋友、这件事情等\n\n"
                "**核心规则：必须按照词语边界断句，不能在词语中间断开！**\n\n"
                "**错误示例（拆散了词语）**：\n"
                "- 「居住在两国边界的平民」→「居住在两国边界的平」「民」❌（「平民」被拆散）\n"
                "- 「东胡军队犯边」→「东胡」「军队犯边」❌（「东胡军队」被拆散）\n"
                "- 「韩将军在睡觉」→「韩将」「军在睡觉」❌（「韩将军」被拆散）\n\n"
                "**正确示例（按词语边界断句）**：\n"
                "- 「居住在两国边界的平民」→「居住在」「两国边界的平民」✅（「平民」完整）\n"
                "- 「东胡军队犯边了」→「东胡军队」「犯边了」✅（「东胡军队」完整）\n"
                "- 「韩将军还在睡觉」→「韩将军」「还在睡觉」✅（「韩将军」完整）\n\n"
                "### 断句要像人说话一样自然\n"
                "1. **在主语后断开**：主语是一个天然的停顿点。「我有八十八个朋友啊」→「我有」「八十八个朋友啊」。\n"
                "2. **在连词、转折处断开**：但是、所以、可是、然后、接着。\n"
                "3. **在语气词后断开**：啊、呢、吧、嘛、哦、呀。语气词跟前面的内容一起。\n"
                "4. **不拆散固定搭配**：成语、惯用语、数量词组、专有名词不能拆。\n"
                "5. **不能以虚词开头**：的、了、是、在、把、被、得、地、着、过、而、且、但、却、就、都、也、还等虚词必须跟在前面的词后面，不能出现在句首。\n"
                "   - 「萧县长的父母」→「萧县长的」「父母」（正确，「的」跟在「萧县长」后面）\n"
                "   - 「萧县长的父母」→「萧县长」「的父母」（错误，「的父母」以「的」开头）\n"
                "   - 「将军的命令」→「将军的」「命令」（正确）\n"
                "   - 「我的东西」→「我的」「东西」（正确）\n"
                "6. **不产生歧义**：各段独立读起来不能有别的意思。「他的东西」不能单独出现。\n"
                "7. **尽量保持原文用词**：只做拆分，不改措辞。除非发现错字才修正。\n\n"
                "## 断句示例\n"
                "原文 → 拆分结果（每段≤9字，无标点无空格）\n"
                "- 「居住在两国边界的平民」→「居住在」「两国边界的平民」（「平民」是完整词语，不能拆）\n"
                "- 「东胡军队犯边了」→「东胡军队」「犯边了」（「东胡军队」是完整词组）\n"
                "- 「韩将军还在睡觉」→「韩将军」「还在睡觉」（「韩将军」是完整称谓）\n"
                "- 「萧县长的父母被冤枉了」→「萧县长的」「父母被冤枉了」（「的」跟在「萧县长」后面）\n"
                "- 「将军的命令谁敢不从」→「将军的」「命令谁敢不从」（「的」跟在「将军」后面）\n"
                "- 「我的东西被偷了」→「我的」「东西被偷了」（「的」跟在「我」后面）\n"
                "- 「这里的百姓都很善良」→「这里的」「百姓都很善良」（「百姓」是完整词语）\n"
                "- 「两国边界发生了冲突」→「两国边界」「发生了冲突」（「两国边界」是完整词组）\n"
                "- 「张三你马上去青云镇找李四」→「张三」「你马上去」「青云镇找李四」\n"
                "- 「我有八十八个朋友啊」→「我有」「八十八个朋友啊」\n"
                "- 「我觉得这件事情没那么简单」→「我觉得」「这件事情」「没那么简单」\n\n"
                "**注意：如果没有需要修正的字幕，直接返回 {\"corrections\":[]}，不要返回其他内容。**"
            ),
        },
        {
            "role": "user",
            "content": json.dumps(user_payload, ensure_ascii=False),
        },
    ]


def build_resplit_messages(segments: list[str]) -> list[dict[str, str]]:
    return [
        {
            "role": "system",
            "content": (
                "## 输出格式要求（最重要！必须严格遵守！）\n"
                "**你必须返回一个JSON对象，格式如下：**\n"
                '{"segments":["段1","段2"]}\n\n'
                "**绝对禁止：**\n"
                "- 禁止返回数组格式如 [\"段1\",\"段2\"]\n"
                "- 禁止返回任何非JSON格式的文本\n\n"
                "---\n\n"
                "你是字幕断句助手。用户会给你一些超过9个字的字幕段落，你需要把它们拆成每段不超过9个有效字的自然语句。\n\n"
                "规则：\n"
                "- 每段不超过9个有效字（标点不算字数），这是硬性上限。\n"
                "- 不得输出任何标点符号和空格，只输出纯汉字和数字。\n"
                "- **绝对不能拆散任何词语和词组**，必须按照词语边界断句。\n"
                "- **不能以虚词开头**：的、了、是、在、把、被、得、地、着、过等虚词必须跟在前面的词后面。\n\n"
                "词语保护（最重要）：\n"
                "- 人名、称谓、地名、部族名等专有名词不能拆散\n"
                "- 普通词语也不能拆散：平民、百姓、军队、边界、居住、东西、父母、朋友等\n"
                "- 「平民」不能拆成「平」「民」\n"
                "- 「百姓」不能拆成「百」「姓」\n"
                "- 「军队」不能拆成「军」「队」\n"
                "- 「边界」不能拆成「边」「界」\n\n"
                "错误示例（拆散了词语）：\n"
                "- 「居住在两国边界的平民」→「居住在两国边界的平」「民」❌（「平民」被拆散）\n"
                "- 「东胡军队犯边」→「东胡」「军队犯边」❌（「东胡军队」被拆散）\n\n"
                "正确示例（按词语边界断句）：\n"
                "- 「居住在两国边界的平民」→「居住在」「两国边界的平民」✅（「平民」完整）\n"
                "- 「东胡军队犯边了」→「东胡军队」「犯边了」✅（「东胡军队」完整）\n"
                "- 「韩将军还在睡觉」→「韩将军」「还在睡觉」✅（「韩将军」完整）\n"
                "- 「这里的百姓都很善良」→「这里的」「百姓都很善良」✅（「百姓」完整）\n"
                "- 「两国边界发生了冲突」→「两国边界」「发生了冲突」✅（「两国边界」完整）\n"
                "- 「萧县长的父母被冤枉了」→「萧县长的」「父母被冤枉了」（「的」跟在「萧县长」后面）\n"
                "- 「我有八十八个朋友啊」→「我有」「八十八个朋友啊」\n"
                "- 「妈妈说她今天不回家吃饭了」→「妈妈说」「她今天不回家」「吃饭了」"
            ),
        },
        {
            "role": "user",
            "content": json.dumps({"segments": segments}, ensure_ascii=False),
        },
    ]


def parse_corrections(
    payload: dict[str, Any],
    *,
    valid_indexes: set[int],
) -> tuple[dict[int, SubtitleCorrection], list[dict[str, object]]]:
    raw_items = payload.get("corrections", [])
    if not isinstance(raw_items, list):
        return {}, [_format_error(None, "corrections must be a list")]

    corrections: dict[int, SubtitleCorrection] = {}
    errors: list[dict[str, object]] = []
    for raw in raw_items:
        if not isinstance(raw, dict):
            errors.append(_format_error(None, "correction must be an object"))
            continue
        try:
            subtitle_index = int(raw.get("subtitle_index"))
        except (TypeError, ValueError):
            errors.append(_format_error(None, "subtitle_index is invalid"))
            continue
        if subtitle_index not in valid_indexes:
            errors.append(_format_error(subtitle_index, "subtitle_index does not exist"))
            continue
        segments = raw.get("corrected_segments")
        if segments is None and raw.get("corrected_text") is not None:
            segments = [raw.get("corrected_text")]
        if not isinstance(segments, list) or not any(str(segment).strip() for segment in segments):
            errors.append(_format_error(subtitle_index, "corrected_segments is empty"))
            continue
        issue_types = raw.get("issue_types")
        if not isinstance(issue_types, list) or not issue_types:
            issue_types = ["uncertain"]
        corrections[subtitle_index] = SubtitleCorrection(
            subtitle_index=subtitle_index,
            issue_types=[str(item) for item in issue_types],
            original_text=str(raw.get("original_text") or ""),
            corrected_segments=[str(segment).strip() for segment in segments if str(segment).strip()],
            reason=str(raw.get("reason") or ""),
        )
    return corrections, errors


def _extract_content(payload: dict[str, Any]) -> str:
    """提取DeepSeek响应内容。

    DeepSeek V4 Flash模型和小米mimo模型会返回reasoning_content字段（推理过程），
    实际回答在content字段中。当max_tokens不够时，content可能为空。
    """
    try:
        message = payload["choices"][0]["message"]
        content = message.get("content", "")

        # 如果content为空，尝试从reasoning_content提取
        if not content and "reasoning_content" in message:
            reasoning = message["reasoning_content"]
            if reasoning:
                import re
                # 尝试提取JSON对象
                json_match = re.search(r'\{.*\}', reasoning, re.DOTALL)
                if json_match:
                    return json_match.group()
                # 尝试提取JSON数组
                json_match = re.search(r'\[.*\]', reasoning, re.DOTALL)
                if json_match:
                    return json_match.group()

        if not content:
            raise DeepSeekError("DeepSeek response content is empty")

        return str(content)
    except (KeyError, IndexError, TypeError) as exc:
        raise DeepSeekError("DeepSeek response did not include message content") from exc


def _extract_json_from_text(text: str) -> str:
    """从文本中提取JSON对象。

    处理DeepSeek可能返回的包含额外文本的响应。
    注意：某些模型（如小米mimo）可能返回JSON数组而非预期的对象格式，
    此时需要保留原始数组内容而非丢弃。
    """
    import re

    # 尝试直接解析
    try:
        parsed = json.loads(text)
        # 如果是数组，保留原始内容（调用者会处理格式问题）
        if isinstance(parsed, list):
            return text
        return text
    except json.JSONDecodeError:
        pass

    # 尝试提取JSON对象
    json_match = re.search(r'\{.*\}', text, re.DOTALL)
    if json_match:
        candidate = json_match.group()
        try:
            parsed = json.loads(candidate)
            # 如果是数组，保留原始内容
            if isinstance(parsed, list):
                return candidate
            return candidate
        except json.JSONDecodeError:
            # 尝试修复常见的JSON格式问题
            fixed = _fix_json_string(candidate)
            try:
                json.loads(fixed)  # 验证修复后的JSON是否有效
                return fixed
            except json.JSONDecodeError:
                pass

    # 尝试提取JSON数组
    json_match = re.search(r'\[.*\]', text, re.DOTALL)
    if json_match:
        candidate = json_match.group()
        try:
            json.loads(candidate)  # 验证JSON数组是否有效
            return candidate
        except json.JSONDecodeError:
            # 尝试修复常见的JSON格式问题
            fixed = _fix_json_string(candidate)
            try:
                json.loads(fixed)  # 验证修复后的JSON是否有效
                return fixed
            except json.JSONDecodeError:
                pass

    return text


def _fix_json_string(text: str) -> str:
    """尝试修复常见的JSON格式问题。

    处理AI返回的JSON中包含未转义的中文引号等问题。
    """
    # 替换中文引号为Unicode转义序列
    fixed = text
    # 左双引号
    fixed = fixed.replace('“', '“')
    # 右双引号
    fixed = fixed.replace('”', '”')
    # 左单引号
    fixed = fixed.replace('‘', '‘')
    # 右单引号
    fixed = fixed.replace('’', '’')
    return fixed


def _format_error(subtitle_index: int | None, message: str) -> dict[str, object]:
    return {
        "subtitle_index": subtitle_index,
        "issue_types": ["format_error"],
        "original_text": "",
        "corrected_segments": [],
        "reason": message,
    }
