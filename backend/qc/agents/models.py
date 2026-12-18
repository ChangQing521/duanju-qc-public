# -*- coding: utf-8 -*-
"""Agent v2 的不可变任务、提案和结果模型。"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any, Literal

from ..settings import DeepSeekSettings, RewriteRule
from ..srt_writer import SubtitleCorrection
from ..subtitle import SubtitleEntry
from .config import AgentConfig


@dataclass
class AgentReport:
    """Agent 执行报告（从 shared_context 迁入，解除对 SharedContext 的依赖）。"""
    agent_name: str = ""
    status: str = "pending"  # pending, success, partial, failed
    issues_found: int = 0
    corrections_made: int = 0
    execution_time_ms: int = 0
    details: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


ProofreadStatus = Literal["success", "partial", "failed"]


@dataclass(frozen=True)
class JobContext:
    """单次任务的只读输入快照。"""

    entries: tuple[SubtitleEntry, ...]
    script_text: str = ""
    max_chars: int = 9
    rewrite_rules: tuple[RewriteRule, ...] = ()
    hotwords: tuple[str, ...] = ()
    config: AgentConfig = field(default_factory=AgentConfig)
    settings: DeepSeekSettings = field(default_factory=DeepSeekSettings)
    task_id: str = ""
    retry_count: int = 0
    previous_violations: tuple[dict[str, Any], ...] = ()

    @classmethod
    def create(
        cls,
        entries: list[SubtitleEntry] | tuple[SubtitleEntry, ...],
        *,
        script_text: str = "",
        max_chars: int = 9,
        rewrite_rules: list[RewriteRule] | None = None,
        hotwords: list[str] | None = None,
        config: AgentConfig | None = None,
        settings: DeepSeekSettings | None = None,
        task_id: str = "",
    ) -> "JobContext":
        return cls(
            entries=tuple(entries),
            script_text=script_text,
            max_chars=max_chars,
            rewrite_rules=tuple(rewrite_rules or ()),
            hotwords=tuple(hotwords or ()),
            config=config or AgentConfig(),
            settings=settings or DeepSeekSettings(),
            task_id=task_id,
        )

    def get_entry_by_index(self, index: int) -> SubtitleEntry | None:
        return next((entry for entry in self.entries if entry.index == index), None)

    def get_entry_by_source_index(self, source_index: int) -> SubtitleEntry | None:
        return self.get_entry_by_index(source_index)

    def get_context_window(self, index: int, window: int | None = None) -> list[SubtitleEntry]:
        window = self.config.context_window if window is None else window
        position = next((i for i, entry in enumerate(self.entries) if entry.index == index), None)
        if position is None:
            return []
        return list(self.entries[max(0, position - window):position + window + 1])

    def for_retry(self, violations: list[dict[str, Any]], retry_count: int) -> "JobContext":
        return replace(
            self,
            retry_count=retry_count,
            previous_violations=tuple(dict(item) for item in violations),
        )


@dataclass(frozen=True)
class Proposal:
    """Agent 对单条字幕提出的不可变修改建议。"""

    source_index: int
    agent: str
    issue_types: tuple[str, ...]
    original_text: str
    corrected_segments: tuple[str, ...]
    reason: str = ""
    confidence: float = 0.0
    version: int = 1

    @classmethod
    def from_correction(
        cls,
        correction: SubtitleCorrection,
        *,
        agent: str,
        confidence: float = 0.0,
        version: int = 1,
    ) -> "Proposal":
        return cls(
            source_index=correction.subtitle_index,
            agent=agent,
            issue_types=tuple(correction.issue_types),
            original_text=correction.original_text,
            corrected_segments=tuple(correction.corrected_segments),
            reason=correction.reason,
            confidence=max(0.0, min(1.0, float(confidence))),
            version=version,
        )

    def to_correction(self) -> SubtitleCorrection:
        return SubtitleCorrection.create(
            subtitle_index=self.source_index,
            issue_types=self.issue_types,
            original_text=self.original_text,
            corrected_segments=self.corrected_segments,
            reason=self.reason,
        )


@dataclass(frozen=True)
class AgentExecution:
    """Agent 的纯输出：报告、提案和附加诊断。"""

    report: Any
    proposals: tuple[Proposal, ...] = ()
    issues: tuple[dict[str, Any], ...] = ()
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ValidationDecision:
    source_index: int
    status: Literal["passed", "rejected", "modified"]
    reason: str = ""
    segments: tuple[str, ...] = ()


@dataclass(frozen=True)
class Resolution:
    corrections: dict[int, SubtitleCorrection]
    sources: dict[int, str]
    conflicts_resolved: int = 0
    review_flags: tuple[int, ...] = ()


@dataclass(frozen=True)
class ProofreadResult:
    """对 API 和前端公开的 v2 结果。"""

    schema_version: str
    status: ProofreadStatus
    corrected_srt: str
    subtitles: list[dict[str, Any]]
    corrections: list[dict[str, Any]]
    diagnostics: dict[str, Any]
    error: dict[str, Any] | None = None
    task_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "status": self.status,
            "corrected_srt": self.corrected_srt,
            "subtitles": self.subtitles,
            "corrections": self.corrections,
            "diagnostics": self.diagnostics,
            "error": self.error,
            "task_id": self.task_id,
        }

@dataclass
class ValidationResult:
    """验证结果（从 shared_context 迁入）。"""
    has_violations: bool = False
    violations: list[dict[str, Any]] = field(default_factory=list)

