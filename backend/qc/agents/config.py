# -*- coding: utf-8 -*-
"""
Agent服务配置管理
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
import json
import logging

logger = logging.getLogger(__name__)


# 默认配置
# DEFAULT_CONFIG 由 AgentConfig dataclass 字段自动生成，消除双重维护。
# 如需改默认值，只改 dataclass 字段定义。


@dataclass
class AgentConfig:
    """Agent服务配置"""

    def __post_init__(self) -> None:
        self.validate()

    # 基础配置
    max_chars: int = 9
    max_split_retries: int = 3
    retry_delay_ms: int = 100
    context_window: int = 2
    batch_size: int = 20
    max_ai_workers: int = 20

    # 验证配置
    validation_strategy: str = "smart"  # none, sample, smart, all
    sample_rate: float = 0.2

    # AI配置
    ai_timeout: float = 120.0
    max_retries: int = 3
    max_ai_calls: int = 100

    # Agent开关
    enable_basic_agent: bool = True
    enable_semantic_agent: bool = True
    enable_splitter_agent: bool = True
    enable_validator_agent: bool = True
    enable_formatter_agent: bool = True
    enable_hotword_extractor: bool = True  # 专有名词提取

    # 热词检测配置
    hotword_dict_path: str = ""  # 自定义词典路径
    hotword_pinyin_weight: float = 0.5  # 拼音相似度权重
    hotword_radical_weight: float = 0.2  # 偏旁相似度权重
    hotword_edit_weight: float = 0.3  # 编辑距离权重
    hotword_high_threshold: float = 0.85  # 高置信度阈值
    hotword_medium_threshold: float = 0.65  # 中置信度阈值
    hotword_low_threshold: float = 0.5  # 低置信度阈值

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AgentConfig":
        """从字典创建配置"""
        config = cls()
        for key, value in data.items():
            if hasattr(config, key):
                # 类型验证和转换
                current_value = getattr(config, key)
                try:
                    if isinstance(current_value, bool) and not isinstance(value, bool):
                        if isinstance(value, str):
                            value = value.lower() in ('true', '1', 'yes')
                        else:
                            value = bool(value)
                    elif isinstance(current_value, int) and not isinstance(value, int):
                        value = int(value)
                    elif isinstance(current_value, float) and not isinstance(value, (int, float)):
                        value = float(value)
                    setattr(config, key, value)
                except (ValueError, TypeError) as exc:
                    logger.warning(f"配置项 {key} 类型转换失败: {exc}，使用默认值")
        config.validate()
        return config

    def validate(self) -> None:
        """校验会影响运行安全和成本的配置范围。"""
        ranges = {
            "max_chars": (1, 100),
            "max_split_retries": (0, 10),
            "retry_delay_ms": (0, 60000),
            "context_window": (0, 20),
            "batch_size": (1, 200),
            "max_ai_workers": (1, 32),
            "ai_timeout": (0.1, 600.0),
            "max_retries": (0, 10),
            "max_ai_calls": (1, 1000),
            "sample_rate": (0.0, 1.0),
        }
        for field_name, (minimum, maximum) in ranges.items():
            value = getattr(self, field_name)
            if not minimum <= value <= maximum:
                raise ValueError(f"{field_name} 必须在 {minimum} 到 {maximum} 之间")
        if self.validation_strategy not in {"none", "sample", "smart", "all"}:
            raise ValueError("validation_strategy 必须是 none、sample、smart 或 all")

    @classmethod
    def load(cls, path: str | Path | None = None) -> "AgentConfig":
        """从文件加载配置"""
        if path is None:
            path = Path(__file__).parent / "config.json"

        path = Path(path)
        if not path.exists():
            return cls()

        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return cls.from_dict(data)
        except json.JSONDecodeError as exc:
            logger.error(f"配置文件JSON解析失败: {exc}")
            return cls()
        except Exception as exc:
            logger.error(f"配置文件加载失败: {exc}")
            return cls()

    def save(self, path: str | Path | None = None) -> None:
        """保存配置到文件"""
        if path is None:
            path = Path(__file__).parent / "config.json"

        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)

        data = {
            "max_chars": self.max_chars,
            "max_split_retries": self.max_split_retries,
            "retry_delay_ms": self.retry_delay_ms,
            "context_window": self.context_window,
            "batch_size": self.batch_size,
            "max_ai_workers": self.max_ai_workers,
            "validation_strategy": self.validation_strategy,
            "sample_rate": self.sample_rate,
            "ai_timeout": self.ai_timeout,
            "max_retries": self.max_retries,
            "max_ai_calls": self.max_ai_calls,
            "enable_basic_agent": self.enable_basic_agent,
            "enable_semantic_agent": self.enable_semantic_agent,
            "enable_splitter_agent": self.enable_splitter_agent,
            "enable_validator_agent": self.enable_validator_agent,
            "enable_formatter_agent": self.enable_formatter_agent,
            "enable_hotword_extractor": self.enable_hotword_extractor,
            "hotword_dict_path": self.hotword_dict_path,
            "hotword_pinyin_weight": self.hotword_pinyin_weight,
            "hotword_radical_weight": self.hotword_radical_weight,
            "hotword_edit_weight": self.hotword_edit_weight,
            "hotword_high_threshold": self.hotword_high_threshold,
            "hotword_medium_threshold": self.hotword_medium_threshold,
            "hotword_low_threshold": self.hotword_low_threshold,
        }

        path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def to_dict(self) -> dict[str, Any]:
        """转换为字典"""
        return {
            "max_chars": self.max_chars,
            "max_split_retries": self.max_split_retries,
            "retry_delay_ms": self.retry_delay_ms,
            "context_window": self.context_window,
            "batch_size": self.batch_size,
            "max_ai_workers": self.max_ai_workers,
            "validation_strategy": self.validation_strategy,
            "sample_rate": self.sample_rate,
            "ai_timeout": self.ai_timeout,
            "max_retries": self.max_retries,
            "max_ai_calls": self.max_ai_calls,
            "enable_basic_agent": self.enable_basic_agent,
            "enable_semantic_agent": self.enable_semantic_agent,
            "enable_splitter_agent": self.enable_splitter_agent,
            "enable_validator_agent": self.enable_validator_agent,
            "enable_formatter_agent": self.enable_formatter_agent,
            "enable_hotword_extractor": self.enable_hotword_extractor,
            "hotword_dict_path": self.hotword_dict_path,
            "hotword_pinyin_weight": self.hotword_pinyin_weight,
            "hotword_radical_weight": self.hotword_radical_weight,
            "hotword_edit_weight": self.hotword_edit_weight,
            "hotword_high_threshold": self.hotword_high_threshold,
            "hotword_medium_threshold": self.hotword_medium_threshold,
            "hotword_low_threshold": self.hotword_low_threshold,
        }

# ── 从 dataclass 自动生成默认配置字典（单一事实来源）──
def _derive_defaults() -> dict[str, Any]:
    """从 AgentConfig 的 dataclass 字段提取默认值。"""
    import dataclasses
    defaults = {}
    for f in dataclasses.fields(AgentConfig):
        if f.default is not dataclasses.MISSING:
            defaults[f.name] = f.default
        elif f.default_factory is not dataclasses.MISSING:
            defaults[f.name] = f.default_factory()
    return defaults


DEFAULT_CONFIG = _derive_defaults()

