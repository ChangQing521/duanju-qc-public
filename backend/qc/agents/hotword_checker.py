# -*- coding: utf-8 -*-
"""
热词检测器 - 高级热词检测和相似度计算

支持：
1. 多音字处理
2. 偏旁部首相似度
3. 自定义词典
4. 置信度评分
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from pathlib import Path
import json
import logging

from .pinyin_utils import (
    pinyin_similarity,
    radical_similarity,
    edit_distance,
    get_pinyin,
    get_radicals,
    is_similar_char,
)

logger = logging.getLogger(__name__)


@dataclass
class HotwordMatch:
    """热词匹配结果"""
    hotword: str  # 原始热词
    found: str  # 找到的文本
    position: int  # 位置
    similarity: float  # 相似度
    confidence: str  # 置信度：high, medium, low
    match_type: str  # 匹配类型：exact, pinyin, radical, edit
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class HotwordDict:
    """热词词典"""
    words: dict[str, list[str]] = field(default_factory=dict)  # 词 -> 同义词/变体

    @classmethod
    def load(cls, path: str | Path) -> "HotwordDict":
        """从文件加载词典"""
        path = Path(path)
        if not path.exists():
            return cls()

        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return cls(words=data)
        except Exception as e:
            logger.warning(f"加载热词词典失败: {e}")
            return cls()

    def save(self, path: str | Path) -> None:
        """保存词典到文件"""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(self.words, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def add_word(self, word: str, variants: list[str] | None = None) -> None:
        """添加热词及其变体"""
        if word not in self.words:
            self.words[word] = []
        if variants:
            self.words[word].extend(v for v in variants if v not in self.words[word])

    def get_variants(self, word: str) -> list[str]:
        """获取热词的所有变体"""
        return self.words.get(word, [])


class HotwordChecker:
    """
    热词检测器

    特点：
    1. 多维度相似度计算（拼音、偏旁、编辑距离）
    2. 置信度评分
    3. 支持自定义词典
    4. 可配置的阈值
    """

    def __init__(
        self,
        dict_path: str | Path | None = None,
        pinyin_weight: float = 0.5,
        radical_weight: float = 0.2,
        edit_weight: float = 0.3,
        high_threshold: float = 0.85,
        medium_threshold: float = 0.65,
        low_threshold: float = 0.5,
    ):
        """
        初始化热词检测器

        Args:
            dict_path: 自定义词典路径
            pinyin_weight: 拼音相似度权重
            radical_weight: 偏旁相似度权重
            edit_weight: 编辑距离权重
            high_threshold: 高置信度阈值
            medium_threshold: 中置信度阈值
            low_threshold: 低置信度阈值
        """
        # 校验权重
        total_weight = pinyin_weight + radical_weight + edit_weight
        if total_weight <= 0:
            logger.warning(f"权重总和为{total_weight}，使用默认权重")
            pinyin_weight, radical_weight, edit_weight = 0.5, 0.2, 0.3
        elif abs(total_weight - 1.0) > 0.01:
            # 归一化权重
            pinyin_weight /= total_weight
            radical_weight /= total_weight
            edit_weight /= total_weight
            logger.debug(f"权重归一化: pinyin={pinyin_weight:.2f}, radical={radical_weight:.2f}, edit={edit_weight:.2f}")

        # 校验阈值顺序
        if not (high_threshold >= medium_threshold >= low_threshold):
            logger.warning(f"阈值顺序错误: high={high_threshold}, medium={medium_threshold}, low={low_threshold}，使用默认值")
            high_threshold, medium_threshold, low_threshold = 0.85, 0.65, 0.5

        self.pinyin_weight = pinyin_weight
        self.radical_weight = radical_weight
        self.edit_weight = edit_weight
        self.high_threshold = high_threshold
        self.medium_threshold = medium_threshold
        self.low_threshold = low_threshold

        # 加载自定义词典
        if dict_path:
            self.dict = HotwordDict.load(dict_path)
        else:
            self.dict = HotwordDict()

    def check_text(
        self,
        text: str,
        hotwords: list[str],
        custom_dict: dict[str, list[str]] | None = None,
    ) -> list[HotwordMatch]:
        """
        检查文本中的热词

        Args:
            text: 文本
            hotwords: 热词列表
            custom_dict: 自定义词典（临时）
                - 键：热词
                - 值：热词的变体列表
                - 注意：变体长度应该与热词相同，否则滑动窗口可能无法匹配

        Returns:
            list[HotwordMatch]: 匹配结果列表
        """
        matches = []

        logger.debug(f"热词检测开始: 文本长度={len(text)}, 热词数量={len(hotwords)}")

        for hotword in hotwords:
            # 获取热词的所有变体
            variants = self._get_all_variants(hotword, custom_dict)
            logger.debug(f"检查热词: {hotword}, 变体数量={len(variants)}")

            # 检查完全匹配
            if hotword in text:
                continue  # 完全匹配，跳过

            # 检查变体匹配
            found_exact = False
            for variant in variants:
                if variant in text:
                    found_exact = True
                    break

            if found_exact:
                continue

            # 滑动窗口检查相似词
            hotword_len = len(hotword)
            for i in range(len(text) - hotword_len + 1):
                substr = text[i : i + hotword_len]

                # 跳过完全相同的
                if substr == hotword:
                    continue

                # 计算相似度和置信度
                similarity, confidence, match_type = self._calculate_similarity(
                    substr, hotword
                )

                # 根据置信度阈值过滤
                if confidence != "none":
                    matches.append(HotwordMatch(
                        hotword=hotword,
                        found=substr,
                        position=i,
                        similarity=similarity,
                        confidence=confidence,
                        match_type=match_type,
                        details={
                            "expected": hotword,
                            "context": text[max(0, i-5):i+hotword_len+5],
                        },
                    ))
                    # 每个热词在一条字幕中只报一次（最高置信度的）
                    break

        # 按置信度排序（high > medium > low）
        confidence_order = {"high": 0, "medium": 1, "low": 2}
        matches.sort(key=lambda m: confidence_order.get(m.confidence, 3))

        return matches

    def _get_all_variants(
        self,
        hotword: str,
        custom_dict: dict[str, list[str]] | None = None,
    ) -> list[str]:
        """获取热词的所有变体"""
        variants = set()

        # 从内置词典获取
        variants.update(self.dict.get_variants(hotword))

        # 从自定义词典获取
        if custom_dict and hotword in custom_dict:
            variants.update(custom_dict[hotword])

        return list(variants)

    def _calculate_similarity(
        self,
        s1: str,
        s2: str,
    ) -> tuple[float, str, str]:
        """
        计算综合相似度

        Returns:
            tuple[float, str, str]: (相似度, 置信度, 匹配类型)
        """
        if len(s1) != len(s2):
            return 0.0, "none", "none"

        # 1. 拼音相似度
        pinyin_sim = pinyin_similarity(s1, s2)

        # 2. 偏旁部首相似度
        radical_sim = radical_similarity(s1, s2)

        # 3. 编辑距离相似度
        dist = edit_distance(s1, s2)
        max_len = max(len(s1), len(s2))
        edit_sim = 1.0 - (dist / max_len) if max_len > 0 else 1.0

        # 综合相似度
        overall_similarity = (
            self.pinyin_weight * pinyin_sim +
            self.radical_weight * radical_sim +
            self.edit_weight * edit_sim
        )

        # 判断匹配类型
        match_type = "edit"
        if pinyin_sim >= 0.9:
            match_type = "pinyin"
        elif radical_sim >= 0.5:
            match_type = "radical"

        # 判断置信度
        confidence = "none"
        if overall_similarity >= self.high_threshold:
            confidence = "high"
        elif overall_similarity >= self.medium_threshold:
            confidence = "medium"
        elif overall_similarity >= self.low_threshold:
            confidence = "low"

        return overall_similarity, confidence, match_type

    def batch_check(
        self,
        texts: list[str],
        hotwords: list[str],
    ) -> list[list[HotwordMatch]]:
        """
        批量检查多个文本

        Args:
            texts: 文本列表
            hotwords: 热词列表

        Returns:
            list[list[HotwordMatch]]: 每个文本的匹配结果
        """
        return [self.check_text(text, hotwords) for text in texts]

    def add_to_dict(self, word: str, variants: list[str] | None = None) -> None:
        """添加热词到词典"""
        self.dict.add_word(word, variants)

    def save_dict(self, path: str | Path) -> None:
        """保存词典"""
        self.dict.save(path)


def create_checker_from_config(config: dict[str, Any]) -> HotwordChecker:
    """
    从配置创建热词检测器

    Args:
        config: 配置字典

    Returns:
        HotwordChecker: 热词检测器实例
    """
    return HotwordChecker(
        dict_path=config.get("dict_path"),
        pinyin_weight=config.get("pinyin_weight", 0.5),
        radical_weight=config.get("radical_weight", 0.2),
        edit_weight=config.get("edit_weight", 0.3),
        high_threshold=config.get("high_threshold", 0.85),
        medium_threshold=config.get("medium_threshold", 0.65),
        low_threshold=config.get("low_threshold", 0.5),
    )
