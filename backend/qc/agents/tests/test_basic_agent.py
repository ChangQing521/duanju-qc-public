# -*- coding: utf-8 -*-
"""
基础校对Agent测试
"""

import pytest
from ..basic_agent import BasicAgent
from ..shared_context import SharedContext
from ..config import AgentConfig
from ...subtitle import SubtitleEntry


@pytest.fixture
def agent():
    return BasicAgent()


@pytest.fixture
def config():
    return AgentConfig(max_chars=9)


def create_entry(index: int, text: str) -> SubtitleEntry:
    """创建测试用字幕条目"""
    return SubtitleEntry(
        index=index,
        start_ms=index * 1000,
        end_ms=(index + 1) * 1000,
        lines=[text],
    )


class TestBasicAgent:
    """基础Agent测试"""

    def test_can_run(self, agent, config):
        """测试是否可以运行"""
        context = SharedContext(
            entries=[],
            config=config,
        )
        assert agent.can_run(context) is True

    def test_can_run_disabled(self, agent, config):
        """测试禁用时是否可以运行"""
        config.enable_basic_agent = False
        context = SharedContext(
            entries=[],
            config=config,
        )
        assert agent.can_run(context) is False

    def test_check_length_violations(self, agent, config):
        """测试字数超限检测"""
        entries = [
            create_entry(1, "短字幕"),
            create_entry(2, "这是一个超过九个字的字幕"),
            create_entry(3, "刚好九个字的字幕测试"),
        ]

        context = SharedContext(
            entries=entries,
            config=config,
        )

        execution = agent.analyze(context)
        report = execution.report

        assert report.status == "success"
        assert report.issues_found > 0

        # 检查是否正确识别了超长字幕
        length_issues = [
            i for i in execution.issues
            if i["issue_type"] == "line_too_long"
        ]
        assert len(length_issues) >= 1

    def test_check_format_issues(self, agent, config):
        """测试格式问题检测"""
        entries = [
            create_entry(1, "有多余  空格的字幕"),
            create_entry(2, "有<b>HTML标签</b>的字幕"),
        ]

        context = SharedContext(
            entries=entries,
            config=config,
        )

        report = agent.analyze(context).report

        assert report.status == "success"
        assert report.issues_found > 0

    def test_check_hotwords(self, agent, config):
        """测试热词检测"""
        entries = [
            create_entry(1, "萧县长走进大堂"),
            create_entry(2, "韩将军早以等候"),
        ]

        context = SharedContext(
            entries=entries,
            config=config,
            hotwords=["萧县长", "韩将军", "早已"],
        )

        report = agent.analyze(context).report

        assert report.status == "success"
        # 应该检测到"早以"可能是"早已"的错误

    def test_no_issues(self, agent, config):
        """测试无问题的情况"""
        entries = [
            create_entry(1, "短字幕"),
            create_entry(2, "正常字幕"),
        ]

        context = SharedContext(
            entries=entries,
            config=config,
        )

        execution = agent.analyze(context)
        report = execution.report

        assert report.status == "success"
        # 没有字数超限问题
        length_issues = [
            i for i in execution.issues
            if i["issue_type"] == "line_too_long"
        ]
        assert len(length_issues) == 0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
