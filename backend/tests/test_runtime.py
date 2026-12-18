def test_runtime_paths_default_to_backend_data(monkeypatch):
    monkeypatch.delenv("QC_DATA_DIR", raising=False)
    from qc.runtime import DEFAULT_DATA_DIR, runtime_paths

    assert runtime_paths().data == DEFAULT_DATA_DIR
    assert runtime_paths().database == DEFAULT_DATA_DIR / "qc.db"


def test_runtime_paths_honor_qc_data_dir(monkeypatch, tmp_path):
    monkeypatch.setenv("QC_DATA_DIR", str(tmp_path / "runtime-data"))
    from qc.runtime import runtime_paths

    paths = runtime_paths()
    assert paths.data == tmp_path / "runtime-data"
    assert paths.settings == paths.data / "settings.json"
    assert paths.voice_clone == paths.data / "voice_clone"
