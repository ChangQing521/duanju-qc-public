# -*- coding: utf-8 -*-
"""
Agent基类 - 所有Agent的基础抽象类
"""

from __future__ import annotations

from abc import ABC, abstractmethod
import time
import logging
import threading

from ..deepseek import DeepSeekClient, DeepSeekError, HttpxChatTransport
from ..settings import DeepSeekSettings
from .models import AgentReport, JobContext
from .config import AgentConfig
from .logger import agent_logger

logger = logging.getLogger(__name__)


class BaseAgent(ABC):
    """
    Agent基类

    所有Agent都应继承此类并实现execute方法
    """

    def __init__(self, name: str, priority: int = 0):
        """
        初始化Agent

        Args:
            name: Agent名称
            priority: 优先级（用于冲突解决，数值越大优先级越高）
        """
        self.name = name
        self.priority = priority

    @abstractmethod
    def execute(self, context: JobContext) -> AgentReport:
        """
        执行Agent任务

        Args:
            context: 共享上下文

        Returns:
            AgentReport: 执行报告
        """
        pass

    def can_run(self, context: JobContext) -> bool:
        """
        检查是否满足运行条件

        Args:
            context: 共享上下文

        Returns:
            bool: 是否可以运行
        """
        return True

    def get_dependencies(self) -> list[str]:
        """
        获取依赖的Agent名称

        Returns:
            list[str]: 依赖的Agent名称列表
        """
        return []

    def _measure_time(self, func, *args, **kwargs):
        """测量函数执行时间"""
        start = time.time()
        result = func(*args, **kwargs)
        elapsed_ms = int((time.time() - start) * 1000)
        return result, elapsed_ms


class AIAgent(BaseAgent):
    """
    需要AI调用的Agent基类

    提供AI调用的通用功能
    """

    def __init__(
        self,
        name: str,
        priority: int = 0,
        client: DeepSeekClient | None = None,
        settings: DeepSeekSettings | None = None,
        config: AgentConfig | None = None,
    ):
        """
        初始化AI Agent

        Args:
            name: Agent名称
            priority: 优先级
            client: DeepSeek客户端（可选）
            settings: DeepSeek设置（可选）
            config: Agent配置（可选）
        """
        super().__init__(name, priority)
        self.client = client or DeepSeekClient()
        self.settings = settings
        self.config = config or AgentConfig()
        self._call_count = 0
        self._call_count_lock = threading.Lock()
        self._chat_adapter = None

    def _get_chat_adapter(self):
        if self._chat_adapter is None:
            from .chat_adapter import DeepSeekChatAdapter
            self._chat_adapter = DeepSeekChatAdapter(self.client)
        return self._chat_adapter

    def call_ai(
        self,
        messages: list[dict[str, str]],
        timeout: float | None = None,
        task_id: str | None = None,
        operation: str = "chat_completion",
    ) -> str:
        """
        调用AI接口

        Args:
            messages: 消息列表
            timeout: 超时时间（秒）
            task_id: 任务ID（用于日志记录）
            operation: 操作名称（用于日志记录）

        Returns:
            str: AI响应内容

        Raises:
            DeepSeekError: AI调用失败
        """
        if self.settings is None:
            raise DeepSeekError("未配置AI设置")

        if timeout is None:
            timeout = self.config.ai_timeout

        # 准备输入数据（用于日志）
        input_data = {
            "model": self.settings.model,
            "messages_count": len(messages),
            "timeout": timeout,
        }

        last_error: Exception | None = None
        for attempt in range(self.config.max_retries + 1):
            start_time = time.time()
            try:
                with self._call_count_lock:
                    self._call_count += 1
                adapter = self._get_chat_adapter()
                content = adapter.complete(
                    messages,
                    base_url=self.settings.base_url,
                    api_key=self.settings.api_key,
                    model=self.settings.model,
                    timeout=timeout,
                )
                duration_ms = int((time.time() - start_time) * 1000)
                if task_id:
                    agent_logger.log_ai_call(
                        task_id=task_id,
                        agent_name=self.name,
                        operation=operation,
                        input_data={**input_data, "attempt": attempt + 1},
                        output_data={"content_length": len(content)},
                        duration_ms=duration_ms,
                        success=True,
                    )
                return content
            except Exception as exc:
                last_error = exc
                duration_ms = int((time.time() - start_time) * 1000)
                if task_id:
                    agent_logger.log_ai_call(
                        task_id=task_id,
                        agent_name=self.name,
                        operation=operation,
                        input_data={**input_data, "attempt": attempt + 1},
                        output_data=None,
                        duration_ms=duration_ms,
                        success=False,
                        error=str(exc),
                    )
                # HTTP 4xx request errors (except explicitly retryable ones)
                # cannot be fixed by resending identical input.
                if attempt >= self.config.max_retries or (
                    isinstance(exc, DeepSeekError) and not exc.retryable
                ):
                    break
                delay = self.config.retry_delay_ms * (2 ** attempt) / 1000
                logger.warning(
                    "%s AI调用失败，第 %s/%s 次重试: %s",
                    self.name,
                    attempt + 1,
                    self.config.max_retries,
                    exc,
                )
                time.sleep(delay)

        raise last_error or DeepSeekError("AI调用失败")

    def call_ai_with_json(
        self,
        messages: list[dict[str, str]],
        timeout: float | None = None,
        task_id: str | None = None,
        operation: str = "chat_completion_json",
        allow_truncated_list: bool = False,
    ) -> dict | list:
        """
        调用AI接口并解析JSON响应

        Args:
            messages: 消息列表
            timeout: 超时时间（秒）
            task_id: 任务ID（用于日志记录）
            operation: 操作名称（用于日志记录）

        Returns:
            dict | list: 解析后的JSON（可能是dict或list）

        Raises:
            DeepSeekError: AI调用失败或JSON解析失败
        """
        import json

        content = self.call_ai(messages, timeout, task_id, operation)

        # 优先尝试直接解析原始内容，保留数组响应
        try:
            return json.loads(content)
        except json.JSONDecodeError:
            pass

        # 直接解析失败，使用提取工具处理。
        # deepseek._extract_json_from_text 目前没有公开别名，故沿用私有函数。
        from ..deepseek import _extract_json_from_text
        json_content = _extract_json_from_text(content)

        try:
            return json.loads(json_content)
        except json.JSONDecodeError as exc:
            if allow_truncated_list and "[" in content:
                # Hotword extraction is a bounded list response. Some models
                # exhaust their output budget after emitting several valid
                # quoted terms; retain those complete terms instead of
                # discarding the entire boundary dictionary.
                import re

                values = re.findall(r'"((?:\\.|[^"\\])*)"', content)
                if values:
                    return [json.loads(f'"{value}"') for value in values]
            raise DeepSeekError(f"AI返回无效JSON: {content[:200]}") from exc
