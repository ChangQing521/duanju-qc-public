# -*- coding: utf-8 -*-
"""
质量验证Agent - 二次审核，纠正AI错误，提升准确率

核心理念：用AI验证AI，形成交叉验证
"""

from __future__ import annotations

import time
import json
import logging
from typing import Any
import random

from ..subtitle import SubtitleEntry, effective_char_count
from ..srt_writer import SubtitleCorrection
from ..deepseek import DeepSeekError
from .base_agent import AIAgent
from .models import AgentReport, JobContext
from .models import JobContext, ValidationDecision

logger = logging.getLogger(__name__)


class ValidatorAgent(AIAgent):
    """
    质量验证Agent

    验证维度：
    1. 规则合规性验证（每段≤9字、无标点等）
    2. 语义正确性验证（修正后是否语义通顺）
    3. 一致性验证（同一名字前后是否一致）
    """

    def __init__(self, **kwargs):
        super().__init__("validator", priority=4, **kwargs)

    def can_run(self, context: JobContext) -> bool:
        """需要配置AI才能运行"""
        return context.config.enable_validator_agent and context.settings.configured

    def execute(self, context: JobContext) -> AgentReport:
        """执行质量验证"""
        _decisions, report = self.validate(context, context.corrections.copy())
        return report

    def validate(
        self,
        context: JobContext,
        corrections: dict[int, SubtitleCorrection],
    ) -> tuple[list[ValidationDecision], AgentReport]:
        """验证候选修正并返回不可变决策，不修改输入。"""
        start_time = time.time()

        try:
            if not corrections:
                logger.info("没有需要验证的修正")
                return [], AgentReport(
                    agent_name=self.name,
                    status="success",
                    issues_found=0,
                    corrections_made=0,
                )

            # 根据验证策略选择要验证的修正
            to_validate = self._select_corrections_to_validate(corrections, context)

            if not to_validate:
                logger.info("没有选中需要验证的修正")
                return [], AgentReport(
                    agent_name=self.name,
                    status="success",
                    issues_found=0,
                    corrections_made=0,
                )

            # 执行验证
            validation_results = self._batch_validate(to_validate, context)

            # 处理验证结果
            decisions: list[ValidationDecision] = []
            rejected = []
            modified = []

            for idx, result in validation_results.items():
                if result["status"] == "rejected":
                    rejected.append({
                        "subtitle_index": idx,
                        "original_correction": corrections[idx],
                        "rejection_reason": result.get("reason", ""),
                    })
                    decisions.append(ValidationDecision(
                        source_index=idx,
                        status="rejected",
                        reason=result.get("reason", ""),
                    ))

                elif result["status"] == "modified":
                    segments = tuple(result.get("segments", []))
                    modified.append({
                        "subtitle_index": idx,
                        "new_segments": list(segments),
                    })
                    decisions.append(ValidationDecision(
                        source_index=idx,
                        status="modified",
                        reason=result.get("reason", ""),
                        segments=segments,
                    ))
                else:
                    decisions.append(ValidationDecision(
                        source_index=idx,
                        status="passed",
                        reason=result.get("reason", ""),
                    ))

            validation_results = {
                "total_checked": len(to_validate),
                "passed": len(to_validate) - len(rejected) - len(modified),
                "rejected": len(rejected),
                "modified": len(modified),
                "rejected_details": rejected,
                "modified_details": modified,
            }

            # 生成报告
            elapsed_ms = int((time.time() - start_time) * 1000)
            report = AgentReport(
                agent_name=self.name,
                status="success",
                issues_found=len(rejected) + len(modified),
                corrections_made=len(modified),
                execution_time_ms=elapsed_ms,
                details=validation_results,
            )

            logger.info(
                f"质量验证完成: 检查 {len(to_validate)} 个修正，"
                f"拒绝 {len(rejected)} 个，修改 {len(modified)} 个"
            )
            return decisions, report

        except DeepSeekError as exc:
            logger.error(f"质量验证AI调用失败: {exc}")
            return [], AgentReport(
                agent_name=self.name,
                status="failed",
                details={"error": str(exc)},
            )
        except Exception as exc:
            logger.error(f"质量验证失败: {exc}", exc_info=True)
            return [], AgentReport(
                agent_name=self.name,
                status="failed",
                details={"error": str(exc)},
            )

    def _select_corrections_to_validate(
        self,
        corrections: dict[int, SubtitleCorrection],
        context: JobContext,
    ) -> dict[int, SubtitleCorrection]:
        """根据验证策略选择要验证的修正"""
        strategy = context.config.validation_strategy

        if strategy == "none":
            return {}

        if strategy == "all":
            return corrections

        if strategy == "sample":
            # 使用任务ID派生稳定种子，保证同一任务可复现
            sample_rate = context.config.sample_rate
            sample_size = max(1, int(len(corrections) * sample_rate))
            seed = getattr(context, "task_id", "") or context.script_text
            rng = random.Random(seed)
            sampled_keys = rng.sample(sorted(corrections.keys()), sample_size)
            return {k: corrections[k] for k in sampled_keys}

        if strategy == "smart":
            # 智能选择：验证高风险修正
            to_validate = {}

            for idx, correction in corrections.items():
                if self._is_high_risk(correction, context):
                    to_validate[idx] = correction

            # 如果高风险太少，补充一些随机的
            if len(to_validate) < 3 and len(corrections) > 3:
                remaining = {
                    k: v for k, v in corrections.items()
                    if k not in to_validate
                }
                sample_size = min(3 - len(to_validate), len(remaining))
                if sample_size > 0:
                    seed = getattr(context, "task_id", "") or context.script_text
                    rng = random.Random(seed)
                    sampled = rng.sample(sorted(remaining.keys()), sample_size)
                    for k in sampled:
                        to_validate[k] = remaining[k]

            return to_validate

        return corrections

    def _is_high_risk(
        self,
        correction: SubtitleCorrection,
        context: JobContext,
    ) -> bool:
        """判断是否是高风险修正"""
        # 专名修正
        if "name_error" in correction.issue_types:
            return True

        # 大幅改动
        original_len = len(correction.original_text)
        corrected_len = sum(len(s) for s in correction.corrected_segments)
        if original_len > 0 and abs(corrected_len - original_len) / original_len > 0.3:
            return True

        # 包含数字转换
        for segment in correction.corrected_segments:
            if any(c.isdigit() for c in segment) != any(
                c.isdigit() for c in correction.original_text
            ):
                return True

        return False

    def _batch_validate(
        self,
        corrections: dict[int, SubtitleCorrection],
        context: JobContext,
    ) -> dict[int, dict[str, Any]]:
        """批量验证"""
        results = {}

        # 构建验证请求
        validation_items = []
        for idx, correction in corrections.items():
            # 获取原始字幕
            entry = context.get_entry_by_index(idx)
            if not entry:
                continue

            validation_items.append({
                "subtitle_index": idx,
                "original_text": correction.original_text or entry.text,
                "corrected_segments": correction.corrected_segments,
                "issue_types": correction.issue_types,
                "reason": correction.reason,
            })

        if not validation_items:
            return results

        # 构建消息
        messages = self._build_validation_messages(validation_items, context)

        # 调用AI
        parsed = self.call_ai_with_json(messages)

        # 解析结果
        raw_results = parsed.get("validations", [])
        if not isinstance(raw_results, list):
            return results

        for raw in raw_results:
            if not isinstance(raw, dict):
                continue

            idx = raw.get("subtitle_index")
            if idx is None or idx not in corrections:
                continue

            status = raw.get("status", "passed")
            if status not in ("passed", "rejected", "modified"):
                status = "passed"

            results[idx] = {
                "status": status,
                "reason": raw.get("reason", ""),
                "segments": raw.get("segments", []),
            }

        return results

    def _build_validation_messages(
        self,
        items: list[dict[str, Any]],
        context: JobContext,
    ) -> list[dict[str, str]]:
        """构建验证消息"""
        max_chars = context.max_chars
        system_prompt = f"""你是字幕校对质量验证助手。请验证以下修正是否正确。

## 验证维度
1. **规则合规性**：
   - 每段不超过{max_chars}个有效字
   - 不含标点符号和空格
   - 不以虚词开头

2. **语义正确性**：
   - 修正后是否语义通顺
   - 是否改变了原意
   - 专名是否正确

3. **一致性**：
   - 同一名字前后是否一致
   - 上下文是否连贯

## 输出格式
只返回JSON：
{{
  "validations": [
    {{
      "subtitle_index": 数字,
      "status": "passed" 或 "rejected" 或 "modified",
      "reason": "判断依据",
      "segments": ["修改后的段落"] // 仅当status为modified时
    }}
  ]
}}

如果修正正确，status为"passed"。
如果修正有误且无法修复，status为"rejected"。
如果修正有误但可以修复，status为"modified"并提供修复后的segments。"""

        user_content = json.dumps(
            {"items": items},
            ensure_ascii=False,
        )

        return [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
        ]
