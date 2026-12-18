"""Runtime paths shared by the API and local workers.

The default deliberately preserves the historical ``backend/data`` layout.
Deployments can opt into a separate writable location with ``QC_DATA_DIR``.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


BACKEND_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA_DIR = BACKEND_ROOT / "data"


def data_dir() -> Path:
    """Return the configured data directory without creating it implicitly."""
    configured = os.environ.get("QC_DATA_DIR", "").strip()
    return Path(configured).expanduser() if configured else DEFAULT_DATA_DIR


@dataclass(frozen=True)
class RuntimePaths:
    """Named locations for all application-owned runtime artifacts."""

    data: Path

    @property
    def database(self) -> Path:
        return self.data / "qc.db"

    @property
    def settings(self) -> Path:
        return self.data / "settings.json"

    @property
    def cache_settings(self) -> Path:
        return self.data / "cache_settings.json"

    @property
    def model_cache(self) -> Path:
        return self.data / "model_caches"

    @property
    def temp(self) -> Path:
        return self.data / "temp"

    @property
    def models(self) -> Path:
        return self.data / "models"

    @property
    def job_videos(self) -> Path:
        return self.data / "job_videos"

    @property
    def voice_clone(self) -> Path:
        return self.data / "voice_clone"

    @property
    def feedback(self) -> Path:
        return self.data / "feedback.json"


def runtime_paths() -> RuntimePaths:
    return RuntimePaths(data=data_dir())
