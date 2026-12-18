# -*- coding: utf-8 -*-
"""
专有名词提取Agent - 从剧本中自动提取人名、地名、专有名词

功能：
1. 从剧本中提取人名
2. 从剧本中提取地名
3. 从剧本中提取称谓
4. 从剧本中提取物品名
5. 自动生成热词列表
"""

from __future__ import annotations

import time
import json
import logging
from typing import Any

from ..deepseek import DeepSeekError
from .base_agent import AIAgent
from .models import AgentReport, JobContext
from .models import AgentExecution, JobContext

logger = logging.getLogger(__name__)


class HotwordExtractorAgent(AIAgent):
    """
    专有名词提取Agent

    从剧本中自动提取人名、地名、专有名词，用于热词检测
    """

    def __init__(self, **kwargs):
        super().__init__("hotword_extractor", priority=5, **kwargs)

    def can_run(self, context: JobContext) -> bool:
        """需要配置AI且有剧本文本才能运行"""
        return (
            context.config.enable_hotword_extractor
            and context.settings.configured
            and bool(context.script_text.strip())
        )

    def execute(self, context: JobContext) -> AgentReport:
        """执行专有名词提取"""
        execution, _hotwords = self.extract(context)
        return execution.report

    def extract(self, context: JobContext) -> tuple[AgentExecution, list[str]]:
        """从只读剧本快照提取热词。"""
        start_time = time.time()

        try:
            # 提取专有名词
            hotwords = self._extract_hotwords(context)

            # 生成报告
            elapsed_ms = int((time.time() - start_time) * 1000)
            report = AgentReport(
                agent_name=self.name,
                status="success",
                issues_found=0,
                corrections_made=0,
                execution_time_ms=elapsed_ms,
                details={
                    "extracted_count": len(hotwords),
                    "hotwords": hotwords[:20],  # 只显示前20个
                },
            )

            logger.info(f"专有名词提取完成: {len(hotwords)} 个")
            return AgentExecution(report=report, metadata={"hotwords": hotwords}), hotwords

        except DeepSeekError as exc:
            logger.error(f"专有名词提取AI调用失败: {exc}")
            return AgentExecution(report=AgentReport(
                agent_name=self.name,
                status="failed",
                details={"error": str(exc)},
            )), []
        except Exception as exc:
            logger.error(f"专有名词提取失败: {exc}", exc_info=True)
            return AgentExecution(report=AgentReport(
                agent_name=self.name,
                status="failed",
                details={"error": str(exc)},
            )), []

    def _extract_hotwords(self, context: JobContext) -> list[str]:
        """从剧本中提取专有名词"""
        script_text = context.script_text

        # 截断过长的剧本（避免token限制）
        max_length = 3000
        if len(script_text) > max_length:
            script_text = script_text[:max_length] + "..."

        # 构建提示词
        messages = self._build_messages(script_text)

        # 调用AI
        parsed = self.call_ai_with_json(messages, allow_truncated_list=True)

        # 解析结果
        hotwords = self._parse_hotwords(parsed)

        # 过滤和清理
        hotwords = self._filter_hotwords(hotwords)

        return hotwords

    def _build_messages(self, script_text: str) -> list[dict[str, str]]:
        """构建AI消息"""
        system_prompt = """你是一个中文剧本分析助手。请从剧本的【台词内容】中提取字幕断句时绝对不能拆开的热词。

## 提取规则
1. 只提取【台词】中的热词，即角色冒号后面的内容
2. 不要提取场景描述（▲开头）、人物列表、动作描写等
3. 提取以下类型：
   - 人名（角色名，如：沈瑶、生生、江怀安）
   - 称谓（如：娘亲、表哥、老夫人）
   - 地名（如：侯府、太傅府、天界）
   - 物品名（如：断脉草、通天镜、诅咒人偶）
   - 专有名词（如：送子仙童、子嗣莲灯）
   - 通用分词器容易拆错的剧情复合词（如：星铁矿、攻城锤、主防区、强剪切力）
4. 每个词必须是 2 到 9 个字，且在台词中原样出现
5. 不要提取通用分词器已能正确识别的普通词汇（如：肚子、眼睛、声音、时候）
6. 不要重复提取相同词语

## 输出格式
只返回 JSON 数组，不要返回任何其他内容。
示例：["沈瑶", "生生", "侯府", "断脉草", "送子仙童"]"""

        user_prompt = f"""请从以下剧本中提取热词：

{script_text}"""

        return [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

    def _parse_hotwords(self, payload: dict[str, Any] | list[Any]) -> list[str]:
        """解析AI响应"""
        # 尝试多种方式提取热词列表

        if isinstance(payload, list):
            return [str(word).strip() for word in payload if isinstance(word, str) and word.strip()]

        # 方式1：直接获取hotwords字段
        if "hotwords" in payload:
            hotwords = payload["hotwords"]
            if isinstance(hotwords, list):
                return [str(w).strip() for w in hotwords if isinstance(w, str) and w.strip()]

        # 方式2：获取choices字段（OpenAI格式）
        if "choices" in payload:
            choices = payload["choices"]
            if isinstance(choices, list) and choices:
                message = choices[0].get("message", {})
                content = message.get("content", "")
                if content:
                    return self._extract_from_content(content)

        # 方式3：获取content字段
        if "content" in payload:
            content = payload["content"]
            if isinstance(content, str):
                return self._extract_from_content(content)

        # 方式4：尝试从reasoning_content提取
        if "reasoning_content" in payload:
            content = payload["reasoning_content"]
            if isinstance(content, str):
                return self._extract_from_content(content)

        return []

    def _extract_from_content(self, content: str) -> list[str]:
        """从文本内容中提取热词列表"""
        import re

        # 尝试提取JSON数组（使用非贪婪匹配）
        json_match = re.search(r'\[[\s\S]*?\]', content)
        if json_match:
            try:
                result = json.loads(json_match.group())
                if isinstance(result, list):
                    return [str(w).strip() for w in result if isinstance(w, str) and w.strip()]
            except json.JSONDecodeError:
                pass

        # 尝试按行分割
        lines = content.strip().split('\n')
        hotwords = []
        for line in lines:
            line = line.strip()
            if line and not line.startswith('#') and not line.startswith('//'):
                # 移除可能的编号或符号
                line = re.sub(r'^[\d\.\-\*\•\s]+', '', line).strip()
                # 支持逗号分隔的多热词格式
                if ',' in line or '，' in line:
                    parts = re.split(r'[,，]', line)
                    for part in parts:
                        part = part.strip()
                        if part and len(part) <= 9:
                            hotwords.append(part)
                elif line and len(line) <= 9:
                    hotwords.append(line)

        return hotwords

    def _filter_hotwords(self, hotwords: list[str]) -> list[str]:
        """过滤和清理热词"""
        filtered = []

        # 常见的非热词（需要过滤的）
        stop_words = {
            '的', '了', '是', '在', '我', '你', '他', '她', '它',
            '这', '那', '有', '不', '人', '大', '小', '上', '下',
            '来', '去', '说', '看', '听', '想', '知道', '可以',
            '什么', '怎么', '为什么', '哪里', '谁', '几', '多少',
            '肚子', '眼睛', '声音', '时候', '地方', '东西', '事情',
        }

        for word in hotwords:
            # 跳过空词
            if not word or not word.strip():
                continue

            word = word.strip()

            # 九字是视频转 SRT 的业务硬上限。
            if len(word) > 9:
                continue

            # 跳过停用词
            if word in stop_words:
                continue

            # 跳过纯数字
            if word.isdigit():
                continue

            # 跳过单个字符（除非是常见姓氏）
            # 百家姓常见姓氏（覆盖约80%的中国人口）
            common_surnames = set(
                '赵钱孙李周吴郑王冯陈褚卫蒋沈韩杨朱秦尤许何吕施张孔曹严华金魏陶姜'
                '戚谢邹喻柏水窦章云苏潘葛奚范彭郎鲁韦昌马苗凤花方俞任袁柳鲍史唐'
                '费廉岑薛雷贺倪汤滕殷罗毕郝邬安常乐于时傅皮卞齐康伍余元卜顾孟平'
                '黄和穆萧尹姚邵湛汪祁毛禹狄米贝明臧计伏成戴谈宋茅庞熊纪舒屈项祝'
                '董梁杜阮蓝闵席季麻强贾路娄危江童颜郭梅盛林刁钟徐邱骆高夏蔡田樊'
                '胡凌霍虞万支柯咸管卢莫经房裘缪干解应宗丁宣贲邓郁单杭洪包诸左石'
                '崔吉钮龚程嵇邢滑裴陆荣翁荀羊於惠甄魏家封芮羿储靳汲邴糜松井段富'
                '巫乌焦巴弓牧隗山谷车侯宓蓬全郗班仰秋仲伊宫宁仇栾暴甘钭厉戎祖武'
                '符刘景詹束龙叶幸司韶郜黎蓟薄印宿白怀蒲邰从鄂索咸籍赖卓蔺屠蒙池'
                '乔阴郁胥能苍双闻莘党翟谭贡劳逄姬申扶堵冉宰雍却璩桑桂濮牛寿通边'
                '扈燕冀郏浦尚农温别庄晏柴瞿阎充慕连茹习宦艾鱼容向古易慎戈廖庚终'
                '暨居衡步都耿满弘匡国文寇广禄阙东沃利蔚越夔隆师巩厍聂晁勾敖融冷'
                '訾辛阚那简饶空曾毋沙养须丰巢关蒯相查后荆红游竺权逯盖益桓公'
            )
            if len(word) == 1 and word not in common_surnames:
                continue

            filtered.append(word)

        # 去重并保持顺序
        seen = set()
        unique = []
        for word in filtered:
            if word not in seen:
                seen.add(word)
                unique.append(word)

        return unique


def extract_hotwords_from_script(
    script_text: str,
    settings: Any,
    client: Any = None,
) -> list[str]:
    """
    便捷函数：从剧本中提取热词

    Args:
        script_text: 剧本文本
        settings: DeepSeek设置
        client: DeepSeek客户端（可选）

    Returns:
        list[str]: 热词列表
    """
    from .config import AgentConfig
    from .models import JobContext

    # 创建临时只读快照
    context = JobContext.create(
        entries=[],
        script_text=script_text,
        config=AgentConfig(),
        settings=settings,
    )

    # 创建提取器
    extractor = HotwordExtractorAgent(client=client, settings=settings)

    # 执行提取
    execution, hotwords = extractor.extract(context)

    if execution.report.status == "success":
        return hotwords
    else:
        logger.error(f"热词提取失败: {execution.report.details}")
        return []
