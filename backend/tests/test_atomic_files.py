from pathlib import Path

import pytest

from qc.infrastructure.atomic_files import publish, staging_path


def test_publish_replaces_target_without_exposing_staging_name(tmp_path: Path) -> None:
    target = tmp_path / "voice.wav"
    target.write_bytes(b"old")
    staged = staging_path(target)
    staged.write_bytes(b"new")
    assert publish(staged, target) == target
    assert target.read_bytes() == b"new"
    assert not staged.exists()


def test_publish_requires_a_completed_staged_file(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        publish(tmp_path / "missing.wav", tmp_path / "voice.wav")
