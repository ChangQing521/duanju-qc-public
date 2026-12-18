# -*- coding: utf-8 -*-
"""Agent v2 协调器：基于 Pipeline/Stage 框架编排，支持进度上报。

相比旧版改动：
- Phase 0/1 由 Pipeline 驱动，不再手写顺序
- Phase 2 使用 ParallelProposalStage 并发提案
- 新增 progress_callback 把阶段进度回传给 Job 系统
- AgentReport 从 models 导入，不再依赖 shared_context
"""
from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

from ..deepseek import DeepSeekClient, DeepSeekError
from ..settings import DeepSeekSettings, RewriteRule
from ..subtitle import parse_srt
from .basic_agent import BasicAgent
from .config import AgentConfig
from .formatter_agent import FormatterAgent
from .hotword_checker import create_checker_from_config
from .hotword_extractor import HotwordExtractorAgent
from .logger import agent_logger
from .models import AgentExecution, AgentReport, JobContext, ProofreadResult, Resolution
from .pipeline import Pipeline
from .resolver import ConflictResolver
from .semantic_agent import SemanticAgent
from .splitter_agent import SplitterAgent
from .stages import (
    BasicAnalysisStage,
    HotwordExtractionStage,
    ParallelProposalStage,
)
from .validator_agent import ValidatorAgent

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[float, str], None]


@dataclass
class _RunState:
    """Mutable bookkeeping shared across orchestration phases."""

    task_id: str
    started_at: float
    ai_calls_before: int
    reports: dict[str, AgentReport] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    all_proposals: list[Any] = field(default_factory=list)
    retry_history: list[dict[str, Any]] = field(default_factory=list)
    failed_agents: list[str] = field(default_factory=list)


class OrchestratorAgent:
    """字幕校对 v2 的唯一应用服务入口。"""

    def __init__(
        self,
        config: AgentConfig | None = None,
        settings: DeepSeekSettings | None = None,
        client: DeepSeekClient | None = None,
        confirmation_callback: Callable[[str, str, dict[str, Any]], bool] | None = None,
    ):
        self.config = config or AgentConfig()
        self.settings = settings or DeepSeekSettings()
        self.client = client or DeepSeekClient()
        self.confirmation_callback = confirmation_callback
        self.hotword_checker = create_checker_from_config({
            "dict_path": self.config.hotword_dict_path,
            "pinyin_weight": self.config.hotword_pinyin_weight,
            "radical_weight": self.config.hotword_radical_weight,
            "edit_weight": self.config.hotword_edit_weight,
            "high_threshold": self.config.hotword_high_threshold,
            "medium_threshold": self.config.hotword_medium_threshold,
            "low_threshold": self.config.hotword_low_threshold,
        })
        self.hotword_extractor = HotwordExtractorAgent(
            client=self.client, settings=self.settings, config=self.config,
        )
        self.basic_agent = BasicAgent(hotword_checker=self.hotword_checker)
        self.semantic_agent = SemanticAgent(
            client=self.client, settings=self.settings, config=self.config,
        )
        self.splitter_agent = SplitterAgent(
            client=self.client, settings=self.settings, config=self.config,
        )
        self.validator_agent = ValidatorAgent(
            client=self.client, settings=self.settings, config=self.config,
        )
        self.formatter_agent = FormatterAgent()
        self.resolver = ConflictResolver()

    # ── Pipeline 构建 ──

    def _build_prefix_stages(self, progress_callback: ProgressCallback | None) -> Pipeline:
        """Phase 0 + Phase 1：热词提取、规则分析。"""
        stages = [
            HotwordExtractionStage(self.hotword_extractor),
            BasicAnalysisStage(self.basic_agent),
        ]
        return Pipeline(stages, progress_callback=progress_callback)

    def _build_proposal_stages(self) -> ParallelProposalStage:
        """Phase 2：并发提案。"""
        agents = {
            "semantic": self.semantic_agent,
            "splitter": self.splitter_agent,
        }
        return ParallelProposalStage(agents)

    # ── 主流程 ──

    def process(
        self,
        srt_text: str,
        script_text: str = "",
        max_chars: int = 9,
        rewrite_rules: list[RewriteRule] | None = None,
        hotwords: list[str] | None = None,
        progress_callback: ProgressCallback | None = None,
    ) -> dict[str, Any]:
        """执行 v2 校对流程并返回 ProofreadResult v2。"""
        task_id = f"task_{uuid.uuid4().hex[:8]}"
        started_at = time.time()
        entries = parse_srt(srt_text)
        if not entries:
            return ProofreadResult(
                schema_version="2.0",
                status="failed",
                corrected_srt="",
                subtitles=[],
                corrections=[],
                diagnostics={"agent_reports": {}, "warnings": [], "needs_review": [], "metrics": {}},
                error={"code": "INVALID_SRT", "message": "无法解析SRT文件", "retryable": False},
                task_id=task_id,
            ).to_dict()

        context = JobContext.create(
            entries,
            script_text=script_text,
            max_chars=max_chars,
            rewrite_rules=rewrite_rules,
            hotwords=hotwords,
            config=self.config,
            settings=self.settings,
            task_id=task_id,
        )
        state = _RunState(
            task_id=task_id,
            started_at=started_at,
            ai_calls_before=self._ai_call_count(),
        )

        agent_logger.start_task(task_id, {
            "subtitle_count": len(entries),
            "script_text_length": len(script_text),
            "max_chars": max_chars,
            "hotwords_count": len(hotwords or []),
            "schema_version": "2.0",
        })

        def _progress(frac: float, msg: str) -> None:
            if progress_callback:
                try:
                    progress_callback(frac, msg)
                except Exception:
                    pass

        try:
            _progress(0.0, "开始分析")
            context = self._run_prefix(context, state, progress_callback)
            _progress(0.3, "规则分析完成")

            _progress(0.32, "语义校对与断句建议并行分析中")
            resolution = self._run_proposals(context, state)
            _progress(0.5, "提案完成")

            _progress(0.52, "正在验证并合并校对建议")
            resolution = self._run_validate(context, state, resolution)
            _progress(0.65, "验证完成")

            _progress(0.66, "正在格式化字幕并检查剩余超长内容")
            formatter_execution, resolution = self._run_format_and_retries(
                context, state, resolution, _progress,
            )
            result = self._build_result(context, state, formatter_execution, resolution)
            _progress(1.0, f"完成：{result['status']}")
            agent_logger.end_task(task_id, result["status"], result["diagnostics"]["metrics"])
            return result

        except Exception as exc:
            logger.error("Agent v2 处理失败: %s", exc, exc_info=True)
            agent_logger.log_error(task_id, "orchestrator", type(exc).__name__, str(exc))
            agent_logger.end_task(task_id, "failed")
            return ProofreadResult(
                schema_version="2.0",
                status="failed",
                corrected_srt="",
                subtitles=[],
                corrections=[],
                diagnostics={
                    "agent_reports": self._serialize_reports(state.reports),
                    "warnings": state.warnings,
                    "needs_review": [],
                    "retry_history": state.retry_history,
                    "metrics": {"processing_time_ms": int((time.time() - started_at) * 1000)},
                },
                error={"code": "PIPELINE_ERROR", "message": str(exc), "retryable": True},
                task_id=task_id,
            ).to_dict()

    # ── 阶段私有方法 ──

    def _run_prefix(
        self,
        context: JobContext,
        state: _RunState,
        progress_callback: ProgressCallback | None = None,
    ) -> JobContext:
        """Phase 0 + 1：热词提取、规则分析。"""
        prefix = self._build_prefix_stages(progress_callback)
        prefix_result = prefix.run(context)
        context = prefix_result.context
        for name, report in prefix_result.metadata.get("stage_reports", {}).items():
            state.reports[name] = report
            agent_logger.log_phase(state.task_id, name, report.status)
            if report.status == "failed":
                if name == "hotword_extractor":
                    state.warnings.append("热词提取失败，继续使用未提取热词的流程")
                else:
                    state.failed_agents.append(name)
                state.warnings.extend(report.warnings)
        return context

    def _run_proposals(self, context: JobContext, state: _RunState) -> Resolution:
        """Phase 2：并发提案后做冲突消解。"""
        executions = self._run_proposal_agents(context)
        for name, execution in executions.items():
            state.reports[name] = execution.report
            agent_logger.log_phase(state.task_id, name, execution.report.status)
            state.all_proposals.extend(execution.proposals)
            self._record_failure(name, execution, state.failed_agents, state.warnings)
        return self.resolver.resolve(state.all_proposals)

    def _run_validate(
        self,
        context: JobContext,
        state: _RunState,
        resolution: Resolution,
        *,
        label: str = "validator",
    ) -> Resolution:
        """Phase 3：验证并把决策合并回 resolution。"""
        if not self.validator_agent.can_run(context):
            return resolution
        decisions, report = self.validator_agent.validate(context, resolution.corrections)
        state.reports[label] = report
        agent_logger.log_phase(state.task_id, label, report.status)
        resolution = self.resolver.apply_validation(resolution, decisions)
        self._record_report_failure(label, report, state.failed_agents, state.warnings)
        return resolution

    def _run_format_and_retries(
        self,
        context: JobContext,
        state: _RunState,
        resolution: Resolution,
        progress: Callable[[float, str], None],
    ) -> tuple[AgentExecution, Resolution]:
        """Phase 4/5：格式化输出，并对超长字幕做断句重试。"""
        formatter_execution = self._format(context, resolution, force_split=False)
        state.reports["formatter"] = formatter_execution.report
        agent_logger.log_phase(state.task_id, "formatter", formatter_execution.report.status)
        self._record_failure("formatter", formatter_execution, state.failed_agents, state.warnings)

        for retry_count in range(1, self.config.max_split_retries + 1):
            if self._ai_call_count() - state.ai_calls_before >= self.config.max_ai_calls:
                state.warnings.append("已达到单任务 AI 调用预算，停止继续重试")
                break
            violations = formatter_execution.metadata.get("violations", [])
            if not violations or not self.splitter_agent.can_run(context):
                break

            progress(0.7 + 0.05 * retry_count, f"断句重试 #{retry_count}")
            retry_context = context.for_retry(violations, retry_count)
            try:
                retry_execution = self.splitter_agent.propose(retry_context)
            except DeepSeekError as exc:
                state.warnings.append(f"断句重试 AI 连接失败: {exc}")
                break
            split_name = f"splitter_retry_{retry_count}"
            state.reports[split_name] = retry_execution.report
            agent_logger.log_phase(state.task_id, split_name, retry_execution.report.status)
            self._record_failure(split_name, retry_execution, state.failed_agents, state.warnings)
            state.retry_history.append({
                "retry_count": retry_count,
                "violations_before": len(violations),
                "proposals": len(retry_execution.proposals),
            })
            if not retry_execution.proposals:
                break

            state.all_proposals.extend(retry_execution.proposals)
            resolution = self.resolver.resolve(state.all_proposals)
            resolution = self._run_validate(
                context, state, resolution, label=f"validator_retry_{retry_count}",
            )
            formatter_execution = self._format(context, resolution, force_split=False)
            form_name = f"formatter_retry_{retry_count}"
            state.reports[form_name] = formatter_execution.report
            agent_logger.log_phase(state.task_id, form_name, formatter_execution.report.status)

            new_violations = formatter_execution.metadata.get("violations", [])
            state.retry_history[-1]["violations_after"] = len(new_violations)
            if len(new_violations) >= len(violations):
                state.warnings.append("断句重试未减少超长字幕，停止继续重试")
                break

        return formatter_execution, resolution

    def _build_result(
        self,
        context: JobContext,
        state: _RunState,
        formatter_execution: AgentExecution,
        resolution: Resolution,
    ) -> dict[str, Any]:
        """Phase 收尾：强制切分兜底、复核标记与最终 ProofreadResult。"""
        corrected_srt = formatter_execution.metadata.get("corrected_srt", "")
        subtitles = formatter_execution.metadata.get("subtitles", [])
        final_violations = formatter_execution.metadata.get("violations", [])
        if final_violations:
            fallback = self._format(context, resolution, force_split=True)
            corrected_srt = fallback.metadata.get("corrected_srt", corrected_srt)
            subtitles = fallback.metadata.get("subtitles", [])
            state.warnings.append(
                f"仍有 {len(final_violations)} 段字幕超过字数限制，"
                f"已强制按 {context.max_chars} 字切分（可能断词，建议人工复核）"
            )
        review_flags = set(resolution.review_flags)
        for subtitle in subtitles:
            if subtitle.get("review_flags"):
                review_flags.add(subtitle.get("source_subtitle_index"))
        review_flags.discard(None)
        needs_review = sorted(review_flags)
        if needs_review:
            state.warnings.append(f"有 {len(needs_review)} 条字幕需要人工复核")

        status = "success"
        if not corrected_srt or "formatter" in state.failed_agents:
            status = "failed"
        elif state.failed_agents or final_violations or needs_review:
            status = "partial"

        diagnostics = {
            "agent_reports": self._serialize_reports(state.reports),
            "warnings": state.warnings,
            "needs_review": needs_review,
            "retry_history": state.retry_history,
            "metrics": {
                "subtitle_count": len(context.entries),
                "corrections_count": len(resolution.corrections),
                "conflicts_resolved": resolution.conflicts_resolved,
                "ai_calls": max(0, self._ai_call_count() - state.ai_calls_before),
                "processing_time_ms": int((time.time() - state.started_at) * 1000),
            },
        }
        return ProofreadResult(
            schema_version="2.0",
            status=status,
            corrected_srt=corrected_srt,
            subtitles=subtitles,
            corrections=self._serialize_corrections(resolution),
            diagnostics=diagnostics,
            task_id=state.task_id,
            error=(
                {"code": "PIPELINE_PARTIAL", "message": "部分 Agent 未完成", "retryable": True}
                if status == "partial" else None
            ),
        ).to_dict()

    # ── 并发提案（保留 AI 失败确认重试）──

    def _run_proposal_agents(self, context: JobContext) -> dict[str, AgentExecution]:
        from concurrent.futures import ThreadPoolExecutor, as_completed

        agents = {}
        if self.semantic_agent.can_run(context):
            agents["semantic"] = self.semantic_agent.propose
        if self.splitter_agent.can_run(context):
            agents["splitter"] = self.splitter_agent.propose
        if not agents:
            return {}

        results: dict[str, AgentExecution] = {}
        with ThreadPoolExecutor(max_workers=len(agents)) as pool:
            futures = {pool.submit(callback, context): name for name, callback in agents.items()}
            for future in as_completed(futures):
                name = futures[future]
                try:
                    results[name] = future.result()
                except DeepSeekError as exc:
                    logger.error("%s AI连接失败: %s", name, exc)
                    if self.confirmation_callback:
                        confirmed = self.confirmation_callback(
                            context.task_id, "ai_retry",
                            {"agent_name": name, "error": str(exc), "message": f"AI服务连接失败: {exc}"},
                        )
                        if confirmed:
                            try:
                                results[name] = pool.submit(agents[name], context).result()
                            except Exception as retry_exc:
                                logger.error("%s 重试失败: %s", name, retry_exc)
                                results[name] = AgentExecution(report=AgentReport(
                                    agent_name=name, status="failed", details={"error": str(retry_exc)},
                                ))
                        else:
                            results[name] = AgentExecution(report=AgentReport(
                                agent_name=name, status="failed", details={"error": f"用户取消AI重试: {exc}"},
                            ))
                    else:
                        results[name] = AgentExecution(report=AgentReport(
                            agent_name=name, status="failed", details={"error": str(exc)},
                        ))
                except Exception as exc:
                    logger.error("%s Proposal 生成失败: %s", name, exc, exc_info=True)
                    results[name] = AgentExecution(report=AgentReport(
                        agent_name=name, status="failed", details={"error": str(exc)},
                    ))
        return results

    # ── 格式化 ──

    def _format(self, context: JobContext, resolution, *, force_split: bool = True) -> AgentExecution:
        if not self.formatter_agent.can_run(context):
            return AgentExecution(report=AgentReport(
                agent_name="formatter", status="failed", details={"error": "formatter agent disabled"},
            ))
        return self.formatter_agent.format_output(context, resolution.corrections, force_split=force_split)

    # ── 工具方法 ──

    @staticmethod
    def _record_failure(name: str, execution: AgentExecution, failed_agents: list[str], warnings: list[str]) -> None:
        OrchestratorAgent._record_report_failure(name, execution.report, failed_agents, warnings)

    @staticmethod
    def _record_report_failure(name: str, report: AgentReport, failed_agents: list[str], warnings: list[str]) -> None:
        if report.status in {"failed", "partial"}:
            failed_agents.append(name)
            warnings.extend(report.warnings)
            error = report.details.get("error") if report.details else None
            if error:
                warnings.append(f"{name}: {error}")

    @staticmethod
    def _serialize_reports(reports: dict[str, AgentReport]) -> dict[str, dict[str, Any]]:
        return {
            name: {
                "agent_name": report.agent_name,
                "status": report.status,
                "issues_found": report.issues_found,
                "corrections_made": report.corrections_made,
                "execution_time_ms": report.execution_time_ms,
                "details": report.details,
                "warnings": report.warnings,
            }
            for name, report in reports.items()
        }

    @staticmethod
    def _serialize_corrections(resolution) -> list[dict[str, Any]]:
        return [
            {
                "subtitle_index": index,
                "agent": resolution.sources.get(index, ""),
                "issue_types": list(correction.issue_types),
                "original_text": correction.original_text,
                "corrected_segments": list(correction.corrected_segments),
                "reason": correction.reason,
            }
            for index, correction in sorted(resolution.corrections.items())
        ]

    def _ai_call_count(self) -> int:
        return sum(
            getattr(agent, "_call_count", 0)
            for agent in (
                self.hotword_extractor,
                self.semantic_agent,
                self.splitter_agent,
                self.validator_agent,
            )
        )
