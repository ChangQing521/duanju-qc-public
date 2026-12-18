# -*- coding: utf-8 -*-
"""
多Agent协作架构 - 独立服务模块

提供基于多Agent协作的字幕校对服务，包括：
- OrchestratorAgent: 协调器，负责任务调度和结果聚合
- BasicAgent: 基础校对，字数检测、格式检查
- SemanticAgent: 语义校对，对照剧本检查错字
- SplitterAgent: 断句优化，智能断句保护词语完整性
- ValidatorAgent: 质量验证，二次审核纠正AI错误
- FormatterAgent: 格式规范，输出标准化
- HotwordExtractorAgent: 专有名词提取，从剧本中提取热词
- HotwordChecker: 热词检测器，多维度相似度计算
"""

__version__ = "2.0.0"

from .orchestrator import OrchestratorAgent
from .models import AgentReport, ValidationResult
from .shared_context import SharedContext  # 向后兼容
from .config import AgentConfig
from .hotword_extractor import HotwordExtractorAgent, extract_hotwords_from_script
from .hotword_checker import HotwordChecker, HotwordMatch
from .logger import agent_logger, log_task, AgentLogger
from .models import JobContext, Proposal, ProofreadResult, ValidationDecision
from .resolver import ConflictResolver

__all__ = [
    "OrchestratorAgent",
    "SharedContext",
    "AgentReport",
    "ValidationResult",
    "AgentConfig",
    "HotwordExtractorAgent",
    "HotwordChecker",
    "HotwordMatch",
    "extract_hotwords_from_script",
    "agent_logger",
    "log_task",
    "AgentLogger",
    "JobContext",
    "Proposal",
    "ProofreadResult",
    "ValidationDecision",
    "ConflictResolver",
]
