# -*- coding: utf-8 -*-
"""Agent 契约层：统一接口协议，消除 v1 SharedContext 与 v2 JobContext 的分裂。

所有 Agent 只依赖本模块的 Protocol 和 models.JobContext，
不再引用 shared_context.SharedContext。
"""
from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from .models import AgentExecution, AgentReport, JobContext


# ── 可选进度回调 ──

ProgressCallback = Any  # Callable[[float, str], None]


# ── AI 客户端抽象 ──

@runtime_checkable
class ChatClient(Protocol):
    """与具体 Provider 解耦的最小对话接口。"""

    def complete(
        self,
        messages: list[dict[str, str]],
        *,
        timeout: float | None = None,
    ) -> str: ...


# ── Agent 协议 ──

@runtime_checkable
class Agent(Protocol):
    """所有只读分析 / 提案 Agent 的统一契约。"""

    name: str

    def can_run(self, context: JobContext) -> bool: ...


@runtime_checkable
class ProposalAgent(Protocol):
    """产出 Proposal 的 Agent（语义校对、断句等）。"""

    name: str

    def can_run(self, context: JobContext) -> bool: ...

    def propose(self, context: JobContext) -> AgentExecution: ...


@runtime_checkable
class AnalysisAgent(Protocol):
    """只产出 issues 的 Agent（基础校对）。"""

    name: str

    def can_run(self, context: JobContext) -> bool: ...

    def analyze(self, context: JobContext) -> AgentExecution: ...


@runtime_checkable
class ValidationAgent(Protocol):
    """对合并结果做二次裁决的 Agent。"""

    name: str

    def can_run(self, context: JobContext) -> bool: ...

    def validate(
        self,
        context: JobContext,
        corrections: dict[int, Any],
    ) -> tuple[list[Any], AgentReport]: ...


@runtime_checkable
class ExtractionAgent(Protocol):
    """从剧本提取信息（热词）的 Agent。"""

    name: str

    def can_run(self, context: JobContext) -> bool: ...

    def extract(self, context: JobContext) -> tuple[AgentExecution, list[str]]: ...


__all__ = [
    "Agent",
    "AgentExecution",
    "AgentReport",
    "AnalysisAgent",
    "ChatClient",
    "ExtractionAgent",
    "JobContext",
    "ProgressCallback",
    "ProposalAgent",
    "ValidationAgent",
]
