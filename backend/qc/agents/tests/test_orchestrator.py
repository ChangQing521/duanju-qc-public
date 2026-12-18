"""协调器 v2 流程测试。"""

from unittest.mock import patch

from ..config import AgentConfig
from ..models import AgentExecution, Proposal
from ..orchestrator import OrchestratorAgent
from ..shared_context import AgentReport
from ...settings import DeepSeekSettings


def create_srt(entries: list[tuple[int, str]]) -> str:
    blocks = []
    for i, (index, text) in enumerate(entries):
        blocks.extend([
            str(index),
            f"00:00:0{i},000 --> 00:00:0{i + 1},000",
            text,
            "",
        ])
    return "\n".join(blocks)


def test_process_empty_srt_returns_failed_v2_result():
    result = OrchestratorAgent(config=AgentConfig()).process("")

    assert result["schema_version"] == "2.0"
    assert result["status"] == "failed"
    assert result["error"]["code"] == "INVALID_SRT"


def test_process_basic_only_returns_structured_output():
    config = AgentConfig(
        enable_semantic_agent=False,
        enable_splitter_agent=False,
        enable_validator_agent=False,
        enable_hotword_extractor=False,
    )
    result = OrchestratorAgent(config=config).process(
        create_srt([(1, "短字幕"), (2, "正常字幕")])
    )

    assert result["schema_version"] == "2.0"
    assert result["status"] == "success"
    assert result["corrected_srt"]
    assert result["subtitles"]
    assert "agent_reports" in result["diagnostics"]


def test_semantic_proposals_are_resolved_before_formatting(monkeypatch):
    settings = DeepSeekSettings(api_key="test-key", base_url="https://example.test", model="test")
    config = AgentConfig(
        enable_hotword_extractor=False,
        enable_semantic_agent=True,
        enable_splitter_agent=False,
        enable_validator_agent=False,
    )
    orchestrator = OrchestratorAgent(config=config, settings=settings)
    proposal = Proposal(1, "semantic", ("typo",), "错字", ("正字",), "剧本依据", 0.9)
    monkeypatch.setattr(
        orchestrator.semantic_agent,
        "propose",
        lambda context: AgentExecution(
            report=AgentReport(agent_name="semantic", status="success", corrections_made=1),
            proposals=(proposal,),
        ),
    )

    result = orchestrator.process(create_srt([(1, "错字")]), script_text="正字")

    assert result["status"] == "success"
    assert result["corrections"][0]["agent"] == "semantic"
    assert result["subtitles"][0]["text"] == "正字"


def test_ai_call_budget_is_scoped_to_the_current_task(monkeypatch):
    settings = DeepSeekSettings(api_key="test-key", base_url="https://example.test", model="test")
    config = AgentConfig(
        max_split_retries=1,
        max_ai_calls=2,
        enable_hotword_extractor=False,
        enable_semantic_agent=False,
        enable_splitter_agent=True,
        enable_validator_agent=False,
    )
    orchestrator = OrchestratorAgent(config=config, settings=settings)
    calls = []
    orchestrator.splitter_agent._call_count = 100

    def propose(context):
        calls.append(context)
        orchestrator.splitter_agent._call_count += 1
        return AgentExecution(report=AgentReport(agent_name="splitter", status="success"))

    monkeypatch.setattr(orchestrator.splitter_agent, "propose", propose)
    monkeypatch.setattr(
        orchestrator,
        "_format",
        lambda context, resolution, force_split=True: AgentExecution(
            report=AgentReport(agent_name="formatter", status="success"),
            metadata={"violations": [{"source_subtitle_index": 1}]},
        ),
    )

    orchestrator.process(create_srt([(1, "短字幕")]))

    assert len(calls) == 2
