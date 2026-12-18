from __future__ import annotations

import importlib.util
import sys
import uuid
from pathlib import Path


HELPER_PATH = Path(__file__).resolve().parents[1] / "helpers" / "resolve_input_helper.py"
SPEC = importlib.util.spec_from_file_location("resolve_input_helper", HELPER_PATH)
assert SPEC and SPEC.loader
helper = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = helper
SPEC.loader.exec_module(helper)


def test_nonce_is_consumed_once_across_helper_processes(monkeypatch, tmp_path):
    monkeypatch.setenv("PROGRAMDATA", str(tmp_path))
    nonce = uuid.uuid4()

    assert helper.claim_nonce(nonce, 9_999_999_999.0) is True
    assert helper.claim_nonce(nonce, 9_999_999_999.0) is False
    assert (tmp_path / "DuanjuQC" / "audit" / "nonces" / f"{nonce}.nonce").is_file()


def test_expired_nonce_records_are_cleaned(monkeypatch, tmp_path):
    monkeypatch.setenv("PROGRAMDATA", str(tmp_path))
    nonce_dir = tmp_path / "DuanjuQC" / "audit" / "nonces"
    nonce_dir.mkdir(parents=True)
    expired = nonce_dir / "expired.nonce"
    expired.write_text("0", encoding="utf-8")

    assert helper.claim_nonce(uuid.uuid4(), 9_999_999_999.0) is True
    assert not expired.exists()


def test_activate_resolve_does_not_regrab_an_already_foreground_window(monkeypatch):
    monkeypatch.setattr(helper, "foreground_resolve", lambda pid: pid == 1234)
    assert helper.activate_resolve(1234) is True


class FakeMenuItem:
    def __init__(self, name):
        self.element_info = type("Info", (), {"name": name, "automation_id": "", "control_type": "MenuItem"})()

    def window_text(self):
        return ""


def test_subtitle_preset_menu_filters_commands_and_preserves_names():
    items = [
        FakeMenuItem("短剧中文"),
        FakeMenuItem("Load Preset"),
        FakeMenuItem("Save as New Preset"),
        FakeMenuItem("Save Track as Preset"),
        FakeMenuItem("Update Preset"),
        FakeMenuItem("默认字幕"),
    ]

    assert helper.preset_names_from_menu(items) == ["短剧中文", "默认字幕"]
