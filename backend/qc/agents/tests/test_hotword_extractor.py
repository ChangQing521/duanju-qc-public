# -*- coding: utf-8 -*-
"""
热词提取Agent测试
"""

import pytest
from unittest.mock import Mock, patch

from ..hotword_extractor import HotwordExtractorAgent, extract_hotwords_from_script
from ..shared_context import SharedContext
from ..config import AgentConfig
from ...settings import DeepSeekSettings


class TestHotwordExtractorAgent:
    """热词提取Agent测试"""

    def test_can_run_with_script(self):
        """测试有剧本时可以运行"""
        config = AgentConfig(enable_hotword_extractor=True)
        settings = DeepSeekSettings(
            api_key="test-key",
            base_url="https://api.deepseek.com",
            model="deepseek-chat",
        )

        agent = HotwordExtractorAgent(settings=settings, config=config)

        context = SharedContext(
            entries=[],
            script_text="萧县长走进大堂，看到韩将军早已等候",
            config=config,
            settings=settings,
        )

        assert agent.can_run(context) is True

    def test_can_run_without_script(self):
        """测试无剧本时不能运行"""
        config = AgentConfig(enable_hotword_extractor=True)
        settings = DeepSeekSettings(
            api_key="test-key",
            base_url="https://api.deepseek.com",
            model="deepseek-chat",
        )

        agent = HotwordExtractorAgent(settings=settings, config=config)

        context = SharedContext(
            entries=[],
            script_text="",
            config=config,
            settings=settings,
        )

        assert agent.can_run(context) is False

    def test_can_run_disabled(self):
        """测试禁用时不能运行"""
        config = AgentConfig(enable_hotword_extractor=False)
        settings = DeepSeekSettings(
            api_key="test-key",
            base_url="https://api.deepseek.com",
            model="deepseek-chat",
        )

        agent = HotwordExtractorAgent(settings=settings, config=config)

        context = SharedContext(
            entries=[],
            script_text="萧县长走进大堂",
            config=config,
            settings=settings,
        )

        assert agent.can_run(context) is False

    def test_can_run_no_settings(self):
        """测试无设置时不能运行"""
        config = AgentConfig(enable_hotword_extractor=True)
        settings = DeepSeekSettings()  # 未配置

        agent = HotwordExtractorAgent(settings=settings, config=config)

        context = SharedContext(
            entries=[],
            script_text="萧县长走进大堂",
            config=config,
            settings=settings,
        )

        assert agent.can_run(context) is False

    @patch("qc.agents.hotword_extractor.HotwordExtractorAgent.call_ai_with_json")
    def test_execute_success(self, mock_call_ai):
        """测试执行成功"""
        mock_call_ai.return_value = {
            "hotwords": ["萧县长", "韩将军", "大堂"]
        }

        config = AgentConfig(enable_hotword_extractor=True)
        settings = DeepSeekSettings(
            api_key="test-key",
            base_url="https://api.deepseek.com",
            model="deepseek-chat",
        )

        agent = HotwordExtractorAgent(settings=settings, config=config)

        context = SharedContext(
            entries=[],
            script_text="萧县长走进大堂，看到韩将军早已等候",
            config=config,
            settings=settings,
        )

        execution, extracted_hotwords = agent.extract(context)
        report = execution.report

        assert report.status == "success"
        assert len(extracted_hotwords) == 3
        assert "萧县长" in extracted_hotwords

    @patch("qc.agents.hotword_extractor.HotwordExtractorAgent.call_ai_with_json")
    def test_execute_with_existing_hotwords(self, mock_call_ai):
        """测试已有热词时合并"""
        mock_call_ai.return_value = {
            "hotwords": ["萧县长", "韩将军", "张江河"]
        }

        config = AgentConfig(enable_hotword_extractor=True)
        settings = DeepSeekSettings(
            api_key="test-key",
            base_url="https://api.deepseek.com",
            model="deepseek-chat",
        )

        agent = HotwordExtractorAgent(settings=settings, config=config)

        context = SharedContext(
            entries=[],
            script_text="萧县长走进大堂",
            config=config,
            settings=settings,
            hotwords=["萧县长", "青云县"],  # 已有热词
        )

        execution, extracted_hotwords = agent.extract(context)
        report = execution.report

        assert report.status == "success"
        assert "萧县长" in context.hotwords
        assert "青云县" in context.hotwords
        assert "韩将军" in extracted_hotwords
        assert "张江河" in extracted_hotwords

    def test_filter_hotwords(self):
        """测试热词过滤"""
        config = AgentConfig()
        settings = DeepSeekSettings()

        agent = HotwordExtractorAgent(settings=settings, config=config)

        # 测试过滤
        hotwords = [
            "萧县长",
            "的",
            "了",
            "肚子",
            "123",
            "",
            "这是一个很长很长很长很长很长的词",
        ]

        filtered = agent._filter_hotwords(hotwords)

        assert "萧县长" in filtered
        assert "的" not in filtered
        assert "了" not in filtered
        assert "肚子" not in filtered
        assert "123" not in filtered
        assert "" not in filtered
        assert "这是一个很长很长很长很长很长的词" not in filtered

    def test_extract_from_content_json(self):
        """测试从JSON内容提取"""
        config = AgentConfig()
        settings = DeepSeekSettings()

        agent = HotwordExtractorAgent(settings=settings, config=config)

        content = '["萧县长", "韩将军", "大堂"]'
        result = agent._extract_from_content(content)

        assert len(result) == 3
        assert "萧县长" in result

    def test_extract_from_content_lines(self):
        """测试从多行内容提取"""
        config = AgentConfig()
        settings = DeepSeekSettings()

        agent = HotwordExtractorAgent(settings=settings, config=config)

        content = """1. 萧县长
2. 韩将军
3. 大堂"""
        result = agent._extract_from_content(content)

        assert len(result) == 3
        assert "萧县长" in result


class TestExtractHotwordsFromScript:
    """测试便捷函数"""

    @patch("qc.agents.hotword_extractor.HotwordExtractorAgent.call_ai_with_json")
    def test_extract_hotwords_from_script(self, mock_call_ai):
        """测试便捷函数"""
        mock_call_ai.return_value = {
            "hotwords": ["萧县长", "韩将军"]
        }

        settings = DeepSeekSettings(
            api_key="test-key",
            base_url="https://api.deepseek.com",
            model="deepseek-chat",
        )

        hotwords = extract_hotwords_from_script(
            script_text="萧县长走进大堂，看到韩将军早已等候",
            settings=settings,
        )

        assert len(hotwords) == 2
        assert "萧县长" in hotwords
        assert "韩将军" in hotwords


class TestHotwordExtractionIntegration:
    """热词提取集成测试"""

    @patch("qc.agents.hotword_extractor.HotwordExtractorAgent.call_ai_with_json")
    def test_orchestrator_with_extraction(self, mock_call_ai):
        """测试协调器集成热词提取"""
        mock_call_ai.return_value = {
            "hotwords": ["萧县长", "韩将军"]
        }

        from ..orchestrator import OrchestratorAgent

        config = AgentConfig(
            max_chars=9,
            enable_semantic_agent=False,
            enable_splitter_agent=False,
            enable_validator_agent=False,
            enable_hotword_extractor=True,
        )

        settings = DeepSeekSettings(
            api_key="test-key",
            base_url="https://api.deepseek.com",
            model="deepseek-chat",
        )

        orchestrator = OrchestratorAgent(config=config, settings=settings)

        srt_text = """1
00:00:01,000 --> 00:00:03,000
萧县章走进大堂"""

        result = orchestrator.process(
            srt_text=srt_text,
            script_text="萧县长走进大堂，看到韩将军早已等候",
        )

        assert result["status"] in {"success", "partial"}
        assert "diagnostics" in result
        assert "hotword_extractor" in result["diagnostics"]["agent_reports"]

    @patch("qc.agents.hotword_extractor.HotwordExtractorAgent.call_ai_with_json")
    def test_orchestrator_skip_extraction_with_hotwords(self, mock_call_ai):
        """测试提供热词时跳过提取"""
        mock_call_ai.return_value = {
            "hotwords": ["萧县长", "韩将军"]
        }

        from ..orchestrator import OrchestratorAgent

        config = AgentConfig(
            max_chars=9,
            enable_semantic_agent=False,
            enable_splitter_agent=False,
            enable_validator_agent=False,
            enable_hotword_extractor=True,
        )

        settings = DeepSeekSettings(
            api_key="test-key",
            base_url="https://api.deepseek.com",
            model="deepseek-chat",
        )

        orchestrator = OrchestratorAgent(config=config, settings=settings)

        srt_text = """1
00:00:01,000 --> 00:00:03,000
萧县章走进大堂"""

        result = orchestrator.process(
            srt_text=srt_text,
            script_text="萧县长走进大堂",
            hotwords=["萧县长", "韩将军"],  # 提供热词
        )

        assert result["status"] in {"success", "partial"}
        # 应该跳过提取
        mock_call_ai.assert_not_called()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
