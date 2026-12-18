"""Atomic publication for task output files."""
from __future__ import annotations

import os
from pathlib import Path
from uuid import uuid4


def staging_path(target: str | Path) -> Path:
    destination = Path(target)
    destination.parent.mkdir(parents=True, exist_ok=True)
    return destination.with_name(f".{destination.stem}.{uuid4().hex}.tmp{destination.suffix}")


def publish(staged: str | Path, target: str | Path) -> Path:
    staged_path, destination = Path(staged), Path(target)
    if not staged_path.is_file():
        raise FileNotFoundError(f"Staged output was not created: {staged_path}")
    os.replace(staged_path, destination)
    return destination
