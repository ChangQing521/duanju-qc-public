# -*- coding: utf-8 -*-
"""把现有 Agent 包装为 Pipeline Stage。

每个 Stage 只做一件事：调用对应 Agent 的方法，把结果转成 StageResult。
Orchestrator 不再直接编排 Agent，而是编排 Stage。
"""
from __future__ import annotations

import logging
from typing import Any

from .models import AgentExecution, AgentReport, JobContext, Proposal
from .pipeline import Stage, StageResult

logger = logging.getLogger(__name__)


class HotwordExtractionStage(Stage):
    """Phase 0a: 从剧本提取热词，写回 context.hotwords。"""

    name = "hotword_extractor"

    def __init__(self, agent):
        self.agent = agent

    def can_run(self, context: JobContext) -> bool:
        return not context.hotwords and self.agent.can_run(context)

    def run(self, context: JobContext) -> StageResult:
        execution, extracted = self.agent.extract(context)
        new_context = context
        if extracted:
            from dataclasses import replace
            new_context = replace(context, hotwords=tuple(extracted))
        return StageResult(
            context=new_context,
            execution=execution,
            report=execution.report,
            metadata={"extracted_hotwords": extracted},
        )


class BasicAnalysisStage(Stage):
    """Phase 1: 规则分析（字数/格式/热词相似度），产出 issues。"""

    name = "basic"

    def __init__(self, agent):
        self.agent = agent

    def can_run(self, context: JobContext) -> bool:
        return self.agent.can_run(context)

    def run(self, context: JobContext) -> StageResult:
        execution = self.agent.analyze(context)
        return StageResult(
            context=context,
            execution=execution,
            report=execution.report,
            issues=execution.issues,
        )


class ProposalStage(Stage):
    """Phase 2: 单个提案 Agent（Semantic / Splitter）。"""

    def __init__(self, agent, name: str | None = None):
        self.agent = agent
        self.name = name or agent.name

    def can_run(self, context: JobContext) -> bool:
        return self.agent.can_run(context)

    def run(self, context: JobContext) -> StageResult:
        execution = self.agent.propose(context)
        return StageResult(
            context=context,
            execution=execution,
            report=execution.report,
            proposals=execution.proposals,
        )


class ValidationStage(Stage):
    """Phase 3: 对合并后的 corrections 做二次裁决。"""

    name = "validator"

    def __init__(self, agent, resolver):
        self.agent = agent
        self.resolver = resolver

    def can_run(self, context: JobContext) -> bool:
        return self.agent.can_run(context)

    def run(self, context: JobContext) -> StageResult:
        # ValidationStage 需要当前 resolution —— 由 Orchestrator 通过
        # metadata 传入。这里只是占位；Orchestrator 会直接调用 agent。
        raise RuntimeError("ValidationStage 由 Orchestrator 直接驱动，不走 Pipeline.run")


__all__ = [
    "BasicAnalysisStage",
    "HotwordExtractionStage",
    "ParallelProposalStage",
    "ProposalStage",
    "ValidationStage",
]

class ParallelProposalStage(Stage):
    """Phase 2: 在同一快照上并发运行多个提案 Agent。"""

    name = "proposals"

    def __init__(self, agents: dict[str, Any]):
        self.agents = agents  # name -> agent with .propose()

    def can_run(self, context: JobContext) -> bool:
        return any(a.can_run(context) for a in self.agents.values())

    def run(self, context: JobContext) -> StageResult:
        from concurrent.futures import ThreadPoolExecutor, as_completed
        runnable = {n: a for n, a in self.agents.items() if a.can_run(context)}
        if not runnable:
            return StageResult(context=context)
        proposals: list[Proposal] = []
        reports: dict[str, AgentReport] = {}
        with ThreadPoolExecutor(max_workers=len(runnable)) as pool:
            futures = {pool.submit(a.propose, context): n for n, a in runnable.items()}
            for future in as_completed(futures):
                name = futures[future]
                try:
                    execution = future.result()
                    proposals.extend(execution.proposals)
                    reports[name] = execution.report
                except Exception as exc:
                    logger.error("Proposal %s failed: %s", name, exc, exc_info=True)
                    reports[name] = AgentReport(
                        agent_name=name, status="failed", details={"error": str(exc)}
                    )
        return StageResult(
            context=context,
            proposals=tuple(proposals),
            metadata={"proposal_reports": reports},
        )

