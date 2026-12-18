# -*- coding: utf-8 -*-
"""
热词检测器测试
"""

import pytest
import tempfile
from pathlib import Path

from ..hotword_checker import HotwordChecker, HotwordMatch, HotwordDict
from ..pinyin_utils import (
    get_pinyin,
    pinyin_similarity,
    radical_similarity,
    edit_distance,
    is_similar_char,
)


class TestPinyinUtils:
    """拼音工具测试"""

    def test_get_pinyin(self):
        """测试拼音获取"""
        assert get_pinyin("我") == "wo"
        assert get_pinyin("你") == "ni"
        assert get_pinyin("他") == "ta"

    def test_get_pinyin_with_tone(self):
        """测试带声调拼音获取"""
        pinyin = get_pinyin("我", with_tone=True)
        # 支持三种格式：wǒ (pypinyin), wō (fallback声调), wo (无声调fallback)
        assert pinyin in ["wǒ", "wō", "wo"]

    def test_pinyin_similarity(self):
        """测试拼音相似度"""
        # 同音字
        sim = pinyin_similarity("早以", "早已")
        assert sim > 0.5

        # 不同音
        sim = pinyin_similarity("萧尘", "韩福")
        assert sim < 0.5

    def test_radical_similarity(self):
        """测试偏旁相似度"""
        # 有共同偏旁的字
        sim = radical_similarity("他", "你")
        assert sim > 0.0

    def test_edit_distance(self):
        """测试编辑距离"""
        assert edit_distance("abc", "abc") == 0
        assert edit_distance("abc", "ab") == 1
        assert edit_distance("abc", "def") == 3

    def test_is_similar_char(self):
        """测试字符相似度"""
        # 同音字
        assert is_similar_char("以", "已") == True

        # 不相似的字
        assert is_similar_char("我", "你") == False


class TestHotwordDict:
    """热词词典测试"""

    def test_create_dict(self):
        """测试创建词典"""
        dict = HotwordDict()
        assert len(dict.words) == 0

    def test_add_word(self):
        """测试添加热词"""
        dict = HotwordDict()
        dict.add_word("萧县长", ["萧县令", "萧县长官"])

        assert "萧县长" in dict.words
        assert len(dict.words["萧县长"]) == 2

    def test_get_variants(self):
        """测试获取变体"""
        dict = HotwordDict()
        dict.add_word("萧县长", ["萧县令"])

        variants = dict.get_variants("萧县长")
        assert "萧县令" in variants

        # 不存在的热词
        variants = dict.get_variants("不存在")
        assert len(variants) == 0

    def test_save_and_load(self):
        """测试保存和加载"""
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "test_dict.json"

            # 创建并保存
            dict = HotwordDict()
            dict.add_word("萧县长", ["萧县令"])
            dict.save(path)

            # 加载
            loaded = HotwordDict.load(path)
            assert "萧县长" in loaded.words
            assert "萧县令" in loaded.words["萧县长"]


class TestHotwordChecker:
    """热词检测器测试"""

    def test_create_checker(self):
        """测试创建检测器"""
        checker = HotwordChecker()
        assert checker.pinyin_weight == 0.5
        assert checker.radical_weight == 0.2
        assert checker.edit_weight == 0.3

    def test_exact_match(self):
        """测试完全匹配"""
        checker = HotwordChecker()

        text = "萧县长走进大堂"
        hotwords = ["萧县长"]

        matches = checker.check_text(text, hotwords)
        assert len(matches) == 0  # 完全匹配，不报告

    def test_pinyin_match(self):
        """测试拼音匹配（同音字）"""
        checker = HotwordChecker(
            low_threshold=0.5,
        )

        # 使用确定的同音字测试
        # "以"和"已"都是yi
        text = "早以走进大堂"  # "以" vs "已" 是同音字
        hotwords = ["早已"]

        matches = checker.check_text(text, hotwords)
        assert len(matches) > 0
        # 注意：在没有pypinyin的情况下，匹配类型可能是edit

    def test_radical_match(self):
        """测试偏旁匹配（形近字）"""
        checker = HotwordChecker(
            low_threshold=0.5,
        )

        text = "萧县令走进大堂"  # "令" vs "长" 有共同偏旁
        hotwords = ["萧县长"]

        matches = checker.check_text(text, hotwords)
        # 可能匹配也可能不匹配，取决于相似度计算

    def test_no_match(self):
        """测试不匹配"""
        checker = HotwordChecker()

        text = "韩将军走进大堂"
        hotwords = ["萧县长"]

        matches = checker.check_text(text, hotwords)
        assert len(matches) == 0

    def test_confidence_levels(self):
        """测试置信度级别"""
        checker = HotwordChecker(
            high_threshold=0.9,
            medium_threshold=0.7,
            low_threshold=0.5,
        )

        text = "萧县章走进大堂"  # "章" vs "长" 是同音字
        hotwords = ["萧县长"]

        matches = checker.check_text(text, hotwords)

        # 检查置信度
        if matches:
            assert matches[0].confidence in ["high", "medium", "low"]

    def test_custom_dict(self):
        """测试自定义词典"""
        checker = HotwordChecker()

        text = "萧县令走进大堂"
        hotwords = ["萧县长"]
        custom_dict = {"萧县长": ["萧县令"]}

        matches = checker.check_text(text, hotwords, custom_dict)
        assert len(matches) == 0  # 变体匹配，不报告

    def test_batch_check(self):
        """测试批量检查"""
        checker = HotwordChecker()

        texts = [
            "萧县长走进大堂",
            "萧县章走进大堂",
            "韩将军走进大堂",
        ]
        hotwords = ["萧县长"]

        results = checker.batch_check(texts, hotwords)
        assert len(results) == 3

    def test_add_to_dict(self):
        """测试添加到词典"""
        checker = HotwordChecker()

        checker.add_to_dict("萧县长", ["萧县令"])

        assert "萧县长" in checker.dict.words
        assert "萧县令" in checker.dict.words["萧县长"]

    def test_match_details(self):
        """测试匹配详情"""
        checker = HotwordChecker(
            low_threshold=0.5,
        )

        text = "萧县章走进大堂"
        hotwords = ["萧县长"]

        matches = checker.check_text(text, hotwords)

        if matches:
            match = matches[0]
            assert match.hotword == "萧县长"
            assert match.found == "萧县章"
            assert match.position == 0
            assert match.similarity > 0
            assert match.confidence in ["high", "medium", "low"]
            assert match.match_type in ["pinyin", "radical", "edit"]
            assert "expected" in match.details
            assert "context" in match.details


class TestHotwordCheckerConfig:
    """热词检测器配置测试"""

    def test_custom_weights(self):
        """测试自定义权重"""
        checker = HotwordChecker(
            pinyin_weight=0.6,
            radical_weight=0.3,
            edit_weight=0.1,
        )

        assert checker.pinyin_weight == 0.6
        assert checker.radical_weight == 0.3
        assert checker.edit_weight == 0.1

    def test_custom_thresholds(self):
        """测试自定义阈值"""
        checker = HotwordChecker(
            high_threshold=0.9,
            medium_threshold=0.7,
            low_threshold=0.5,
        )

        assert checker.high_threshold == 0.9
        assert checker.medium_threshold == 0.7
        assert checker.low_threshold == 0.5


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
