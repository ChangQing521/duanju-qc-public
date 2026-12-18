"""Agent v2 数据流和边界测试。"""

from unittest.mock import Mock

from ..config import AgentConfig
from ..models import AgentExecution, JobContext, Proposal, ValidationDecision
from ..orchestrator import OrchestratorAgent
from ..resolver import ConflictResolver
from ..shared_context import AgentReport
from ..validator_agent import ValidatorAgent
from ...settings import DeepSeekSettings
from ...srt_writer import SubtitleCorrection
from ...subtitle import parse_srt


def test_resolver_is_deterministic_and_keeps_source_priority():
    resolver = ConflictResolver()
    proposals = [
        Proposal(1, "splitter", ("split",), "原文", ("分段",), confidence=0.99),
        Proposal(1, "semantic", ("typo",), "原文", ("语义修正",), confidence=0.1),
    ]

    result = resolver.resolve(proposals)

    assert result.sources[1] == "semantic"
    assert result.corrections[1].corrected_segments == ("语义修正",)
    assert result.conflicts_resolved == 1


def test_validator_modify_returns_decision_without_mutating_input(monkeypatch):
    settings = DeepSeekSettings(api_key="test", base_url="https://example.test", model="test")
    config = AgentConfig(validation_strategy="all")
    context = JobContext.create(
        parse_srt("1\n00:00:00,000 --> 00:00:01,000\n原文"),
        config=config,
        settings=settings,
        task_id="stable-task",
    )
    correction = SubtitleCorrection.create(1, ["typo"], "原文", ["修改前"], "原因")
    agent = ValidatorAgent(settings=settings, config=config)
    monkeypatch.setattr(
        agent,
        "_batch_validate",
        lambda corrections, context: {
            1: {"status": "modified", "segments": ["修改后"], "reason": "验证依据"}
        },
    )

    decisions, report = agent.validate(context, {1: correction})

    assert report.status == "success"
    assert decisions == [ValidationDecision(1, "modified", "验证依据", ("修改后",))]
    assert correction.corrected_segments == ("修改前",)


def test_orchestrator_returns_v2_result_and_merges_proposals(monkeypatch):
    settings = DeepSeekSettings(api_key="test", base_url="https://example.test", model="test")
    config = AgentConfig(
        enable_hotword_extractor=False,
        enable_semantic_agent=True,
        enable_splitter_agent=False,
        enable_validator_agent=False,
    )
    orchestrator = OrchestratorAgent(config=config, settings=settings)

    proposal = Proposal(1, "semantic", ("typo",), "原文", ("修正后",), "剧本依据", 0.9)
    monkeypatch.setattr(
        orchestrator.semantic_agent,
        "propose",
        lambda context: AgentExecution(
            report=AgentReport(agent_name="semantic", status="success", corrections_made=1),
            proposals=(proposal,),
        ),
    )

    result = orchestrator.process(
        "1\n00:00:00,000 --> 00:00:01,000\n原文",
        script_text="剧本",
    )

    assert result["schema_version"] == "2.0"
    assert result["status"] == "success"
    assert result["corrections"][0]["agent"] == "semantic"
    assert result["subtitles"][0]["text"] == "修正后"
    assert result["diagnostics"]["agent_reports"]["semantic"]["status"] == "success"

