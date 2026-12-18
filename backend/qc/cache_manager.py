"""Safe inventory, retention cleanup, and legacy cache migration."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import shutil
import threading
import time
from typing import Any

from qc.runtime import RuntimePaths, runtime_paths


@dataclass(frozen=True)
class CacheRoot:
    key: str
    label: str
    path: Path
    cleanup_policy: str

    @property
    def cleanup_allowed(self) -> bool:
        return self.cleanup_policy != "never"


DEFAULT_CACHE_CONFIG: dict[str, Any] = {
    "enabled": True,
    "interval_hours": 24,
    "retention_days": 7,
    "roots": {
        "temp": True,
        "job_videos": False,
        "model_cache": False,
        "models": False,
    },
    "last_cleanup_at": 0.0,
}


class CacheManager:
    """Keep cache operations inside a fixed, administrator-visible allowlist."""

    def __init__(
        self,
        *,
        paths: RuntimePaths | None = None,
        legacy_modelscope: Path | None = None,
    ) -> None:
        self.paths = paths or runtime_paths()
        self.config_path = self.paths.cache_settings
        self.legacy_modelscope = legacy_modelscope or (Path.home() / ".cache" / "modelscope")
        self._lock = threading.RLock()

    def _roots(self) -> dict[str, CacheRoot]:
        return {
            "temp": CacheRoot("temp", "临时上传与处理中间文件", self.paths.temp, "safe"),
            "job_videos": CacheRoot("job_videos", "任务视频缓存", self.paths.job_videos, "safe"),
            "model_cache": CacheRoot("model_cache", "模型下载缓存", self.paths.model_cache, "manual"),
            "models": CacheRoot("models", "本地模型文件", self.paths.models, "manual"),
            "voice_clone": CacheRoot("voice_clone", "音色参考与生成结果", self.paths.voice_clone, "never"),
            "legacy_modelscope": CacheRoot("legacy_modelscope", "C 盘旧 ModelScope 缓存", self.legacy_modelscope, "never"),
        }

    def root(self, key: str) -> CacheRoot:
        try:
            return self._roots()[key]
        except KeyError as exc:
            raise ValueError(f"未知缓存目录: {key}") from exc

    def _default_config(self) -> dict[str, Any]:
        return json.loads(json.dumps(DEFAULT_CACHE_CONFIG))

    def _normalize_config(self, raw: Any) -> dict[str, Any]:
        config = self._default_config()
        if isinstance(raw, dict):
            config["enabled"] = bool(raw.get("enabled", config["enabled"]))
            try:
                config["interval_hours"] = max(1, min(720, int(raw.get("interval_hours", 24))))
            except (TypeError, ValueError):
                pass
            try:
                config["retention_days"] = max(0, min(3650, int(raw.get("retention_days", 7))))
            except (TypeError, ValueError):
                pass
            roots = raw.get("roots")
            if isinstance(roots, dict):
                for key in config["roots"]:
                    if key in roots:
                        config["roots"][key] = bool(roots[key])
            try:
                config["last_cleanup_at"] = float(raw.get("last_cleanup_at", 0.0) or 0.0)
            except (TypeError, ValueError):
                pass
        return config

    def load_config(self) -> dict[str, Any]:
        with self._lock:
            if not self.config_path.exists():
                return self._default_config()
            try:
                raw = json.loads(self.config_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                raw = {}
            return self._normalize_config(raw)

    def save_config(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            current = self.load_config()
            merged = dict(current)
            merged.update({key: payload[key] for key in ("enabled", "interval_hours", "retention_days", "last_cleanup_at") if key in payload})
            if "roots" in payload:
                merged["roots"] = payload["roots"]
            config = self._normalize_config(merged)
            self.config_path.parent.mkdir(parents=True, exist_ok=True)
            self.config_path.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
            return config

    @staticmethod
    def _scan(path: Path, *, max_files: int = 100_000, max_seconds: float = 5.0) -> tuple[int, int, float | None, bool]:
        if not path.is_dir():
            return 0, 0, None, False
        total = 0
        count = 0
        newest: float | None = None
        started = time.monotonic()
        limited = False
        for current, directories, filenames in os.walk(path, topdown=True, followlinks=False):
            directories[:] = [name for name in directories if not (Path(current) / name).is_symlink()]
            for name in filenames:
                if count >= max_files or time.monotonic() - started >= max_seconds:
                    limited = True
                    break
                item = Path(current) / name
                try:
                    if item.is_symlink() or not item.is_file():
                        continue
                    stat = item.stat()
                except OSError:
                    continue
                total += int(stat.st_size)
                count += 1
                newest = max(newest or 0.0, stat.st_mtime)
            if limited:
                break
        return total, count, newest, limited

    def summary(self) -> dict[str, Any]:
        config = self.load_config()
        roots = []
        for root in self._roots().values():
            size, count, newest, limited = self._scan(
                root.path,
                max_files=100_000,
                max_seconds=5.0,
            )
            roots.append({
                "key": root.key,
                "label": root.label,
                "path": str(root.path),
                "exists": root.path.is_dir(),
                "size_bytes": size,
                "file_count": count,
                "newest_at": newest,
                "scan_limited": limited,
                "cleanup_policy": root.cleanup_policy,
                "cleanup_allowed": root.cleanup_allowed,
                "cleanup_enabled": bool(config["roots"].get(root.key, False)),
            })
        return {
            "roots": roots,
            "config": config,
            "project_data_dir": str(self.paths.data),
            "total_size_bytes": sum(int(item["size_bytes"]) for item in roots),
        }

    def list_files(self, key: str, *, page: int = 1, page_size: int = 100, prefix: str = "") -> dict[str, Any]:
        root = self.root(key)
        page = max(1, int(page))
        page_size = max(1, min(500, int(page_size)))
        base = root.path.resolve()
        requested = (base / prefix).resolve() if prefix else base
        try:
            requested.relative_to(base)
        except ValueError as exc:
            raise ValueError("缓存文件路径超出允许目录") from exc
        files: list[dict[str, Any]] = []
        truncated = False
        if requested.is_file() and not requested.is_symlink():
            candidates = [requested]
        elif requested.is_dir():
            candidates = []
            for item in requested.rglob("*"):
                if item.is_file() and not item.is_symlink():
                    candidates.append(item)
                    if len(candidates) >= 5_000:
                        truncated = True
                        break
        else:
            candidates = []
        for item in candidates:
            try:
                stat = item.stat()
                relative = item.relative_to(base).as_posix()
            except OSError:
                continue
            files.append({
                "name": item.name,
                "relative_path": relative,
                "size_bytes": int(stat.st_size),
                "modified_at": stat.st_mtime,
            })
        files.sort(key=lambda item: (item["modified_at"], item["relative_path"]), reverse=True)
        start = (page - 1) * page_size
        return {
            "root": {"key": root.key, "label": root.label, "path": str(root.path)},
            "files": files[start:start + page_size],
            "pagination": {"page": page, "page_size": page_size, "total": len(files), "truncated": truncated},
        }

    @staticmethod
    def _active_job_ids() -> set[str]:
        try:
            from qc import db

            return {
                str(item["id"])
                for item in db.list_jobs()
                if str(item.get("status")) in {"pending", "running"}
            }
        except Exception:
            return set()

    def cleanup(
        self,
        *,
        root_keys: list[str] | None = None,
        retention_days: int | None = None,
        include_manual: bool = False,
    ) -> dict[str, Any]:
        config = self.load_config()
        selected = root_keys or [key for key, enabled in config["roots"].items() if enabled]
        retention = config["retention_days"] if retention_days is None else max(0, min(3650, int(retention_days)))
        cutoff = time.time() - retention * 86400
        active_jobs = self._active_job_ids()
        deleted_files = 0
        deleted_bytes = 0
        skipped: list[dict[str, str]] = []
        for key in selected:
            root = self.root(key)
            if root.cleanup_policy == "never":
                skipped.append({"key": key, "reason": "用户资产或旧缓存需要手动迁移"})
                continue
            if root.cleanup_policy == "manual" and not include_manual:
                skipped.append({"key": key, "reason": "模型目录仅允许手动清理"})
                continue
            if not root.path.is_dir():
                continue
            for current, directories, filenames in os.walk(root.path, topdown=False, followlinks=False):
                for name in filenames:
                    item = Path(current) / name
                    try:
                        stat = item.stat()
                        if item.is_symlink() or not item.is_file() or stat.st_mtime >= cutoff:
                            continue
                        if any(job_id in item.parts for job_id in active_jobs):
                            continue
                        size = int(stat.st_size)
                        item.unlink()
                        deleted_files += 1
                        deleted_bytes += size
                    except OSError:
                        continue
                for name in directories:
                    directory = Path(current) / name
                    try:
                        if directory.is_dir() and not directory.is_symlink() and not any(directory.iterdir()):
                            directory.rmdir()
                    except OSError:
                        continue
        config["last_cleanup_at"] = time.time()
        self.save_config(config)
        return {
            "deleted_files": deleted_files,
            "deleted_bytes": deleted_bytes,
            "retention_days": retention,
            "skipped": skipped,
            "completed_at": config["last_cleanup_at"],
        }

    def run_scheduled_cleanup(self) -> dict[str, Any] | None:
        config = self.load_config()
        if not config["enabled"]:
            return None
        if time.time() - float(config.get("last_cleanup_at") or 0) < config["interval_hours"] * 3600:
            return None
        enabled_safe_roots = [
            key for key, enabled in config["roots"].items()
            if enabled and self.root(key).cleanup_policy == "safe"
        ]
        return self.cleanup(root_keys=enabled_safe_roots)

    def migrate_legacy_modelscope(self) -> dict[str, Any]:
        """Merge the recognized old C-drive cache into the project cache.

        Existing destination files are retained when they differ; the source
        is removed only after a copied file has the same size and SHA-256.
        """
        source_root = self.legacy_modelscope
        target_root = self.paths.model_cache / "modelscope"
        if not source_root.is_dir():
            return {"source": str(source_root), "target": str(target_root), "moved_files": 0, "moved_bytes": 0, "conflicts": [], "message": "未发现旧 ModelScope 缓存"}
        target_root.mkdir(parents=True, exist_ok=True)
        moved_files = 0
        moved_bytes = 0
        conflicts: list[str] = []

        def files_match(left: Path, right: Path) -> bool:
            if not right.is_file() or left.stat().st_size != right.stat().st_size:
                return False
            left_hash = hashlib.sha256()
            right_hash = hashlib.sha256()
            with left.open("rb") as left_stream, right.open("rb") as right_stream:
                while True:
                    left_chunk = left_stream.read(1024 * 1024)
                    right_chunk = right_stream.read(1024 * 1024)
                    if not left_chunk and not right_chunk:
                        break
                    left_hash.update(left_chunk)
                    right_hash.update(right_chunk)
            return left_hash.digest() == right_hash.digest()

        for current, directories, filenames in os.walk(source_root, topdown=True, followlinks=False):
            directories[:] = [name for name in directories if not (Path(current) / name).is_symlink()]
            for name in filenames:
                source = Path(current) / name
                if source.name == ".lock" or source.is_symlink():
                    continue
                relative = source.relative_to(source_root)
                target = target_root / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                try:
                    source_size = source.stat().st_size
                    if target.exists():
                        if files_match(source, target):
                            source.unlink()
                            moved_files += 1
                            moved_bytes += int(source_size)
                        else:
                            conflicts.append(relative.as_posix())
                        continue
                    shutil.copy2(source, target)
                    if not files_match(source, target):
                        target.unlink(missing_ok=True)
                        conflicts.append(relative.as_posix())
                        continue
                    source.unlink()
                    moved_files += 1
                    moved_bytes += int(source_size)
                except OSError:
                    conflicts.append(relative.as_posix())
        return {
            "source": str(source_root),
            "target": str(target_root),
            "moved_files": moved_files,
            "moved_bytes": moved_bytes,
            "conflicts": conflicts[:100],
            "message": "旧 ModelScope 缓存已合并到项目目录" if moved_files else "没有可迁移的文件",
        }
