# -*- coding: utf-8 -*-
"""拼音 / 字形相似度工具。

直接使用 pypinyin（已在 requirements.txt 中），不再维护手写拼音映射表。
保留偏旁部首映射和编辑距离等字形相似度算法。
"""
from __future__ import annotations

from typing import Any

from pypinyin import pinyin, Style, lazy_pinyin


# ── 偏旁部首映射（用于字形相似度）──

_RADICAL_MAP = {
    '亻': ['他', '你', '们', '住', '作', '做', '什', '体', '位', '低'],
    '氵': ['河', '海', '湖', '洋', '洗', '活', '流', '深', '清', '淡'],
    '扌': ['打', '把', '拉', '找', '抓', '抱', '拆', '挂', '指', '推'],
    '口': ['叫', '吃', '喝', '听', '吹', '呀', '吧', '吗', '呢', '啊'],
    '女': ['妈', '姐', '妹', '好', '她', '姓', '娘', '婚', '嫁', '媳'],
    '木': ['树', '林', '村', '机', '杆', '板', '杯', '松', '极', '查'],
    '火': ['烧', '炒', '烤', '灯', '灭', '灵', '灾', '烟', '炸', '烂'],
    '土': ['地', '场', '城', '坐', '块', '坡', '堆', '墙', '塘', '塔'],
    '王': ['玩', '现', '理', '球', '琴', '瑞', '璃', '璧', '琉', '瑕'],
    '心': ['想', '思', '意', '感', '忘', '念', '愁', '急', '忍', '态'],
    '目': ['看', '眼', '睛', '眉', '睡', '眨', '瞧', '盯', '眯', '瞎'],
    '日': ['明', '时', '早', '晚', '晴', '暗', '晒', '映', '景', '暂'],
    '月': ['期', '朋', '服', '脸', '腰', '腿', '脑', '胸', '腹', '胜'],
    '金': ['钱', '银', '铁', '钢', '针', '钟', '铃', '铅', '镜', '错'],
    '石': ['砍', '破', '确', '碰', '磨', '砖', '矿', '硬', '碎', '碑'],
    '禾': ['和', '种', '科', '积', '称', '程', '稳', '稻', '穗', '租'],
    '纟': ['红', '绿', '给', '结', '线', '细', '织', '经', '绑', '绕'],
    '讠': ['说', '话', '语', '读', '请', '谁', '课', '谢', '记', '诗'],
    '辶': ['进', '这', '边', '过', '还', '近', '远', '连', '送', '通'],
    '阝': ['那', '都', '院', '阳', '阵', '阴', '际', '除', '附', '防'],
    '刂': ['到', '别', '刻', '刷', '刺', '制', '前', '刚', '划', '列'],
    '力': ['动', '功', '加', '办', '务', '助', '努', '励', '势', '勤'],
    '囗': ['国', '图', '团', '因', '围', '圈', '圆', '固', '困', '园'],
}

_CHAR_TO_RADICAL: dict[str, list[str]] = {}
for radical, chars in _RADICAL_MAP.items():
    for char in chars:
        _CHAR_TO_RADICAL.setdefault(char, []).append(radical)


# ── 拼音 ──

def get_pinyin(char: str, with_tone: bool = False) -> str:
    """获取单个汉字的拼音。"""
    try:
        style = Style.TONE if with_tone else Style.NORMAL
        result = pinyin(char, style=style)
        return result[0][0] if result and result[0] else ''
    except Exception:
        return ''


def get_pinyin_list(text: str, with_tone: bool = False) -> list[str]:
    """获取文本的拼音列表。"""
    try:
        style = Style.TONE if with_tone else Style.NORMAL
        result = pinyin(text, style=style)
        return [item[0] for item in result if item and item[0]]
    except Exception:
        return [get_pinyin(c, with_tone) for c in text]


def get_lazy_pinyin(text: str) -> list[str]:
    """获取无声调拼音（多音字取常用音）。"""
    try:
        return lazy_pinyin(text)
    except Exception:
        return [get_pinyin(c) for c in text]


# ── 字形 ──

def get_radicals(char: str) -> list[str]:
    """获取汉字的偏旁部首。"""
    return _CHAR_TO_RADICAL.get(char, [])


def radical_similarity(s1: str, s2: str) -> float:
    """计算两个字符串的偏旁部首相似度（0-1）。"""
    if len(s1) != len(s2):
        return 0.0
    match_count = 0.0
    for c1, c2 in zip(s1, s2):
        if c1 == c2:
            match_count += 1
        else:
            r1 = set(get_radicals(c1))
            r2 = set(get_radicals(c2))
            if r1 and r2 and r1 & r2:
                match_count += 0.5
    return match_count / max(len(s1), 1)


def pinyin_similarity(s1: str, s2: str, with_tone: bool = False) -> float:
    """计算两个字符串的拼音相似度（0-1）。"""
    if len(s1) != len(s2):
        return 0.0
    p1_list = get_pinyin_list(s1, with_tone)
    p2_list = get_pinyin_list(s2, with_tone)
    match = sum(1 for a, b in zip(p1_list, p2_list) if a and b and a == b)
    return match / max(len(s1), 1)


def edit_distance(s1: str, s2: str) -> int:
    """计算编辑距离（Levenshtein）。"""
    if len(s1) < len(s2):
        return edit_distance(s2, s1)
    if not s2:
        return len(s1)
    prev = list(range(len(s2) + 1))
    for i, c1 in enumerate(s1):
        curr = [i + 1]
        for j, c2 in enumerate(s2):
            curr.append(min(prev[j + 1] + 1, curr[j] + 1, prev[j] + (c1 != c2)))
        prev = curr
    return prev[-1]


def is_similar_char(c1: str, c2: str) -> bool:
    """判断两个字是否相似（同音或形近）。"""
    if c1 == c2:
        return True
    p1, p2 = get_pinyin(c1), get_pinyin(c2)
    if p1 and p2 and p1 == p2:
        return True
    r1, r2 = set(get_radicals(c1)), set(get_radicals(c2))
    return bool(r1 and r2 and r1 & r2)
