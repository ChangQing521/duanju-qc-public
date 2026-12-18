# -*- coding: utf-8 -*-
"""
语义校对Agent - 对照剧本检查错字、专名错误、语义不通

特点：需要AI，上下文感知，准确率高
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
from .models import AgentReport, JobContext
from .models import AgentExecution, JobContext, Proposal

logger = logging.getLogger(__name__)


class SemanticAgent(AIAgent):
    """
    语义校对Agent

    创新点：上下文窗口机制
    - 传统方式：只发送单条字幕给AI，缺少上下文，容易误判
    - 改进方式：发送目标字幕 + 前后N条字幕，AI能理解语境
    """

    def __init__(self, **kwargs):
        super().__init__("semantic", priority=3, **kwargs)

    def can_run(self, context: JobContext) -> bool:
        """需要配置AI才能运行"""
        return context.config.enable_semantic_agent and context.settings.configured

    def execute(self, context: JobContext) -> AgentReport:
        """执行语义校对"""
        execution = self.propose(context)
        return execution.report

    def propose(self, context: JobContext) -> AgentExecution:
        """从只读输入快照生成语义校对提案。"""
        start_time = time.time()

        try:
            # 1. 构建上下文窗口
            entries_with_context = self._build_context_windows(context)

            # 2. 批量发送给AI
            corrections = self._batch_proofread(entries_with_context, context)

            # 生成报告
            elapsed_ms = int((time.time() - start_time) * 1000)
            report = AgentReport(
                agent_name=self.name,
                status="success",
                issues_found=len(corrections),
                corrections_made=len(corrections),
                execution_time_ms=elapsed_ms,
                details={
                    "entries_processed": len(context.entries),
                    "corrections": len(corrections),
                },
            )

            logger.info(f"语义校对完成: 修正 {len(corrections)} 条字幕")
            proposals = tuple(
                Proposal.from_correction(
                    correction,
                    agent=self.name,
                    confidence=0.8,
                )
                for correction in corrections.values()
            )
            return AgentExecution(report=report, proposals=proposals)

        except DeepSeekError as exc:
            logger.error(f"语义校对AI调用失败: {exc}")
            # 重新抛出，由 orchestrator 决定是否请求用户确认重试
            raise
        except Exception as exc:
            logger.error(f"语义校对失败: {exc}", exc_info=True)
            report = AgentReport(
                agent_name=self.name,
                status="failed",
                details={"error": str(exc)},
            )
            return AgentExecution(report=report)

    def _build_context_windows(
        self, context: JobContext
    ) -> list[dict[str, Any]]:
        """为每条字幕构建上下文窗口"""
        entries = context.entries
        window_size = context.config.context_window
        result = []

        for i, entry in enumerate(entries):
            # 获取上下文窗口
            start = max(0, i - window_size)
            end = min(len(entries), i + window_size + 1)
            window = entries[start:end]

            # 标记目标字幕在窗口中的位置
            target_pos = i - start

            result.append({
                "entry": entry,
                "window": window,
                "target_pos": target_pos,
                "window_range": (start, end),
            })

        return result

    def _batch_proofread(
        self,
        entries_with_context: list[dict[str, Any]],
        context: JobContext,
    ) -> dict[int, SubtitleCorrection]:
        """批量校对"""
        from concurrent.futures import ThreadPoolExecutor, as_completed

        corrections: dict[int, SubtitleCorrection] = {}
        batch_size = context.config.batch_size

        # 分批
        batches = [
            entries_with_context[i : i + batch_size]
            for i in range(0, len(entries_with_context), batch_size)
        ]

        if len(batches) <= 1:
            # 单批次直接处理
            for batch in batches:
                result = self._proofread_batch(batch, context)
                corrections.update(result)
        else:
            # 多批次并行
            max_workers = min(len(batches), context.config.max_ai_workers)
            with ThreadPoolExecutor(max_workers=max_workers) as pool:
                future_to_batch = {
                    pool.submit(self._proofread_batch, batch, context): i
                    for i, batch in enumerate(batches)
                }

                for future in as_completed(future_to_batch):
                    try:
                        result = future.result()
                        corrections.update(result)
                    except DeepSeekError:
                        # AI 失败：重新抛出，交由 propose → orchestrator 触发用户确认重试
                        raise
                    except Exception as exc:
                        logger.error(f"批次处理失败: {exc}")

        return corrections

    def _proofread_batch(
        self,
        batch: list[dict[str, Any]],
        context: JobContext,
    ) -> dict[int, SubtitleCorrection]:
        """处理一批字幕"""
        # 构建消息
        messages = self._build_messages(batch, context)

        # 调用AI
        parsed = self.call_ai_with_json(messages)

        # 解析结果
        corrections, errors = self._parse_corrections(
            parsed,
            valid_indexes={item["entry"].index for item in batch},
        )

        if errors:
            logger.warning(f"语义校对解析错误: {errors}")

        return corrections

    def _build_messages(
        self,
        batch: list[dict[str, Any]],
        context: JobContext,
    ) -> list[dict[str, str]]:
        """构建AI消息"""

        # 构建字幕列表（带上下文标记）
        subtitle_items = []
        for item in batch:
            entry = item["entry"]
            window = item["window"]
            target_pos = item["target_pos"]

            # 构建上下文显示
            context_lines = []
            for j, ctx_entry in enumerate(window):
                marker = "【目标】" if j == target_pos else ""
                context_lines.append(
                    f"{marker}[{ctx_entry.index}] {ctx_entry.text}"
                )

            subtitle_items.append({
                "subtitle_index": entry.index,
                "timecode": entry.timecode,
                "text": entry.text,
                "effective_chars": effective_char_count(entry.text),
                "context": "\n".join(context_lines),
            })

        # 构建用户消息
        user_payload = {
            "subtitle_rules": {
                "max_effective_chars_per_segment": context.max_chars,
            },
            "script_text": context.script_text,
            "subtitles": subtitle_items,
        }
        valid_indexes = ", ".join(str(item["subtitle_index"]) for item in subtitle_items)

        # 系统提示词
        system_prompt = f"""你是短剧字幕校对助手。请对照剧本检查字幕中的错误。

## 校对任务
1. 检查错字（同音字、形近字误识别）
2. 检查人名、地名、专有名词是否与剧本一致
3. 检查语义是否通顺
4. 【重要】检查代词使用是否正确（他/她）

## 上下文理解
每条字幕都附带了上下文（前后几条字幕），请结合上下文理解语境：
- 【目标】标记的是当前需要检查的字幕
- 上下文帮助理解剧情和人物关系
- 同一个人名在上下文中应该保持一致

## 代词校对规则（重要）
- 根据上下文推断当前角色的性别
- 男性角色使用"他"，女性角色使用"她"
- 如果无法确定性别，保持原文不修改
- 代词错误的issue_type为"pronoun_error"

## 判断规则
1. 只在剧本提供充分依据时修正，不新增剧情
2. 如果字幕与剧本意思一致但用词不同，不要修正
3. 常见错字如"早以"应为"早已"、"在见"应为"再见"等要修正
4. 人名必须与剧本完全一致
5. 代词必须与角色性别匹配

## 输出格式
只返回JSON对象：
{{
  "corrections": [
    {{
      "subtitle_index": 数字,
      "issue_types": ["typo"或"name_error"或"pronoun_error"],
      "original_text": "原字幕",
      "corrected_text": "修正后文本",
      "reason": "修改依据（引用剧本原文或角色性别信息）"
    }}
  ]
}}
如果某条字幕无需修正，不要出现在corrections中。"""

        system_prompt += (
            "\n\n## 本批次编号约束\n"
            f"只能为以下字幕编号返回 corrections：{valid_indexes}。"
            "上下文中出现的其他编号仅用于理解，绝不能出现在 corrections 中。"
        )

        return [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
        ]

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

            # 获取修正文本
            corrected_text = raw.get("corrected_text", "")
            if not corrected_text:
                errors.append({
                    "subtitle_index": subtitle_index,
                    "error": "corrected_text is empty",
                })
                continue

            # 获取问题类型
            issue_types = raw.get("issue_types", [])
            if not isinstance(issue_types, list) or not issue_types:
                issue_types = ["typo"]

            corrections[subtitle_index] = SubtitleCorrection.create(
                subtitle_index=subtitle_index,
                issue_types=[str(item) for item in issue_types],
                original_text=str(raw.get("original_text") or ""),
                corrected_segments=[corrected_text.strip()],
                reason=str(raw.get("reason") or ""),
            )

        return corrections, errors
