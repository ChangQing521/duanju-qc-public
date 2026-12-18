# -*- coding: utf-8 -*-
"""Pipeline / Stage 框架：把 Orchestrator 的阶段编排从 God Class 中拆出。

每个 Stage 是一个独立可测试的步骤；Pipeline 负责按序执行、收集报告、
把进度回调给外层 Job 系统。
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field, replace
from typing import Any, Callable

from .models import AgentExecution, AgentReport, JobContext, Proposal, Resolution

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[float, str], None]


@dataclass
class StageResult:
    """单个 Stage 的产出。"""

    context: JobContext
    execution: AgentExecution | None = None
    proposals: tuple[Proposal, ...] = ()
    issues: tuple[dict[str, Any], ...] = ()
    report: AgentReport | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


class Stage:
    """流水线阶段基类。子类只需实现 run()。"""

    name: str = "stage"

    def can_run(self, context: JobContext) -> bool:
        return True

    def run(self, context: JobContext) -> StageResult:
        raise NotImplementedError


class Pipeline:
    """按序执行 Stage 列表，收集报告与提案，并把进度回调给外层。"""

    def __init__(
        self,
        stages: list[Stage],
        *,
        progress_callback: ProgressCallback | None = None,
    ):
        self.stages = stages
        self.progress_callback = progress_callback

    def _report_progress(self, fraction: float, message: str) -> None:
        if self.progress_callback:
            try:
                self.progress_callback(max(0.0, min(1.0, fraction)), message)
            except Exception:
                pass  # 进度回调不影响主流程

    def run(self, context: JobContext) -> StageResult:
        """顺序执行所有 Stage，返回最终 StageResult。

        合并所有 Stage 的 proposals 到一个列表，metadata 逐层叠加。
        被 can_run 跳过的 Stage 不计入分母。
        """
        runnable = [s for s in self.stages if s.can_run(context)]
        total = max(len(runnable), 1)

        all_proposals: list[Proposal] = []
        all_issues: list[dict[str, Any]] = []
        reports: dict[str, AgentReport] = {}
        metadata: dict[str, Any] = {}
        current = context

        for i, stage in enumerate(runnable):
            self._report_progress(i / total, f"开始 {stage.name}")
            t0 = time.time()
            try:
                result = stage.run(current)
            except Exception as exc:
                logger.error("Stage %s 执行失败: %s", stage.name, exc, exc_info=True)
                reports[stage.name] = AgentReport(
                    agent_name=stage.name,
                    status="failed",
                    details={"error": str(exc)},
                    execution_time_ms=int((time.time() - t0) * 1000),
                )
                continue

            current = result.context
            if result.report:
                reports[stage.name] = result.report
            if result.execution:
                reports[stage.name] = result.execution.report
            all_proposals.extend(result.proposals)
            all_issues.extend(result.issues)
            metadata.update(result.metadata)
            self._report_progress((i + 1) / total, f"完成 {stage.name}")

        metadata["stage_reports"] = reports
        return StageResult(
            context=current,
            proposals=tuple(all_proposals),
            issues=tuple(all_issues),
            metadata=metadata,
        )
