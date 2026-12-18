# -*- coding: utf-8 -*-
"""
Agent日志系统

提供：
1. 任务级别日志记录
2. Agent执行日志
3. AI调用日志
4. 错误和异常日志
5. 日志文件输出
"""

from __future__ import annotations

import logging
import logging.handlers
import json
import time
import sys
from pathlib import Path
from typing import Any
from datetime import datetime
from contextlib import contextmanager
from dataclasses import dataclass, field
import threading


# 日志目录
LOG_DIR = Path(__file__).parent.parent.parent / "logs" / "agents"
LOG_DIR.mkdir(parents=True, exist_ok=True)


@dataclass
class TaskLog:
    """任务日志记录"""
    task_id: str
    start_time: float
    end_time: float | None = None
    status: str = "running"  # running, success, failed
    phases: list[dict[str, Any]] = field(default_factory=list)
    ai_calls: list[dict[str, Any]] = field(default_factory=list)
    errors: list[dict[str, Any]] = field(default_factory=list)
    statistics: dict[str, Any] = field(default_factory=dict)
    details: dict[str, Any] = field(default_factory=dict)

    @property
    def duration_ms(self) -> int:
        """执行时长（毫秒）"""
        if self.end_time is None:
            return int((time.time() - self.start_time) * 1000)
        return int((self.end_time - self.start_time) * 1000)

    def to_dict(self) -> dict[str, Any]:
        """转换为字典"""
        return {
            "task_id": self.task_id,
            "start_time": datetime.fromtimestamp(self.start_time).isoformat(),
            "end_time": datetime.fromtimestamp(self.end_time).isoformat() if self.end_time else None,
            "duration_ms": self.duration_ms,
            "status": self.status,
            "phases": self.phases,
            "ai_calls": self.ai_calls,
            "errors": self.errors,
            "statistics": self.statistics,
            "details": self.details,
        }


class AgentLogger:
    """
    Agent日志记录器

    提供任务级别的日志记录功能
    """

    _instance = None
    _lock = threading.Lock()

    def __new__(cls):
        """单例模式"""
        with cls._lock:
            if cls._instance is None:
                cls._instance = super().__new__(cls)
                cls._instance._initialized = False
            return cls._instance

    def __init__(self):
        """初始化日志记录器"""
        if self._initialized:
            return

        self._initialized = True
        self._task_logs: dict[str, TaskLog] = {}
        self._logger = self._setup_logger()

    def _setup_logger(self) -> logging.Logger:
        """设置日志记录器"""
        logger = logging.getLogger("agent")
        logger.setLevel(logging.DEBUG)

        # 避免重复添加handler
        if logger.handlers:
            return logger

        # 控制台输出
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(logging.INFO)
        console_format = logging.Formatter(
            "%(asctime)s [%(levelname)s] %(message)s",
            datefmt="%H:%M:%S"
        )
        console_handler.setFormatter(console_format)
        logger.addHandler(console_handler)

        # 文件输出（按大小轮转）
        log_file = LOG_DIR / "agent.log"
        file_handler = logging.handlers.RotatingFileHandler(
            log_file,
            maxBytes=10 * 1024 * 1024,  # 10MB
            backupCount=5,
            encoding="utf-8",
        )
        file_handler.setLevel(logging.DEBUG)
        file_format = logging.Formatter(
            "%(asctime)s [%(levelname)s] [%(name)s] %(message)s"
        )
        file_handler.setFormatter(file_format)
        logger.addHandler(file_handler)

        return logger

    def start_task(self, task_id: str, details: dict[str, Any] | None = None) -> TaskLog:
        """开始任务"""
        log = TaskLog(
            task_id=task_id,
            start_time=time.time(),
            details=details or {},
        )
        self._task_logs[task_id] = log

        self._logger.info(f"[任务开始] {task_id}")
        if details:
            self._logger.debug(f"[任务详情] {task_id}: {json.dumps(details, ensure_ascii=False)}")

        return log

    def end_task(self, task_id: str, status: str = "success", statistics: dict[str, Any] | None = None):
        """结束任务"""
        log = self._task_logs.get(task_id)
        if log is None:
            return

        log.end_time = time.time()
        log.status = status
        if statistics:
            log.statistics = statistics

        self._logger.info(f"[任务结束] {task_id} - {status} ({log.duration_ms}ms)")

        # 保存任务日志到文件
        self._save_task_log(log)

        # 清理已结束的任务日志，防止内存泄漏（保留最近100条）
        _MAX_LOG_ENTRIES = 100
        if len(self._task_logs) > _MAX_LOG_ENTRIES:
            # 按开始时间排序，删除最旧的已完成日志
            finished = [
                (tid, tl) for tid, tl in self._task_logs.items()
                if tl.end_time is not None and tid != task_id
            ]
            finished.sort(key=lambda x: x[1].end_time)
            to_remove = len(self._task_logs) - _MAX_LOG_ENTRIES
            for tid, _ in finished[:to_remove]:
                del self._task_logs[tid]

    def log_phase(
        self,
        task_id: str,
        phase_name: str,
        status: str = "running",
        details: dict[str, Any] | None = None,
    ):
        """记录阶段日志"""
        log = self._task_logs.get(task_id)
        if log is None:
            return

        phase_entry = {
            "name": phase_name,
            "status": status,
            "timestamp": time.time(),
            "details": details or {},
        }
        log.phases.append(phase_entry)

        self._logger.info(f"[阶段] {task_id} - {phase_name}: {status}")
        if details:
            self._logger.debug(f"[阶段详情] {task_id} - {phase_name}: {json.dumps(details, ensure_ascii=False)}")

    def log_ai_call(
        self,
        task_id: str,
        agent_name: str,
        operation: str,
        input_data: dict[str, Any] | None = None,
        output_data: dict[str, Any] | None = None,
        duration_ms: int | None = None,
        success: bool = True,
        error: str | None = None,
    ):
        """记录AI调用日志"""
        log = self._task_logs.get(task_id)
        if log is None:
            return

        ai_call = {
            "agent": agent_name,
            "operation": operation,
            "timestamp": time.time(),
            "duration_ms": duration_ms,
            "success": success,
            "input": self._sanitize_data(input_data) if input_data else None,
            "output": self._sanitize_data(output_data) if output_data else None,
            "error": error,
        }
        log.ai_calls.append(ai_call)

        status = "成功" if success else "失败"
        self._logger.info(f"[AI调用] {task_id} - {agent_name}.{operation}: {status} ({duration_ms}ms)")
        if error:
            self._logger.error(f"[AI错误] {task_id} - {agent_name}.{operation}: {error}")

        # 调试级别记录输入输出
        if input_data:
            self._logger.debug(f"[AI输入] {task_id} - {agent_name}: {json.dumps(self._sanitize_data(input_data), ensure_ascii=False)[:500]}")
        if output_data:
            self._logger.debug(f"[AI输出] {task_id} - {agent_name}: {json.dumps(self._sanitize_data(output_data), ensure_ascii=False)[:500]}")

    def log_error(
        self,
        task_id: str,
        agent_name: str,
        error_type: str,
        error_message: str,
        traceback: str | None = None,
        details: dict[str, Any] | None = None,
    ):
        """记录错误日志"""
        log = self._task_logs.get(task_id)
        if log is None:
            return

        error_entry = {
            "agent": agent_name,
            "type": error_type,
            "message": error_message,
            "timestamp": time.time(),
            "traceback": traceback,
            "details": details or {},
        }
        log.errors.append(error_entry)

        self._logger.error(f"[错误] {task_id} - {agent_name}: {error_type}: {error_message}")
        if traceback:
            self._logger.debug(f"[错误堆栈] {task_id} - {agent_name}:\n{traceback}")

    def log_debug(self, task_id: str, message: str, details: Any = None):
        """记录调试日志"""
        self._logger.debug(f"[调试] {task_id} - {message}")
        if details:
            self._logger.debug(f"[调试详情] {task_id} - {json.dumps(details, ensure_ascii=False)[:500]}")

    def _sanitize_data(self, data: Any) -> Any:
        """清理数据，移除敏感信息"""
        if isinstance(data, dict):
            return {k: self._sanitize_data(v) if k != "api_key" else "***" for k, v in data.items()}
        elif isinstance(data, list):
            return [self._sanitize_data(item) for item in data]
        elif isinstance(data, str) and len(data) > 1000:
            return data[:1000] + "..."
        return data

    def _save_task_log(self, log: TaskLog):
        """保存任务日志到文件"""
        try:
            log_file = LOG_DIR / f"task_{log.task_id}.json"
            with open(log_file, "w", encoding="utf-8") as f:
                json.dump(log.to_dict(), f, ensure_ascii=False, indent=2)
            self._logger.debug(f"[日志保存] {log.task_id} -> {log_file}")
        except Exception as exc:
            self._logger.error(f"[日志保存失败] {log.task_id}: {exc}")

    def get_task_log(self, task_id: str) -> TaskLog | None:
        """获取任务日志"""
        return self._task_logs.get(task_id)

    def get_task_log_file(self, task_id: str) -> Path | None:
        """获取任务日志文件路径"""
        log_file = LOG_DIR / f"task_{task_id}.json"
        return log_file if log_file.exists() else None


# 全局日志记录器实例
agent_logger = AgentLogger()


@contextmanager
def log_task(task_id: str, details: dict[str, Any] | None = None):
    """
    任务日志上下文管理器

    用法：
        with log_task("task_123", {"script": "..."}) as logger:
            logger.log_phase("task_123", "Phase 1", "running")
            # ... 执行任务 ...
            logger.log_phase("task_123", "Phase 1", "success")
    """
    logger = agent_logger
    logger.start_task(task_id, details)

    try:
        yield logger
        logger.end_task(task_id, "success")
    except Exception as exc:
        import traceback
        logger.log_error(
            task_id,
            "system",
            type(exc).__name__,
            str(exc),
            traceback.format_exc(),
        )
        logger.end_task(task_id, "failed")
        raise


def log_agent_execution(
    task_id: str,
    agent_name: str,
    phase_name: str,
):
    """
    Agent执行日志装饰器

    用法：
        @log_agent_execution("task_123", "BasicAgent", "Phase 1")
        def execute(context):
            # ... 执行逻辑 ...
    """
    import functools

    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            logger = agent_logger
            logger.log_phase(task_id, phase_name, "running")

            start_time = time.time()
            try:
                result = func(*args, **kwargs)
                duration_ms = int((time.time() - start_time) * 1000)
                logger.log_phase(task_id, phase_name, "success", {"duration_ms": duration_ms})
                return result
            except Exception as exc:
                duration_ms = int((time.time() - start_time) * 1000)
                logger.log_phase(task_id, phase_name, "failed", {
                    "duration_ms": duration_ms,
                    "error": str(exc),
                })
                raise

        return wrapper
    return decorator
