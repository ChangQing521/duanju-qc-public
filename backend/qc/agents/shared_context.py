# -*- coding: utf-8 -*-
"""
共享上下文 - Agent间共享的状态和数据
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
import time
import threading

from ..subtitle import SubtitleEntry, effective_char_count
from ..srt_writer import SubtitleCorrection
from ..settings import DeepSeekSettings, RewriteRule
from .models import AgentReport
from .config import AgentConfig


@dataclass
class ValidationResult:
    """验证结果"""
    has_violations: bool = False
    violations: list[dict[str, Any]] = field(default_factory=list)


# AgentReport 已迁入 models.py，此处 re-export 保持向后兼容
from .models import AgentReport  # noqa: F401


class SharedContext:
    """
    Agent间共享的上下文

    包含：
    - 输入数据（字幕、剧本等）
    - 配置参数
    - Agent输出结果
    - 重试状态

    注意：此类是线程安全的，所有修改操作都使用锁保护
    """

    def __init__(
        self,
        entries: list[SubtitleEntry],
        script_text: str = "",
        max_chars: int = 9,
        rewrite_rules: list[RewriteRule] | None = None,
        hotwords: list[str] | None = None,
        config: AgentConfig | None = None,
        settings: DeepSeekSettings | None = None,
    ):
        # 输入数据
        self.entries: list[SubtitleEntry] = entries
        self.script_text: str = script_text
        self.max_chars: int = max_chars
        self.rewrite_rules: list[RewriteRule] = rewrite_rules or []
        self.hotwords: list[str] = hotwords or []
        self.config: AgentConfig = config or AgentConfig()
        self.settings: DeepSeekSettings = settings or DeepSeekSettings()

        # 提取的热词（由HotwordExtractorAgent填充）
        self.extracted_hotwords: list[str] = []

        # 剧本分析结果（由SemanticAgent填充）
        self.script_analysis: dict[str, Any] = {
            "characters": [],  # 人名列表
            "locations": [],   # 地名列表
            "plot_summary": "",  # 剧情摘要
        }

        # Agent输出
        self.basic_issues: list[dict[str, Any]] = []
        self.semantic_corrections: dict[int, SubtitleCorrection] = {}
        self.split_results: dict[int, SubtitleCorrection] = {}
        self.validation_results: dict[str, Any] = {}

        # 最终输出
        self.corrections: dict[int, SubtitleCorrection] = {}
        self.corrected_subtitles: list[dict[str, Any]] = []
        self.corrected_srt: str = ""

        # 重试相关
        self.retry_count: int = 0
        self.stricter_mode: bool = False
        self.previous_violations: list[dict[str, Any]] = []
        self.retry_history: list[dict[str, Any]] = []

        # 统计信息
        self.statistics: dict[str, Any] = {
            "total_processed": len(entries),
            "corrections_made": 0,
            "conflicts_resolved": 0,
            "retries": 0,
        }

        # Agent报告
        self.agent_reports: dict[str, AgentReport] = {}

        # 时间戳
        self.created_at: float = time.time()
        self.completed_at: float | None = None

        # 线程锁 - 保护共享状态
        self._lock = threading.Lock()

        # 构建索引映射，加速查找
        self._entry_index_map: dict[int, SubtitleEntry] = {
            entry.index: entry for entry in entries
        }
        # 构建位置映射，加速get_context_window
        self._entry_position_map: dict[int, int] = {
            entry.index: i for i, entry in enumerate(entries)
        }

        # 跟踪每个correction的来源（用于优先级判断）
        self._correction_sources: dict[int, str] = {}

    def get_entry_by_index(self, index: int) -> SubtitleEntry | None:
        """根据索引获取字幕（O(1)复杂度）"""
        return self._entry_index_map.get(index)

    def get_entry_by_source_index(self, source_index: int) -> SubtitleEntry | None:
        """根据源索引获取原始字幕（别名方法）"""
        return self.get_entry_by_index(source_index)

    def get_context_window(self, index: int, window: int | None = None) -> list[SubtitleEntry]:
        """获取上下文窗口"""
        if window is None:
            window = self.config.context_window

        # 使用位置映射快速查找（O(1)）
        target_pos = self._entry_position_map.get(index)

        if target_pos is None:
            return []

        start = max(0, target_pos - window)
        end = min(len(self.entries), target_pos + window + 1)
        return self.entries[start:end]

    def add_correction(
        self,
        subtitle_index: int,
        correction: SubtitleCorrection,
        source_agent: str,
    ) -> bool:
        """
        添加修正，处理冲突（线程安全）

        返回：True表示新增，False表示被拒绝或替换
        """
        with self._lock:
            if subtitle_index in self.corrections:
                existing = self.corrections[subtitle_index]
                # 冲突解决：按优先级和置信度
                if self._should_replace(existing, correction, source_agent):
                    self.corrections[subtitle_index] = correction
                    self._correction_sources[subtitle_index] = source_agent
                    self.statistics["conflicts_resolved"] += 1
                    return True
                return False

            self.corrections[subtitle_index] = correction
            self._correction_sources[subtitle_index] = source_agent
            self.statistics["corrections_made"] += 1
            return True

    def _should_replace(
        self,
        existing: SubtitleCorrection,
        new: SubtitleCorrection,
        new_source: str,
    ) -> bool:
        """判断是否应该替换现有修正"""
        # 优先级：validator > semantic > splitter > basic
        priority_map = {
            "validator": 4,
            "semantic": 3,
            "splitter": 2,
            "basic": 1,
        }

        # 从_correction_sources获取现有correction的来源
        existing_source = self._correction_sources.get(existing.subtitle_index, "basic")
        existing_priority = priority_map.get(existing_source, 1)
        new_priority = priority_map.get(new_source, 1)

        return new_priority > existing_priority

    def update_corrections(
        self,
        corrections: dict[int, SubtitleCorrection],
        source: str,
    ) -> None:
        """批量更新修正（线程安全）"""
        with self._lock:
            for idx, correction in corrections.items():
                # 创建新的correction对象
                # 注意：SubtitleCorrection是frozen的，不能直接修改
                new_correction = SubtitleCorrection.create(
                    subtitle_index=correction.subtitle_index,
                    issue_types=correction.issue_types,
                    original_text=correction.original_text,
                    corrected_segments=correction.corrected_segments,
                    reason=correction.reason,
                )
                # 直接调用内部方法，避免重复加锁
                if idx in self.corrections:
                    existing = self.corrections[idx]
                    if self._should_replace(existing, new_correction, source):
                        self.corrections[idx] = new_correction
                        self._correction_sources[idx] = source
                        self.statistics["conflicts_resolved"] += 1
                else:
                    self.corrections[idx] = new_correction
                    self._correction_sources[idx] = source
                    self.statistics["corrections_made"] += 1

    def mark_for_review(self, subtitle_index: int) -> None:
        """标记字幕需要人工复核（线程安全）"""
        with self._lock:
            for subtitle in self.corrected_subtitles:
                # 使用source_subtitle_index进行匹配
                if subtitle.get("source_subtitle_index") == subtitle_index:
                    if "review_flags" not in subtitle:
                        subtitle["review_flags"] = []
                    if "needs_review" not in subtitle["review_flags"]:
                        subtitle["review_flags"].append("needs_review")

    def add_retry_record(self, violations: list[dict[str, Any]]) -> None:
        """添加重试记录（线程安全）"""
        with self._lock:
            self.retry_history.append({
                "retry_count": self.retry_count,
                "violations_count": len(violations),
                "timestamp": time.time(),
            })
            self.statistics["retries"] = self.retry_count

    def set_agent_report(self, agent_name: str, report: AgentReport) -> None:
        """设置Agent报告（线程安全）"""
        with self._lock:
            self.agent_reports[agent_name] = report

    def set_output(
        self,
        corrected_srt: str | None = None,
        corrected_subtitles: list[dict[str, Any]] | None = None,
    ) -> None:
        """设置最终输出（线程安全）"""
        with self._lock:
            if corrected_srt is not None:
                self.corrected_srt = corrected_srt
            if corrected_subtitles is not None:
                self.corrected_subtitles = corrected_subtitles

    def complete(self) -> None:
        """标记处理完成（线程安全）"""
        with self._lock:
            self.completed_at = time.time()

    @property
    def processing_time_ms(self) -> int:
        """处理耗时（毫秒）"""
        if self.completed_at is None:
            return int((time.time() - self.created_at) * 1000)
        return int((self.completed_at - self.created_at) * 1000)

    def to_dict(self) -> dict[str, Any]:
        """转换为字典（用于序列化）"""
        with self._lock:
            return {
                "entries_count": len(self.entries),
                "script_text_length": len(self.script_text),
                "max_chars": self.max_chars,
                "corrections_count": len(self.corrections),
                "retry_count": self.retry_count,
                "statistics": self.statistics.copy(),
                "agent_reports": {
                    name: {
                        "status": report.status,
                        "issues_found": report.issues_found,
                        "corrections_made": report.corrections_made,
                        "execution_time_ms": report.execution_time_ms,
                    }
                    for name, report in self.agent_reports.items()
                },
                "processing_time_ms": self.processing_time_ms,
            }
