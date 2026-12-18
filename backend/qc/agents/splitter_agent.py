# -*- coding: utf-8 -*-
"""
断句优化Agent - 智能断句，保护词语完整性，自然语感

核心能力：词语边界识别 + 自然断句 + 重试机制
"""

from __future__ import annotations

import time
import json
import logging
from typing import Any

from ..subtitle import SubtitleEntry, effective_char_count
from ..srt_writer import SubtitleCorrection
from ..deepseek import DeepSeekError
from .base_agent import AIAgent
from .models import AgentReport, JobContext, ValidationResult
from .models import AgentExecution, JobContext, Proposal

logger = logging.getLogger(__name__)


class SplitterAgent(AIAgent):
    """
    断句优化Agent

    特点：
    1. 智能断句：按词语边界断开，不拆散词语
    2. 自然语感：在主语后、连词处、语气词后断开
    3. 重试机制：失败后带更严格提示重试
    4. 本地验证：验证结果是否符合要求
    """

    def __init__(self, **kwargs):
        super().__init__("splitter", priority=2, **kwargs)

    def can_run(self, context: JobContext) -> bool:
        """需要配置AI才能运行"""
        return context.config.enable_splitter_agent and context.settings.configured

    def execute(self, context: JobContext) -> AgentReport:
        """执行断句优化"""
        execution = self.propose(context)
        return execution.report

    def propose(self, context: JobContext) -> AgentExecution:
        """从只读输入快照生成断句提案。"""
        start_time = time.time()

        try:
            # 筛选需要断句的字幕
            if context.retry_count > 0:
                # 重试模式：只处理上次失败的
                entries_to_split = self._get_failed_entries(context)
            else:
                # 正常模式：处理所有超长字幕
                entries_to_split = [
                    e for e in context.entries
                    if effective_char_count(e.text) > context.max_chars
                ]

            if not entries_to_split:
                logger.info("没有需要断句的字幕")
                return AgentExecution(
                    report=AgentReport(
                        agent_name=self.name,
                        status="success",
                        issues_found=0,
                        corrections_made=0,
                    ),
                )

            # 构建提示词
            prompt = self._build_prompt(context)

            # 调用AI断句
            corrections = self._batch_split(entries_to_split, prompt, context)

            # 填充original_text（从entries获取）
            # 注意：SubtitleCorrection是frozen的，需要创建新对象
            filled_corrections = {}
            for idx, correction in corrections.items():
                entry = context.get_entry_by_index(idx)
                if entry and not correction.original_text:
                    # 创建新的correction对象，填充original_text
                    filled_corrections[idx] = SubtitleCorrection.create(
                        subtitle_index=correction.subtitle_index,
                        issue_types=correction.issue_types,
                        original_text=entry.text,
                        corrected_segments=correction.corrected_segments,
                        reason=correction.reason,
                    )
                else:
                    filled_corrections[idx] = correction
            corrections = filled_corrections

            # 本地验证结果
            validation_result = self._validate_splits(corrections, context)

            if validation_result.has_violations:
                # 记录违规，让Orchestrator决定是否重试
                logger.warning(
                    f"断句后仍有 {len(validation_result.violations)} 段超长"
                )

                elapsed_ms = int((time.time() - start_time) * 1000)
                report = AgentReport(
                    agent_name=self.name,
                    status="partial",
                    issues_found=len(validation_result.violations),
                    corrections_made=len(corrections),
                    execution_time_ms=elapsed_ms,
                    warnings=[
                        f"{len(validation_result.violations)} 段仍超长，需要重试"
                    ],
                    details={
                        "violations": validation_result.violations,
                        "corrections": len(corrections),
                    },
                )
                return AgentExecution(
                    report=report,
                    proposals=tuple(
                        Proposal.from_correction(item, agent=self.name, confidence=0.85)
                        for item in corrections.values()
                    ),
                )

            # 全部验证通过
            elapsed_ms = int((time.time() - start_time) * 1000)
            report = AgentReport(
                agent_name=self.name,
                status="success",
                issues_found=0,
                corrections_made=len(corrections),
                execution_time_ms=elapsed_ms,
            )

            logger.info(f"断句优化完成: 修正 {len(corrections)} 条字幕")
            return AgentExecution(
                report=report,
                proposals=tuple(
                    Proposal.from_correction(item, agent=self.name, confidence=0.85)
                    for item in corrections.values()
                ),
            )

        except DeepSeekError as exc:
            logger.error(f"断句优化AI调用失败: {exc}")
            # 重新抛出，由 orchestrator 决定是否请求用户确认重试
            raise
        except Exception as exc:
            logger.error(f"断句优化失败: {exc}", exc_info=True)
            report = AgentReport(
                agent_name=self.name,
                status="failed",
                details={"error": str(exc)},
            )
            return AgentExecution(report=report)

    def _get_failed_entries(self, context: JobContext) -> list[SubtitleEntry]:
        """获取上次断句失败的字幕"""
        failed_indexes = set()

        # 从previous_violations中获取
        for v in context.previous_violations:
            # 优先使用source_index，其次使用subtitle_index
            idx = v.get("source_index") or v.get("subtitle_index")
            if idx is not None:
                failed_indexes.add(idx)

        # 从corrected_subtitles中获取仍超长的
        for subtitle in getattr(context, "corrected_subtitles", ()):
            text = subtitle.get("text", "")
            if effective_char_count(text) > context.max_chars:
                idx = subtitle.get("source_subtitle_index")
                if idx is not None:
                    failed_indexes.add(idx)

        # 获取原始字幕
        entries = []
        for idx in failed_indexes:
            entry = context.get_entry_by_source_index(idx)
            if entry:
                entries.append(entry)

        # 如果没有找到任何条目，记录警告
        if not entries and failed_indexes:
            logger.warning(
                f"无法找到失败的字幕条目，请求的索引: {failed_indexes}"
            )

        return entries

    def _build_prompt(self, context: JobContext) -> str:
        """构建提示词"""
        is_retry = context.retry_count > 0
        max_chars = context.max_chars

        if is_retry:
            # 重试模式：更严格的提示
            return self._build_retry_prompt(context)
        else:
            # 正常模式
            return self._build_normal_prompt(context)

    def _build_normal_prompt(self, context: JobContext) -> str:
        """构建正常模式提示词"""
        max_chars = context.max_chars

        return f"""你是字幕断句助手。请将超过{max_chars}字的字幕断句。

## 核心规则（必须严格遵守）
1. **每段不超过{max_chars}个有效字**（标点不算字数），这是硬性上限
2. **不得输出任何标点符号和空格**，只输出纯汉字和数字
3. **绝对不能拆散任何词语和词组**，必须按照词语边界断句

## 词语保护（最重要）
- 人名、称谓、地名等专有名词不能拆散（如：萧尘、韩将军、青云县）
- 普通词语也不能拆散（如：平民、百姓、军队、边界、居住、东西、父母）
- 「平民」不能拆成「平」「民」

## 断句要像人说话一样自然
1. 在主语后断开：「我有八十八个朋友」→「我有」「八十八个朋友」
2. 在连词、转折处断开：但是、所以、可是、然后
3. 在语气词后断开：啊、呢、吧、嘛（语气词跟前面的内容一起）
4. 不能以虚词开头：的、了、是、在、把、被、得、地、着、过等必须跟在前面的词后面

## 输出格式
只返回JSON：{{"corrections":[{{"subtitle_index":数字,"segments":["段1","段2"]}}]}}"""

    def _build_retry_prompt(self, context: JobContext) -> str:
        """构建重试模式提示词（更严格）"""
        max_chars = context.max_chars
        retry_count = context.retry_count
        violations = context.previous_violations

        prompt = f"""这是第 {retry_count} 次重试断句！

之前的断句结果仍有 {len(violations)} 段超过 {max_chars} 字。
请务必严格遵守以下规则：

## 【硬性规则 - 违反即为错误】
1. 每段不超过 {max_chars} 个有效字
2. 不得输出任何标点符号和空格
3. 只输出纯汉字和数字

## 【词语保护规则】
1. 人名、地名、称谓等专有名词绝对不能拆散
2. 普通词语（如：平民、百姓、军队）也不能拆散
3. 必须在词语边界处断句
4. 不能以虚词开头（的、了、是等必须跟在前面）

## 【上次失败的示例】"""

        # 添加失败示例
        for i, v in enumerate(violations[:3]):
            text = v.get("text", "")
            char_count = v.get("char_count", 0)
            prompt += f'\n\n错误示例："{text}"（{char_count}字）'
            prompt += f"\n-> 必须拆分为每段<={max_chars}字"

        prompt += """

## 【重要提示】
如果原文太长，可以拆分为更多段。宁可多拆几段，也不要超过字数限制。
请重新断句，确保每段都符合要求。

输出格式：{"corrections":[{"subtitle_index":数字,"segments":["段1","段2"]}]}"""

        return prompt

    def _batch_split(
        self,
        entries: list[SubtitleEntry],
        prompt: str,
        context: JobContext,
    ) -> dict[int, SubtitleCorrection]:
        """批量断句"""
        # 构建字幕列表
        subtitle_items = []
        for entry in entries:
            subtitle_items.append({
                "subtitle_index": entry.index,
                "timecode": entry.timecode,
                "text": entry.text,
                "effective_chars": effective_char_count(entry.text),
            })

        # 构建消息
        messages = [
            {"role": "system", "content": prompt},
            {
                "role": "user",
                "content": json.dumps(
                    {"subtitles": subtitle_items},
                    ensure_ascii=False,
                ),
            },
        ]

        # 调用AI
        parsed = self.call_ai_with_json(messages)

        # 解析结果
        corrections, errors = self._parse_corrections(
            parsed,
            valid_indexes={entry.index for entry in entries},
        )

        if errors:
            logger.warning(f"断句解析错误: {errors}")

        return corrections

    def _parse_corrections(
        self,
        payload: dict[str, Any],
        valid_indexes: set[int],
    ) -> tuple[dict[int, SubtitleCorrection], list[dict[str, Any]]]:
        """解析AI响应"""
        raw_items = payload.get("corrections", [])
        if not isinstance(raw_items, list):
            return {}, [{"error": "corrections must be a list"}]

        corrections: dict[int, SubtitleCorrection] = {}
        errors: list[dict[str, Any]] = []

        for raw in raw_items:
            if not isinstance(raw, dict):
                errors.append({"error": "correction must be an object"})
                continue

            try:
                subtitle_index = int(raw.get("subtitle_index"))
            except (TypeError, ValueError):
                errors.append({"error": "subtitle_index is invalid"})
                continue

            if subtitle_index not in valid_indexes:
                errors.append({
                    "subtitle_index": subtitle_index,
                    "error": "subtitle_index does not exist",
                })
                continue

            # 获取分段
            segments = raw.get("segments", [])
            if not isinstance(segments, list) or not segments:
                errors.append({
                    "subtitle_index": subtitle_index,
                    "error": "segments is empty",
                })
                continue

            # 清理分段
            clean_segments = [str(s).strip() for s in segments if str(s).strip()]
            if not clean_segments:
                errors.append({
                    "subtitle_index": subtitle_index,
                    "error": "all segments are empty after cleaning",
                })
                continue

            corrections[subtitle_index] = SubtitleCorrection.create(
                subtitle_index=subtitle_index,
                issue_types=["line_split"],
                original_text="",  # 将在execute中填充
                corrected_segments=clean_segments,
                reason="断句优化",
            )

        return corrections, errors

    def _validate_splits(
        self,
        corrections: dict[int, SubtitleCorrection],
        context: JobContext,
    ) -> ValidationResult:
        """本地验证断句结果"""
        violations = []

        for idx, correction in corrections.items():
            for segment in correction.corrected_segments:
                char_count = effective_char_count(segment)
                if char_count > context.max_chars:
                    violations.append({
                        "subtitle_index": idx,
                        "segment": segment,
                        "char_count": char_count,
                        "max_chars": context.max_chars,
                    })

        return ValidationResult(
            has_violations=len(violations) > 0,
            violations=violations,
        )
