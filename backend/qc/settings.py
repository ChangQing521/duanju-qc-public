from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import threading

# 共享文件锁：SettingsStore 与 FeatureFlagsStore 写同一个 JSON，必须共用一把锁
_SHARED_FILE_LOCK = threading.Lock()

from typing import Any


DEFAULT_DEEPSEEK_BASE_URL = ""
DEFAULT_DEEPSEEK_MODEL = ""
from qc.runtime import runtime_paths


DEFAULT_SETTINGS_PATH = runtime_paths().settings
DEFAULT_REWRITE_RULES = [("死", "亖"), ("杀", "噶")]


@dataclass(frozen=True)
class DeepSeekSettings:
    api_key: str = ""
    base_url: str = DEFAULT_DEEPSEEK_BASE_URL
    model: str = DEFAULT_DEEPSEEK_MODEL

    @property
    def configured(self) -> bool:
        return bool(self.api_key.strip())

    def public_dict(self) -> dict[str, object]:
        return {
            "configured": self.configured,
            "api_key_masked": mask_api_key(self.api_key),
            "base_url": self.base_url,
            "model": self.model,
        }


@dataclass(frozen=True)
class RewriteRule:
    source: str
    target: str

    def normalized(self) -> RewriteRule | None:
        source = self.source.strip()
        if not source:
            return None
        return RewriteRule(source=source, target=self.target.strip())

    def to_dict(self) -> dict[str, str]:
        return {"source": self.source, "target": self.target}


def mask_api_key(value: str) -> str:
    if not value:
        return ""
    if len(value) <= 8:
        return "****"
    prefix = value[:3] if value.startswith("sk-") else value[:2]
    return f"{prefix}****{value[-4:]}"




def _atomic_write_json(path, data: dict) -> None:
    """原子写 JSON：先写临时文件再替换，防止写一半损坏。"""
    import json as _json
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(_json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    tmp.replace(path)


class SettingsStore:
    def __init__(self, path: str | Path = DEFAULT_SETTINGS_PATH) -> None:
        self.path = Path(path)
        self._write_lock = _SHARED_FILE_LOCK

    def load_deepseek(self) -> DeepSeekSettings:
        data = self._load()
        raw = data.get("deepseek", {})
        if not isinstance(raw, dict):
            raw = {}
        return DeepSeekSettings(
            api_key=str(raw.get("api_key") or ""),
            base_url=str(raw.get("base_url") or DEFAULT_DEEPSEEK_BASE_URL),
            model=str(raw.get("model") or DEFAULT_DEEPSEEK_MODEL),
        )

    def save_deepseek(self, settings: DeepSeekSettings) -> DeepSeekSettings:
        with self._write_lock:
            data = self._load()
            data["deepseek"] = {
                "api_key": settings.api_key.strip(),
                "base_url": settings.base_url.strip() or DEFAULT_DEEPSEEK_BASE_URL,
                "model": settings.model.strip() or DEFAULT_DEEPSEEK_MODEL,
            }
            self.path.parent.mkdir(parents=True, exist_ok=True)
            _atomic_write_json(self.path, data)
        return self.load_deepseek()

    def load_rewrite_rules(self) -> list[RewriteRule]:
        data = self._load()
        raw = data.get("rewrite_rules")
        if raw is None:
            return [RewriteRule(source=source, target=target) for source, target in DEFAULT_REWRITE_RULES]
        if not isinstance(raw, list):
            raw = []
        return _normalize_rewrite_rules(
            [
                RewriteRule(source=str(item.get("source") or ""), target=str(item.get("target") or ""))
                for item in raw
                if isinstance(item, dict)
            ]
        )

    def save_rewrite_rules(self, rules: list[RewriteRule]) -> list[RewriteRule]:
        with self._write_lock:
            normalized_rules = _normalize_rewrite_rules(rules)
            data = self._load()
            data["rewrite_rules"] = [rule.to_dict() for rule in normalized_rules]
            self.path.parent.mkdir(parents=True, exist_ok=True)
            _atomic_write_json(self.path, data)
        return self.load_rewrite_rules()

    def _load(self) -> dict[str, Any]:
        if not self.path.exists():
            return {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}
        return data if isinstance(data, dict) else {}


def _normalize_rewrite_rules(rules: list[RewriteRule]) -> list[RewriteRule]:
    normalized_rules: list[RewriteRule] = []
    for rule in rules:
        normalized = rule.normalized()
        if normalized is not None:
            normalized_rules.append(normalized)
    return normalized_rules


DEFAULT_FEATURE_FLAGS: dict[str, bool] = {
    "video_detect": True,
    "subtitle_detect": True,
    "ai_subtitle": True,
    "subtitle_chars": True,
    "video_to_srt": True,
    "script_split": True,
    "vocal_separation": True,
    "voice_clone": True,
}


class FeatureFlagsStore:
    """功能开关持久化存储。"""

    def __init__(self, path: str | Path = DEFAULT_SETTINGS_PATH) -> None:
        self.path = Path(path)
        self._write_lock = _SHARED_FILE_LOCK

    def load(self) -> dict[str, bool]:
        data = self._load()
        raw = data.get("feature_flags")
        if not isinstance(raw, dict):
            return dict(DEFAULT_FEATURE_FLAGS)
        # 合并默认值，确保新功能有默认值
        result = dict(DEFAULT_FEATURE_FLAGS)
        for key, value in raw.items():
            if key in result:
                result[key] = bool(value)
        return result

    def save(self, flags: dict[str, bool]) -> dict[str, bool]:
        with self._write_lock:
            data = self._load()
            # 只保存已知的功能开关
            data["feature_flags"] = {key: bool(flags.get(key, True)) for key in DEFAULT_FEATURE_FLAGS}
            self.path.parent.mkdir(parents=True, exist_ok=True)
            _atomic_write_json(self.path, data)
        return self.load()

    def load_max_concurrent_jobs(self) -> int:
        """加载最大并发数配置。"""
        data = self._load()
        return int(data.get("max_concurrent_jobs", 4))

    def save_max_concurrent_jobs(self, value: int) -> int:
        """保存最大并发数配置。"""
        with self._write_lock:
            data = self._load()
            data["max_concurrent_jobs"] = max(1, min(20, value))
            self.path.parent.mkdir(parents=True, exist_ok=True)
            _atomic_write_json(self.path, data)
        return self.load_max_concurrent_jobs()

    def _load(self) -> dict[str, Any]:
        if not self.path.exists():
            return {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}
        return data if isinstance(data, dict) else {}
