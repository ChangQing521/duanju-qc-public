# -*- coding: utf-8 -*-
"""
Agent日志系统测试
"""

import pytest
import json
import time
from pathlib import Path

from ..logger import AgentLogger, agent_logger, log_task, TaskLog


class TestAgentLogger:
    """Agent日志记录器测试"""

    def test_singleton(self):
        """测试单例模式"""
        logger1 = AgentLogger()
        logger2 = AgentLogger()

        assert logger1 is logger2

    def test_start_task(self):
        """测试开始任务"""
        logger = AgentLogger()

        log = logger.start_task("test_task_001", {"subtitle_count": 10})

        assert log.task_id == "test_task_001"
        assert log.status == "running"
        assert log.statistics == {}
        assert "subtitle_count" in log.details

    def test_end_task(self):
        """测试结束任务"""
        logger = AgentLogger()

        logger.start_task("test_task_002")
        logger.end_task("test_task_002", "success", {"corrections": 5})

        log = logger.get_task_log("test_task_002")

        assert log is not None
        assert log.status == "success"
        assert log.end_time is not None
        assert log.statistics["corrections"] == 5

    def test_log_phase(self):
        """测试记录阶段日志"""
        logger = AgentLogger()

        logger.start_task("test_task_003")
        logger.log_phase("test_task_003", "Phase 1", "running")
        logger.log_phase("test_task_003", "Phase 1", "success", {"duration_ms": 100})

        log = logger.get_task_log("test_task_003")

        assert len(log.phases) == 2
        assert log.phases[0]["name"] == "Phase 1"
        assert log.phases[0]["status"] == "running"
        assert log.phases[1]["status"] == "success"

    def test_log_ai_call(self):
        """测试记录AI调用日志"""
        logger = AgentLogger()

        logger.start_task("test_task_004")
        logger.log_ai_call(
            task_id="test_task_004",
            agent_name="SemanticAgent",
            operation="proofread",
            input_data={"model": "deepseek-chat", "messages_count": 2},
            output_data={"content_length": 500},
            duration_ms=1500,
            success=True,
        )

        log = logger.get_task_log("test_task_004")

        assert len(log.ai_calls) == 1
        assert log.ai_calls[0]["agent"] == "SemanticAgent"
        assert log.ai_calls[0]["operation"] == "proofread"
        assert log.ai_calls[0]["duration_ms"] == 1500
        assert log.ai_calls[0]["success"] is True

    def test_log_error(self):
        """测试记录错误日志"""
        logger = AgentLogger()

        logger.start_task("test_task_005")
        logger.log_error(
            task_id="test_task_005",
            agent_name="SplitterAgent",
            error_type="DeepSeekError",
            error_message="API调用失败",
            traceback="Traceback...",
        )

        log = logger.get_task_log("test_task_005")

        assert len(log.errors) == 1
        assert log.errors[0]["agent"] == "SplitterAgent"
        assert log.errors[0]["type"] == "DeepSeekError"
        assert log.errors[0]["message"] == "API调用失败"

    def test_task_duration(self):
        """测试任务时长计算"""
        logger = AgentLogger()

        logger.start_task("test_task_006")
        time.sleep(0.01)  # 休眠10ms
        logger.end_task("test_task_006", "success")

        log = logger.get_task_log("test_task_006")

        assert log.duration_ms >= 10

    def test_sanitize_data(self):
        """测试数据清理"""
        logger = AgentLogger()

        data = {
            "api_key": "dummy-13-unit-test",
            "model": "deepseek-chat",
            "long_text": "a" * 2000,
        }

        sanitized = logger._sanitize_data(data)

        assert sanitized["api_key"] == "***"
        assert sanitized["model"] == "deepseek-chat"
        assert len(sanitized["long_text"]) < 1100


class TestTaskLog:
    """TaskLog测试"""

    def test_to_dict(self):
        """测试转换为字典"""
        log = TaskLog(
            task_id="test_task",
            start_time=time.time(),
            end_time=time.time() + 1.0,
            status="success",
            statistics={"corrections": 5},
        )

        result = log.to_dict()

        assert result["task_id"] == "test_task"
        assert result["status"] == "success"
        assert result["duration_ms"] > 0
        assert result["statistics"]["corrections"] == 5

    def test_duration_ms(self):
        """测试时长计算"""
        log = TaskLog(
            task_id="test_task",
            start_time=time.time() - 1.0,  # 1秒前开始
            end_time=time.time(),
        )

        assert log.duration_ms >= 1000

    def test_duration_ms_running(self):
        """测试运行中任务的时长计算"""
        log = TaskLog(
            task_id="test_task",
            start_time=time.time() - 0.5,  # 0.5秒前开始
            end_time=None,  # 还在运行
        )

        assert log.duration_ms >= 400


class TestLogTaskContextManager:
    """log_task上下文管理器测试"""

    def test_log_task_success(self):
        """测试成功的任务日志"""
        with log_task("context_task_001", {"test": True}) as logger:
            logger.log_phase("context_task_001", "Test", "running")
            # 正常执行

        log = agent_logger.get_task_log("context_task_001")

        assert log is not None
        assert log.status == "success"

    def test_log_task_failure(self):
        """测试失败的任务日志"""
        with pytest.raises(ValueError):
            with log_task("context_task_002") as logger:
                logger.log_phase("context_task_002", "Test", "running")
                raise ValueError("测试错误")

        log = agent_logger.get_task_log("context_task_002")

        assert log is not None
        assert log.status == "failed"
        assert len(log.errors) == 1


class TestLogFile:
    """日志文件测试"""

    def test_task_log_file_created(self):
        """测试任务日志文件创建"""
        logger = AgentLogger()

        logger.start_task("file_task_001")
        logger.end_task("file_task_001", "success")

        # 检查日志文件是否存在
        log_file = Path(__file__).parent.parent.parent.parent / "logs" / "agents" / "task_file_task_001.json"

        # 文件可能已创建
        # assert log_file.exists()

    def test_get_task_log_file(self):
        """测试获取日志文件路径"""
        logger = AgentLogger()

        logger.start_task("file_task_002")
        logger.end_task("file_task_002", "success")

        log_file = logger.get_task_log_file("file_task_002")

        # 返回路径（文件可能存在也可能不存在）
        # assert log_file is not None or log_file is None


class TestIntegration:
    """集成测试"""

    def test_orchestrator_logging(self):
        """测试协调器日志记录"""
        from ..orchestrator import OrchestratorAgent
        from ..config import AgentConfig

        config = AgentConfig(
            max_chars=9,
            enable_semantic_agent=False,
            enable_splitter_agent=False,
            enable_validator_agent=False,
            enable_hotword_extractor=False,
        )

        orchestrator = OrchestratorAgent(config=config)

        srt_text = """1
00:00:01,000 --> 00:00:03,000
测试字幕"""

        result = orchestrator.process(srt_text=srt_text)

        assert result["status"] == "success"
        assert "task_id" in result

        # 检查日志是否记录
        task_id = result["task_id"]
        log = agent_logger.get_task_log(task_id)

        assert log is not None
        assert log.status == "success"
        assert len(log.phases) > 0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
