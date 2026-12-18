# -*- coding: utf-8 -*-
"""
基础校对Agent - 字数检测、格式检查、明显错误识别

特点：无需AI，纯规则驱动，速度快
"""

from __future__ import annotations

import time
import logging
import re
from typing import Any

from ..subtitle import SubtitleEntry, effective_char_count, strip_subtitle_markup
from .base_agent import BaseAgent
from .models import AgentReport, JobContext
from .hotword_checker import HotwordChecker, HotwordMatch
from .models import AgentExecution, JobContext

logger = logging.getLogger(__name__)


class BasicAgent(BaseAgent):
    """
    基础校对Agent

    职责：
    1. 字数超限检测
    2. 格式问题检测（多余空格、全角/半角混用、HTML标签残留等）
    3. 明显错误识别（重复字、缺字等）
    4. 热词匹配（基于用户提供的热词列表）
    """

    def __init__(self, hotword_checker: HotwordChecker | None = None):
        super().__init__("basic", priority=1)
        self.hotword_checker = hotword_checker or HotwordChecker()

    def can_run(self, context: JobContext) -> bool:
        """基础Agent始终可以运行"""
        return context.config.enable_basic_agent

    def execute(self, context: JobContext) -> AgentReport:
        """执行基础校对"""
        execution = self.analyze(context)
        return execution.report

    def analyze(self, context: JobContext) -> AgentExecution:
        """在只读任务快照上执行基础分析。"""
        start_time = time.time()
        issues = []

        try:
            # 1. 字数超限检测
            length_issues = self._check_length_violations(context)
            issues.extend(length_issues)

            # 2. 格式问题检测
            format_issues = self._check_format_issues(context)
            issues.extend(format_issues)

            # 3. 明显错误识别
            obvious_issues = self._check_obvious_errors(context)
            issues.extend(obvious_issues)

            # 4. 热词匹配
            if context.hotwords:
                hotword_issues = self._check_hotwords(context)
                issues.extend(hotword_issues)

            # 生成报告
            elapsed_ms = int((time.time() - start_time) * 1000)
            report = AgentReport(
                agent_name=self.name,
                status="success",
                issues_found=len(issues),
                corrections_made=0,  # 基础Agent只检测，不修正
                execution_time_ms=elapsed_ms,
                details={
                    "length_violations": len(length_issues),
                    "format_issues": len(format_issues),
                    "obvious_errors": len(obvious_issues),
                },
            )

            logger.info(f"基础校对完成: 发现 {len(issues)} 个问题")
            return AgentExecution(
                report=report,
                issues=tuple(issues),
            )

        except Exception as exc:
            logger.error(f"基础校对失败: {exc}", exc_info=True)
            report = AgentReport(
                    agent_name=self.name,
                    status="failed",
                    details={"error": str(exc)},
            )
            return AgentExecution(report=report)

    def _check_length_violations(
        self, context: JobContext
    ) -> list[dict[str, Any]]:
        """检查字数超限"""
        issues = []

        for entry in context.entries:
            for line_number, line in enumerate(entry.lines, start=1):
                clean_line = strip_subtitle_markup(line)
                count = effective_char_count(clean_line)

                if count > context.max_chars:
                    issues.append({
                        "subtitle_index": entry.index,
                        "line_number": line_number,
                        "issue_type": "line_too_long",
                        "severity": "high",
                        "details": {
                            "text": clean_line,
                            "current_chars": count,
                            "max_chars": context.max_chars,
                            "timecode": entry.timecode,
                            "display_range": entry.display_range,
                        },
                        "suggestion": "needs_split",
                    })

        return issues

    def _check_format_issues(
        self, context: JobContext
    ) -> list[dict[str, Any]]:
        """检查格式问题"""
        issues = []

        for entry in context.entries:
            for line_number, line in enumerate(entry.lines, start=1):
                # 检查多余空格
                if "  " in line or "　" in line:
                    issues.append({
                        "subtitle_index": entry.index,
                        "line_number": line_number,
                        "issue_type": "extra_spaces",
                        "severity": "low",
                        "details": {"text": line},
                        "suggestion": "remove_spaces",
                    })

                # 检查HTML标签残留
                if re.search(r"<[^>]+>", line):
                    issues.append({
                        "subtitle_index": entry.index,
                        "line_number": line_number,
                        "issue_type": "html_tags",
                        "severity": "medium",
                        "details": {"text": line},
                        "suggestion": "strip_tags",
                    })

                # 检查全角/半角混用（数字和字母）
                if re.search(r"[0-9a-zA-Z]", line) and re.search(
                    r"[０-９ａ-ｚＡ-Ｚ]", line
                ):
                    issues.append({
                        "subtitle_index": entry.index,
                        "line_number": line_number,
                        "issue_type": "mixed_width",
                        "severity": "low",
                        "details": {"text": line},
                        "suggestion": "normalize_width",
                    })

        return issues

    def _check_obvious_errors(
        self, context: JobContext
    ) -> list[dict[str, Any]]:
        """检查明显错误"""
        issues = []

        for entry in context.entries:
            text = entry.text

            # 检查重复字（如"的的"）
            for char in "的了是在有不人这中大为上个国我以要他时来用们生到作地于出会":
                if char * 2 in text:
                    issues.append({
                        "subtitle_index": entry.index,
                        "issue_type": "repeated_char",
                        "severity": "medium",
                        "details": {
                            "text": text,
                            "char": char,
                            "position": text.index(char * 2),
                        },
                        "suggestion": "check_typo",
                    })

            # 检查连续标点
            if re.search(r"[，。！？、；：]{2,}", text):
                issues.append({
                    "subtitle_index": entry.index,
                    "issue_type": "consecutive_punctuation",
                    "severity": "medium",
                    "details": {"text": text},
                    "suggestion": "fix_punctuation",
                })

        return issues

    def _check_hotwords(
        self, context: JobContext
    ) -> list[dict[str, Any]]:
        """
        检查热词

        使用高级热词检测器，支持：
        1. 多音字处理
        2. 偏旁部首相似度
        3. 置信度评分
        """
        issues = []

        logger.debug(f"开始热词检测，热词数量: {len(context.hotwords)}")

        for entry in context.entries:
            text = entry.text

            # 使用热词检测器
            matches = self.hotword_checker.check_text(text, context.hotwords)

            for match in matches:
                issues.append({
                    "subtitle_index": entry.index,
                    "issue_type": "hotword_mismatch",
                    "severity": "high" if match.confidence == "high" else "medium",
                    "details": {
                        "text": text,
                        "found": match.found,
                        "expected": match.hotword,
                        "position": match.position,
                        "similarity": match.similarity,
                        "confidence": match.confidence,
                        "match_type": match.match_type,
                        "context": match.details.get("context", ""),
                    },
                    "suggestion": "check_hotword",
                })

        return issues
