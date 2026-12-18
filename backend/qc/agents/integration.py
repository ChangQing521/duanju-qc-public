# -*- coding: utf-8 -*-
"""Agent v2 应用服务。"""

from __future__ import annotations

import logging
import threading
from dataclasses import replace
from typing import Any

from ..settings import DeepSeekSettings, RewriteRule, SettingsStore
from ..subtitle import parse_srt
from .config import AgentConfig
from .hotword_checker import HotwordChecker
from .models import JobContext
from .orchestrator import OrchestratorAgent

logger = logging.getLogger(__name__)

_settings_store: SettingsStore | None = None
_agent_config: AgentConfig | None = None
_settings_store_lock = threading.Lock()
_agent_config_lock = threading.Lock()


def get_settings_store() -> SettingsStore:
    global _settings_store
    if _settings_store is None:
        with _settings_store_lock:
            if _settings_store is None:
                import os
                settings_path = os.environ.get("AGENT_SETTINGS_PATH")
                _settings_store = SettingsStore(settings_path) if settings_path else SettingsStore()
    return _settings_store


def get_agent_config() -> AgentConfig:
    global _agent_config
    if _agent_config is None:
        with _agent_config_lock:
            if _agent_config is None:
                _agent_config = AgentConfig.load()
    return _agent_config


def reset_agent_config() -> None:
    global _agent_config
    with _agent_config_lock:
        _agent_config = None


class AgentSubtitleService:
    """Agent v2 的进程内应用服务，不再进行 legacy 结果转换。"""

    def __init__(
        self,
        config: AgentConfig | None = None,
        settings: DeepSeekSettings | None = None,
        confirmation_callback=None,
    ):
        self.config = config or get_agent_config()
        self.settings = settings if settings is not None else (get_settings_store().load_deepseek() or DeepSeekSettings())
        self.confirmation_callback = confirmation_callback
        self._orchestrator: OrchestratorAgent | None = None
        self._checker: HotwordChecker | None = None

    @property
    def orchestrator(self) -> OrchestratorAgent:
        if self._orchestrator is None:
            self._orchestrator = OrchestratorAgent(
                config=self.config,
                settings=self.settings,
                confirmation_callback=self.confirmation_callback,
            )
        return self._orchestrator

    @property
    def checker(self) -> HotwordChecker:
        if self._checker is None:
            self._checker = HotwordChecker(
                dict_path=self.config.hotword_dict_path or None,
            )
        return self._checker

    def proofread(
        self,
        srt_text: str,
        script_text: str = "",
        max_chars: int = 9,
        hotwords: list[str] | None = None,
        use_ai: bool = True,
        rewrite_rules: list[RewriteRule] | None = None,
        progress_callback=None,
    ) -> dict[str, Any]:
        """执行 v2 校对，返回统一 ProofreadResult。"""
        if not use_ai:
            return self._basic_proofread(
                srt_text,
                max_chars=max_chars,
                rewrite_rules=rewrite_rules,
                hotwords=hotwords,
            )

        try:
            return self.orchestrator.process(
                srt_text=srt_text,
                script_text=script_text,
                max_chars=max_chars,
                hotwords=hotwords,
                rewrite_rules=rewrite_rules,
                progress_callback=progress_callback,
            )
        except Exception as exc:
            logger.error("Agent v2 校对失败: %s", exc, exc_info=True)
            logger.warning("降级到规则校对，并将结果标记为 partial")
            result = self._basic_proofread(
                srt_text,
                max_chars=max_chars,
                rewrite_rules=rewrite_rules,
                hotwords=hotwords,
            )
            result["status"] = "partial"
            result["error"] = {
                "code": "AI_PIPELINE_FALLBACK",
                "message": str(exc),
                "retryable": True,
            }
            result.setdefault("diagnostics", {}).setdefault("warnings", []).append("AI流程失败，已降级为规则校对")
            return result

    def _basic_proofread(
        self,
        srt_text: str,
        *,
        max_chars: int = 9,
        rewrite_rules: list[RewriteRule] | None = None,
        hotwords: list[str] | None = None,
    ) -> dict[str, Any]:
        config = replace(
            self.config,
            enable_semantic_agent=False,
            enable_splitter_agent=False,
            enable_validator_agent=False,
            enable_hotword_extractor=False,
        )
        return OrchestratorAgent(config=config, settings=DeepSeekSettings()).process(
            srt_text=srt_text,
            max_chars=max_chars,
            rewrite_rules=rewrite_rules,
            hotwords=hotwords,
        )

    def check_hotwords(
        self,
        srt_text: str,
        hotwords: list[str],
        script_text: str = "",
    ) -> list[dict[str, Any]]:
        try:
            entries = parse_srt(srt_text)
            issues: list[dict[str, Any]] = []
            for entry in entries:
                for match in self.checker.check_text(entry.text, hotwords):
                    issues.append({
                        "subtitle_index": entry.index,
                        "original_text": entry.text,
                        "wrong_word": match.found,
                        "correct_word": match.hotword,
                        "reason": f"相似度: {match.similarity:.2f}, 类型: {match.match_type}",
                        "confidence": match.confidence,
                        "similarity": match.similarity,
                    })
            return issues
        except Exception as exc:
            logger.error("热词检查失败: %s", exc, exc_info=True)
            return []

    def extract_hotwords(self, script_text: str) -> list[str]:
        try:
            from .hotword_extractor import extract_hotwords_from_script
            return extract_hotwords_from_script(script_text=script_text, settings=self.settings)
        except Exception as exc:
            logger.error("热词提取失败: %s", exc, exc_info=True)
            return []


_service: AgentSubtitleService | None = None
_service_lock = threading.Lock()


def get_service(confirmation_callback=None) -> AgentSubtitleService:
    global _service
    with _service_lock:
        if _service is None:
            _service = AgentSubtitleService(confirmation_callback=confirmation_callback)
        elif confirmation_callback is not None:
            # Always refresh the callback: lifespan pre-creates the service
            # with confirmation_callback=None, and per-job callers must be
            # able to install their own callback on the existing instance.
            _service.confirmation_callback = confirmation_callback
        return _service

def reset_service() -> None:
    global _service
    with _service_lock:
        _service = None


def proofread_subtitle(
    srt_text: str,
    script_text: str = "",
    max_chars: int = 9,
    hotwords: list[str] | None = None,
    use_ai: bool = True,
    rewrite_rules: list[RewriteRule] | None = None,
    progress_callback=None,
) -> dict[str, Any]:
    return get_service().proofread(
        srt_text=srt_text,
        script_text=script_text,
        max_chars=max_chars,
        hotwords=hotwords,
        use_ai=use_ai,
        rewrite_rules=rewrite_rules,
        progress_callback=progress_callback,
    )


def check_subtitle_hotwords(
    srt_text: str,
    hotwords: list[str],
    script_text: str = "",
) -> list[dict[str, Any]]:
    return get_service().check_hotwords(srt_text, hotwords, script_text)


def extract_script_hotwords(script_text: str) -> list[str]:
    return get_service().extract_hotwords(script_text)


def integrate_with_existing_system() -> AgentSubtitleService:
    global _service
    config = get_agent_config()
    with _service_lock:
        _service = AgentSubtitleService(config=config)
    return _service
