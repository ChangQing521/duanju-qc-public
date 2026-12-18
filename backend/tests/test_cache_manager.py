import os
import time

from qc.cache_manager import CacheManager
from qc.runtime import RuntimePaths


def test_cache_manager_lists_project_files_and_cleans_expired_safe_cache(tmp_path):
    paths = RuntimePaths(tmp_path / "data")
    old_file = paths.temp / "old-upload.bin"
    old_file.parent.mkdir(parents=True)
    old_file.write_bytes(b"old")
    old_time = time.time() - 3 * 86400
    os.utime(old_file, (old_time, old_time))

    manager = CacheManager(paths=paths, legacy_modelscope=tmp_path / "legacy-modelscope")
    manager.save_config({"enabled": True, "interval_hours": 1, "retention_days": 1, "roots": {"temp": True}})
    listed = manager.list_files("temp")
    assert listed["pagination"]["total"] == 1
    assert listed["files"][0]["relative_path"] == "old-upload.bin"

    result = manager.cleanup(root_keys=["temp"], retention_days=1)
    assert result["deleted_files"] == 1
    assert not old_file.exists()


def test_cache_manager_never_deletes_voice_assets_or_legacy_cache(tmp_path):
    paths = RuntimePaths(tmp_path / "data")
    voice_file = paths.voice_clone / "references" / "keep.wav"
    voice_file.parent.mkdir(parents=True)
    voice_file.write_bytes(b"voice")
    legacy_file = tmp_path / "legacy-modelscope" / "hub" / "model.bin"
    legacy_file.parent.mkdir(parents=True)
    legacy_file.write_bytes(b"model")

    manager = CacheManager(paths=paths, legacy_modelscope=tmp_path / "legacy-modelscope")
    result = manager.cleanup(root_keys=["voice_clone", "legacy_modelscope"], retention_days=0, include_manual=True)
    assert result["deleted_files"] == 0
    assert voice_file.exists()
    assert legacy_file.exists()
