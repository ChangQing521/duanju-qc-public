# -*- coding: utf-8 -*-
"""
断句优化Agent测试
"""

import pytest
from unittest.mock import Mock, patch
from ..splitter_agent import SplitterAgent
from ..shared_context import SharedContext
from ..config import AgentConfig
from ...subtitle import SubtitleEntry
from ...srt_writer import SubtitleCorrection
from ...settings import DeepSeekSettings


@pytest.fixture
def config():
    return AgentConfig(
        max_chars=9,
        max_split_retries=3,
    )


@pytest.fixture
def settings():
    return DeepSeekSettings(
        api_key="test-key",
        base_url="https://api.deepseek.com",
        model="deepseek-chat",
    )


def create_entry(index: int, text: str) -> SubtitleEntry:
    """创建测试用字幕条目"""
    return SubtitleEntry(
        index=index,
        start_ms=index * 1000,
        end_ms=(index + 1) * 1000,
        lines=[text],
    )


class TestSplitterAgent:
    """断句Agent测试"""

    def test_can_run(self, config, settings):
        """测试是否可以运行"""
        agent = SplitterAgent(settings=settings, config=config)
        context = SharedContext(
            entries=[],
            config=config,
            settings=settings,
        )
        assert agent.can_run(context) is True

    def test_can_run_disabled(self, config, settings):
        """测试禁用时是否可以运行"""
        config.enable_splitter_agent = False
        agent = SplitterAgent(settings=settings, config=config)
        context = SharedContext(
            entries=[],
            config=config,
            settings=settings,
        )
        assert agent.can_run(context) is False

    def test_can_run_no_settings(self, config):
        """测试无设置时是否可以运行"""
        agent = SplitterAgent(config=config)
        context = SharedContext(
            entries=[],
            config=config,
            settings=DeepSeekSettings(),  # 未配置
        )
        assert agent.can_run(context) is False

    def test_validate_splits(self, config, settings):
        """测试本地验证断句结果"""
        agent = SplitterAgent(settings=settings, config=config)
        context = SharedContext(
            entries=[],
            config=config,
            settings=settings,
        )

        # 测试符合要求的断句
        corrections = {
            1: SubtitleCorrection(
                subtitle_index=1,
                issue_types=["line_split"],
                original_text="居住在两国边界的平民",
                corrected_segments=["居住在", "两国边界的平民"],
                reason="断句优化",
            ),
        }

        result = agent._validate_splits(corrections, context)
        assert result.has_violations is False

        # 测试不符合要求的断句（仍超长）
        corrections = {
            1: SubtitleCorrection(
                subtitle_index=1,
                issue_types=["line_split"],
                original_text="居住在两国边界的平民百姓",
                corrected_segments=["居住在两国边界的平民", "百姓"],
                reason="断句优化",
            ),
        }

        result = agent._validate_splits(corrections, context)
        assert result.has_violations is True
        assert len(result.violations) == 1

    def test_build_normal_prompt(self, config, settings):
        """测试构建正常模式提示词"""
        agent = SplitterAgent(settings=settings, config=config)
        context = SharedContext(
            entries=[],
            config=config,
            settings=settings,
        )

        prompt = agent._build_normal_prompt(context)

        assert "9个有效字" in prompt
        assert "不得输出任何标点符号" in prompt
        assert "词语保护" in prompt

    def test_build_retry_prompt(self, config, settings):
        """测试构建重试模式提示词"""
        agent = SplitterAgent(settings=settings, config=config)
        context = SharedContext(
            entries=[],
            config=config,
            settings=settings,
        )
        # 设置重试相关属性
        context.retry_count = 1
        context.previous_violations = [
            {
                "text": "居住在两国边界的平民",
                "char_count": 10,
                "max_chars": 9,
            },
        ]

        prompt = agent._build_retry_prompt(context)

        assert "第 1 次重试断句" in prompt
        assert "错误示例：" in prompt
        assert "居住在两国边界的平民" in prompt

    def test_get_failed_entries(self, config, settings):
        """测试获取失败的字幕"""
        agent = SplitterAgent(settings=settings, config=config)

        entries = [
            create_entry(1, "短字幕"),
            create_entry(2, "这是一个超过九个字的字幕"),
            create_entry(3, "另一个超过九个字的字幕"),
        ]

        context = SharedContext(
            entries=entries,
            config=config,
            settings=settings,
        )
        # 设置重试相关属性
        context.retry_count = 1
        context.previous_violations = [
            {"subtitle_index": 2, "text": "..."},
        ]

        failed = agent._get_failed_entries(context)

        # 应该包含之前失败的字幕
        assert len(failed) >= 1
        failed_indexes = [e.index for e in failed]
        assert 2 in failed_indexes

    @patch("qc.agents.splitter_agent.SplitterAgent.call_ai_with_json")
    def test_execute_success(self, mock_call_ai, config, settings):
        """测试执行成功"""
        mock_call_ai.return_value = {
            "corrections": [
                {
                    "subtitle_index": 1,
                    "segments": ["居住在", "两国边界的平民"],
                },
            ],
        }

        agent = SplitterAgent(settings=settings, config=config)

        entries = [
            create_entry(1, "居住在两国边界的平民"),
        ]

        context = SharedContext(
            entries=entries,
            config=config,
            settings=settings,
        )

        report = agent.execute(context)

        assert report.status == "success"
        assert report.corrections_made == 1

    @patch("qc.agents.splitter_agent.SplitterAgent.call_ai_with_json")
    def test_execute_partial(self, mock_call_ai, config, settings):
        """测试执行部分成功（仍有超长）"""
        mock_call_ai.return_value = {
            "corrections": [
                {
                    "subtitle_index": 1,
                    "segments": ["居住在两国边界的平民", "百姓"],  # 第一段仍超长
                },
            ],
        }

        agent = SplitterAgent(settings=settings, config=config)

        entries = [
            create_entry(1, "居住在两国边界的平民百姓"),
        ]

        context = SharedContext(
            entries=entries,
            config=config,
            settings=settings,
        )

        report = agent.execute(context)

        assert report.status == "partial"
        assert report.issues_found > 0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
