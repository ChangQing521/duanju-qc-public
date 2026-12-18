# -*- coding: utf-8 -*-
"""
测试修复的问题
"""

import pytest
import threading
import time
from unittest.mock import Mock, patch

from ..shared_context import SharedContext, AgentReport
from ..config import AgentConfig
from ..basic_agent import BasicAgent
from ..pinyin_utils import pinyin_similarity, edit_distance, get_pinyin
from ..splitter_agent import SplitterAgent
from ..orchestrator import OrchestratorAgent
from ...subtitle import SubtitleEntry
from ...srt_writer import SubtitleCorrection
from ...settings import DeepSeekSettings


def create_entry(index: int, text: str) -> SubtitleEntry:
    """创建测试用字幕条目"""
    return SubtitleEntry(
        index=index,
        start_ms=index * 1000,
        end_ms=(index + 1) * 1000,
        lines=[text],
    )


class TestSharedContextConcurrency:
    """测试SharedContext的线程安全性"""

    def test_add_correction_thread_safety(self):
        """测试add_correction的线程安全性"""
        context = SharedContext(entries=[], config=AgentConfig())

        def add_corrections(start_idx):
            for i in range(100):
                idx = start_idx + i
                correction = SubtitleCorrection(
                    subtitle_index=idx,
                    issue_types=["test"],
                    original_text=f"text_{idx}",
                    corrected_segments=[f"corrected_{idx}"],
                    reason="test",
                )
                context.add_correction(idx, correction, "test")

        # 并发添加修正
        threads = [
            threading.Thread(target=add_corrections, args=(0,)),
            threading.Thread(target=add_corrections, args=(1000,)),
            threading.Thread(target=add_corrections, args=(2000,)),
        ]

        for t in threads:
            t.start()
        for t in threads:
            t.join()

        # 验证数量正确
        assert context.statistics["corrections_made"] == 300

    def test_update_corrections_thread_safety(self):
        """测试update_corrections的线程安全性"""
        context = SharedContext(entries=[], config=AgentConfig())

        def update_batch(start_idx):
            corrections = {}
            for i in range(50):
                idx = start_idx + i
                corrections[idx] = SubtitleCorrection(
                    subtitle_index=idx,
                    issue_types=["test"],
                    original_text=f"text_{idx}",
                    corrected_segments=[f"corrected_{idx}"],
                    reason="test",
                )
            context.update_corrections(corrections, "test")

        # 并发更新
        threads = [
            threading.Thread(target=update_batch, args=(0,)),
            threading.Thread(target=update_batch, args=(100,)),
        ]

        for t in threads:
            t.start()
        for t in threads:
            t.join()

        # 验证corrections字典大小正确（两个线程各添加50个，总共100个）
        assert len(context.corrections) == 100
        # 验证correction_sources也被正确记录
        assert len(context._correction_sources) == 100

    def test_mark_for_review_uses_source_index(self):
        """测试mark_for_review使用source_subtitle_index"""
        context = SharedContext(entries=[], config=AgentConfig())

        # 模拟corrected_subtitles
        context.corrected_subtitles = [
            {
                "index": 1,
                "source_subtitle_index": 100,
                "text": "测试字幕",
                "review_flags": [],
            },
        ]

        # 标记source_subtitle_index=100
        context.mark_for_review(100)

        # 验证标记正确
        assert "needs_review" in context.corrected_subtitles[0]["review_flags"]

    def test_mark_for_review_wrong_index(self):
        """测试mark_for_review使用错误索引不会标记"""
        context = SharedContext(entries=[], config=AgentConfig())

        context.corrected_subtitles = [
            {
                "index": 1,
                "source_subtitle_index": 100,
                "text": "测试字幕",
                "review_flags": [],
            },
        ]

        # 使用错误的index（不是source_subtitle_index）
        context.mark_for_review(1)  # 这是index，不是source_subtitle_index

        # 验证没有标记
        assert "needs_review" not in context.corrected_subtitles[0]["review_flags"]


class TestSplitterAgentFixes:
    """测试SplitterAgent的修复"""

    def test_original_text_filled_in_execute(self):
        """测试original_text在execute中被填充"""
        config = AgentConfig(max_chars=9)
        settings = DeepSeekSettings(
            api_key="test-key",
            base_url="https://api.deepseek.com",
            model="deepseek-chat",
        )

        agent = SplitterAgent(settings=settings, config=config)

        entries = [
            create_entry(1, "居住在两国边界的平民"),
        ]

        context = SharedContext(
            entries=entries,
            config=config,
            settings=settings,
        )

        # 模拟AI返回
        with patch.object(agent, 'call_ai_with_json') as mock_ai:
            mock_ai.return_value = {
                "corrections": [
                    {
                        "subtitle_index": 1,
                        "segments": ["居住在", "两国边界的平民"],
                    },
                ],
            }

            # 执行
            execution = agent.propose(context)

            assert execution.proposals[0].source_index == 1
            assert execution.proposals[0].original_text == "居住在两国边界的平民"

    def test_get_failed_entries_with_valid_indexes(self):
        """测试_get_failed_entries返回有效条目"""
        config = AgentConfig(max_chars=9)
        settings = DeepSeekSettings(
            api_key="test-key",
            base_url="https://api.deepseek.com",
            model="deepseek-chat",
        )

        agent = SplitterAgent(settings=settings, config=config)

        entries = [
            create_entry(1, "短字幕"),
            create_entry(2, "这是一个超过九个字的字幕"),
        ]

        context = SharedContext(
            entries=entries,
            config=config,
            settings=settings,
        )
        # 设置重试相关属性
        context.retry_count = 1
        context.previous_violations = [
            {"source_index": 2, "text": "..."},
        ]

        failed = agent._get_failed_entries(context)

        # 验证返回了正确的条目
        assert len(failed) == 1
        assert failed[0].index == 2

    def test_get_failed_entries_with_invalid_indexes(self):
        """测试_get_failed_entries处理无效索引"""
        config = AgentConfig(max_chars=9)
        settings = DeepSeekSettings(
            api_key="test-key",
            base_url="https://api.deepseek.com",
            model="deepseek-chat",
        )

        agent = SplitterAgent(settings=settings, config=config)

        entries = [
            create_entry(1, "短字幕"),
        ]

        context = SharedContext(
            entries=entries,
            config=config,
            settings=settings,
        )
        # 设置重试相关属性
        context.retry_count = 1
        context.previous_violations = [
            {"source_index": 999, "text": "..."},  # 不存在的索引
        ]

        failed = agent._get_failed_entries(context)

        # 验证返回空列表
        assert len(failed) == 0


class TestPinyinSimilarity:
    """测试拼音相似度计算"""

    def test_same_pinyin(self):
        """测试同音字"""
        # "早以" 和 "早已" 应该有高相似度
        sim = pinyin_similarity("早以", "早已")
        assert sim > 0.5  # 应该有较高的相似度

    def test_different_pinyin(self):
        """测试不同拼音"""
        # "萧尘" 和 "韩福" 应该有低相似度
        sim = pinyin_similarity("萧尘", "韩福")
        assert sim < 0.5

    def test_edit_distance(self):
        """测试编辑距离"""
        assert edit_distance("abc", "abc") == 0
        assert edit_distance("abc", "ab") == 1
        assert edit_distance("abc", "def") == 3

    def test_get_pinyin(self):
        """测试拼音获取"""
        assert get_pinyin("我") == "wo"
        assert get_pinyin("你") == "ni"
        assert get_pinyin("他") == "ta"


class TestBasicAgentHotwords:
    """测试BasicAgent的热词检测"""

    def test_hotword_exact_match(self):
        """测试热词完全匹配"""
        agent = BasicAgent()

        entries = [
            create_entry(1, "萧县长走进大堂"),
        ]

        context = SharedContext(
            entries=entries,
            config=AgentConfig(),
            hotwords=["萧县长"],
        )

        report = agent.execute(context)

        # 验证没有热词问题（因为完全匹配）
        hotword_issues = [
            i for i in context.basic_issues
            if i["issue_type"] == "hotword_mismatch"
        ]
        assert len(hotword_issues) == 0

    def test_hotword_similar_match(self):
        """测试热词相似匹配"""
        agent = BasicAgent()

        entries = [
            create_entry(1, "萧县令走进大堂"),  # "县令" vs "县长"
        ]

        context = SharedContext(
            entries=entries,
            config=AgentConfig(),
            hotwords=["萧县长"],
        )

        execution = agent.analyze(context)

        # 验证检测到热词问题
        hotword_issues = [
            i for i in execution.issues
            if i["issue_type"] == "hotword_mismatch"
        ]
        assert len(hotword_issues) > 0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
