"""Create or verify stable API, Web route and Resolve-plugin boundary snapshots.

Run from the repository root:
    python scripts/check_contracts.py --write
    python scripts/check_contracts.py
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
SNAPSHOT = ROOT / "docs" / "api" / "contract-snapshot.json"
PLUGIN_ROOT = ROOT / "resolve-subtitle-qc" / "com.duanju.subtitleqc"


def _normalized_openapi() -> dict[str, Any]:
    sys.path.insert(0, str(BACKEND))
    from main import app

    schema = app.openapi()
    return {
        "paths": {
            path: {
                method: {
                    key: operation[key]
                    for key in ("operationId", "parameters", "requestBody", "responses", "security")
                    if key in operation
                }
                for method, operation in sorted(operations.items())
                if method in {"get", "post", "put", "delete", "patch"}
            }
            for path, operations in sorted(schema["paths"].items())
        },
        "components": {
            "schemas": schema.get("components", {}).get("schemas", {}),
            "securitySchemes": schema.get("components", {}).get("securitySchemes", {}),
        },
    }


def _registered_ipc_handlers(main_source: str) -> list[str]:
    """Channels registered through registerIpcHandlers(ipcMain, { 'qc:...': ... }).

    The handlers map in main.js is the single auditable contract surface
    (main/ipc.js just loops Object.entries). Keys are quoted channel names.
    Direct ipcMain.handle('...') calls remain as a fallback so either
    registration style stays visible to the snapshot.
    """
    call = re.search(r"registerIpcHandlers\s*\(\s*ipcMain\s*,\s*\{", main_source)
    if call:
        start = call.end() - 1  # the opening brace of the handlers object
        depth = 0
        end = start
        for index, char in enumerate(main_source[start:], start):
            if char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    end = index
                    break
        body = main_source[start + 1 : end]
        keys = re.findall(r"['\"](qc:[^'\"]+)['\"]\s*:", body)
        if keys:
            return sorted(set(keys))
    return sorted(set(re.findall(r"ipcMain\.handle\(\s*['\"]([^'\"]+)['\"]", main_source)))


def _preload_request_channels(preload_source: str) -> list[str]:
    """Channels the renderer sends to main via the preload bridge (invoke/send)."""
    return sorted(set(re.findall(r"ipcRenderer\.(?:invoke|send|sendSync)\(\s*['\"](qc:[^'\"]+)['\"]", preload_source)))


def _plugin_contract() -> dict[str, Any]:
    manifest = (PLUGIN_ROOT / "manifest.xml").read_text(encoding="utf-8")
    preload = (PLUGIN_ROOT / "preload.js").read_text(encoding="utf-8")
    main = (PLUGIN_ROOT / "main.js").read_text(encoding="utf-8")
    routes = (ROOT / "frontend-vue" / "src" / "router" / "index.js").read_text(encoding="utf-8")
    return {
        "manifest_sha256": hashlib.sha256(manifest.encode()).hexdigest(),
        "ipc_handlers": _registered_ipc_handlers(main),
        "preload_channels": sorted(set(re.findall(r"['\"](qc:[^'\"]+)['\"]", preload))),
        "renderer_channels": _preload_request_channels(preload),
        "web_routes": sorted(set(re.findall(r"path:\s*['\"]([^'\"]+)", routes))),
    }


def build_snapshot() -> dict[str, Any]:
    return {"openapi": _normalized_openapi(), "clients": _plugin_contract()}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true", help="write the current snapshot")
    args = parser.parse_args()
    current = build_snapshot()
    rendered = json.dumps(current, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.write:
        SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
        SNAPSHOT.write_text(rendered, encoding="utf-8")
        print(f"Wrote {SNAPSHOT.relative_to(ROOT)}")
        return 0
    if not SNAPSHOT.exists():
        print(f"Missing {SNAPSHOT.relative_to(ROOT)}; run with --write.", file=sys.stderr)
        return 2
    expected = SNAPSHOT.read_text(encoding="utf-8")
    if expected != rendered:
        print("Contract snapshot differs. Review intentional API/client changes and run with --write.", file=sys.stderr)
        return 1
    print("Contract snapshot matches.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
