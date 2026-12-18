# -*- coding: utf-8 -*-
"""
格式规范Agent - 输出标准化，数字转换，规则应用

特点：纯规则，无AI，保证输出一致性
"""

from __future__ import annotations

import time
import logging
from typing import Any

from ..subtitle import SubtitleEntry, effective_char_count, strip_subtitle_markup
from ..srt_writer import (
    build_corrected_srt,
    normalize_subtitle_output,
    apply_sensitive_rewrites,
    SubtitleCorrection,
)
from ..settings import RewriteRule
from .base_agent import BaseAgent
from .models import AgentReport, JobContext
from .models import AgentExecution, JobContext

logger = logging.getLogger(__name__)


class FormatterAgent(BaseAgent):
    """
    格式规范Agent

    职责：
    1. 字符标准化（Unicode NFKC、全角→半角）
    2. 标点处理（移除所有标点符号）
    3. 数字转中文
    4. 替换规则应用（敏感词替换）
    5. 生成修正版SRT

    注意：不进行强制切分，超长的交给SplitterAgent重试
    """

    def __init__(self):
        super().__init__("formatter", priority=1)

    def can_run(self, context: JobContext) -> bool:
        """格式Agent始终可以运行"""
        return context.config.enable_formatter_agent

    def format_output(
        self,
        context: JobContext,
        corrections: dict[int, SubtitleCorrection],
        *,
        force_split: bool = True,
    ) -> AgentExecution:
        """根据输入快照和已合并修正生成最终输出，不修改输入。

        force_split=False 时保留超长段（由 orchestrator 先走断句重试），
        force_split=True 时对仍超长的段按字数硬切作为兜底。
        """
        start_time = time.time()
        try:
            corrected_result = build_corrected_srt(
                list(context.entries),
                corrections,
                rewrite_rules=list(context.rewrite_rules),
                max_chars=context.max_chars,
                force_split=force_split,
            )
            violations = self._check_violations(corrected_result.subtitles, context)
            for subtitle in corrected_result.subtitles:
                flags = subtitle.setdefault("review_flags", [])
                if effective_char_count(subtitle.get("text", "")) > context.max_chars:
                    if "line_too_long" not in flags:
                        flags.append("line_too_long")

            report = AgentReport(
                agent_name=self.name,
                status="success",
                issues_found=len(violations),
                corrections_made=len(corrections),
                execution_time_ms=int((time.time() - start_time) * 1000),
                details={
                    "total_subtitles": len(corrected_result.subtitles),
                    "corrections_applied": len(corrections),
                    "violations_remaining": len(violations),
                },
                warnings=(
                    [f"{len(violations)} 段仍超长，需要SplitterAgent重试"]
                    if violations else []
                ),
            )
            return AgentExecution(
                report=report,
                metadata={
                    "corrected_srt": corrected_result.srt_text,
                    "subtitles": corrected_result.subtitles,
                    "violations": violations,
                },
            )
        except Exception as exc:
            logger.error(f"格式规范失败: {exc}", exc_info=True)
            return AgentExecution(report=AgentReport(
                agent_name=self.name,
                status="failed",
                details={"error": str(exc)},
            ))

    def execute(self, context: JobContext) -> AgentReport:
        """执行格式规范"""
        return self.format_output(
            context,
            context.corrections,
        ).report

    def _check_violations(
        self,
        subtitles: list[dict[str, Any]],
        context: JobContext,
    ) -> list[dict[str, Any]]:
        """检查是否有仍超长的字幕（不强制切分）"""
        violations = []

        for subtitle in subtitles:
            text = subtitle.get("text", "")
            char_count = effective_char_count(text)

            if char_count > context.max_chars:
                violations.append({
                    "subtitle_index": subtitle.get("index"),
                    "source_index": subtitle.get("source_subtitle_index"),
                    "text": text,
                    "char_count": char_count,
                    "max_chars": context.max_chars,
                })

        return violations
