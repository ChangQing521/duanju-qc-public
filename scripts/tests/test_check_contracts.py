"""Drift guards for the Resolve-plugin IPC contract snapshot."""
from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "check_contracts.py"
SPEC = importlib.util.spec_from_file_location("check_contracts", SCRIPT)
assert SPEC and SPEC.loader
check_contracts = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = check_contracts
SPEC.loader.exec_module(check_contracts)


@pytest.fixture(scope="module")
def contract() -> dict:
    return check_contracts._plugin_contract()


def test_ipc_handlers_are_extracted_from_register_ipc_handlers_map(contract) -> None:
    handlers = contract["ipc_handlers"]
    assert handlers, "ipc_handlers extraction matched nothing"
    assert "qc:scan" in handlers
    assert "qc:cancel-operation" in handlers
    # Registration goes through the object literal in main.js, not ipcMain.handle().
    assert "qc:progress" not in handlers


def test_preload_request_channels_are_extracted_from_invoke_calls(contract) -> None:
    renderer_channels = contract["renderer_channels"]
    assert renderer_channels, "renderer_channels extraction matched nothing"
    assert "qc:scan" in renderer_channels
    # Push-only listeners are not renderer→main request channels.
    assert "qc:progress" not in renderer_channels


def test_preload_channels_subset_of_registered_handlers(contract) -> None:
    """Drift scenario: preload invokes a channel the main process never registers.

    Main→renderer push channels (ipcRenderer.on, e.g. qc:progress) are emitted
    via webContents.send and are intentionally not ipcMain.handle registrations,
    so they are excluded from the subset check.
    """
    preload_source = (check_contracts.PLUGIN_ROOT / "preload.js").read_text(encoding="utf-8")
    push_channels = set(re.findall(r"ipcRenderer\.on\(\s*['\"]([^'\"]+)['\"]", preload_source))
    request_channels = set(contract["preload_channels"]) - push_channels
    registered = set(contract["ipc_handlers"])
    missing = sorted(request_channels - registered)
    assert not missing, f"preload exposes channels with no registered handler: {missing}"


def test_renderer_request_channels_subset_of_registered_handlers(contract) -> None:
    missing = sorted(set(contract["renderer_channels"]) - set(contract["ipc_handlers"]))
    assert not missing, f"renderer invokes unregistered handlers: {missing}"
