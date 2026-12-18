"""Auditable, allow-listed Resolve UI automation.

The protocol exposes only fixed, named Resolve operations. It focuses Resolve,
uses UI Automation for subtitle preset menus, and never accepts caller-defined
keys, paths or mouse positions.
"""

from __future__ import annotations

import ctypes
import json
import os
import re
import sys
import time
import uuid
from ctypes import wintypes
from pathlib import Path

from pywinauto import Application, keyboard


user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
SW_RESTORE = 9
ASFW_ANY = -1
LSFW_UNLOCK = 2
WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
STEP_DELAY_SECONDS = 2.0
MAX_REQUEST_TTL_SECONDS = 30
SUBTITLE_OPTIONS_ID_SUFFIX = "frameEffectsWidgetsTitle.btnTitleOptions"
SUBTITLE_TRACK_ID_SUFFIX = "frameEffectsWidgetsTitle.btnTrack"
LOAD_PRESET_LABELS = {"load preset", "加载预设", "载入预设"}
PRESET_MENU_ACTION_PREFIXES = (
    "save preset",
    "save as new preset",
    "save track as preset",
    "load preset",
    "update preset",
    "delete preset",
    "import preset",
    "export preset",
    "保存预设",
    "另存为新预设",
    "保存轨道为预设",
    "保存轨道预设",
    "加载预设",
    "载入预设",
    "更新预设",
    "删除预设",
    "导入预设",
    "导出预设",
)


def audit(event: str, **details: object) -> None:
    root = audit_root()
    root.mkdir(parents=True, exist_ok=True)
    with (root / "resolve-input-helper.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "event": event, **details}, ensure_ascii=False) + "\n")


def audit_root() -> Path:
    return Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "DuanjuQC" / "audit"


def claim_nonce(nonce: uuid.UUID, expires_at: float) -> bool:
    """Atomically consume a request nonce across helper processes."""
    root = audit_root() / "nonces"
    root.mkdir(parents=True, exist_ok=True)
    now = time.time()
    for entry in root.glob("*.nonce"):
        try:
            if float(entry.read_text(encoding="utf-8")) < now:
                entry.unlink(missing_ok=True)
        except (OSError, ValueError):
            entry.unlink(missing_ok=True)
    target = root / f"{nonce}.nonce"
    try:
        descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL)
    except FileExistsError:
        return False
    try:
        os.write(descriptor, str(expires_at).encode("ascii"))
    finally:
        os.close(descriptor)
    return True


def foreground_resolve(expected_pid: int) -> bool:
    hwnd = user32.GetForegroundWindow()
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if int(pid.value) != expected_pid:
        return False
    image = ctypes.create_unicode_buffer(32768)
    process = kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not process:
        return False
    try:
        length = wintypes.DWORD(len(image))
        return bool(kernel32.QueryFullProcessImageNameW(process, 0, image, ctypes.byref(length))) and Path(image.value).name.lower() == "resolve.exe"
    finally:
        kernel32.CloseHandle(process)


def activate_resolve(expected_pid: int) -> bool:
    if foreground_resolve(expected_pid):
        return True

    target = wintypes.HWND()

    @WNDENUMPROC
    def find_window(hwnd: wintypes.HWND, _lparam: wintypes.LPARAM) -> bool:
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if int(pid.value) == expected_pid and user32.IsWindowVisible(hwnd):
            target.value = hwnd
            return False
        return True

    user32.EnumWindows(find_window, 0)
    if not target.value:
        return False
    user32.ShowWindow(target, SW_RESTORE)
    foreground = user32.GetForegroundWindow()
    foreground_pid = wintypes.DWORD()
    target_pid = wintypes.DWORD()
    foreground_thread = user32.GetWindowThreadProcessId(foreground, ctypes.byref(foreground_pid))
    target_thread = user32.GetWindowThreadProcessId(target, ctypes.byref(target_pid))
    attached = False
    try:
        # Resolve can be blocked by the foreground lock held by the plugin's
        # Electron window. Attach the input queues only for this hand-off.
        user32.AllowSetForegroundWindow(ASFW_ANY)
        user32.LockSetForegroundWindow(LSFW_UNLOCK)
        if foreground_thread and target_thread and foreground_thread != target_thread:
            attached = bool(user32.AttachThreadInput(foreground_thread, target_thread, True))
        user32.BringWindowToTop(target)
        user32.SetForegroundWindow(target)
        user32.SetActiveWindow(target)
    finally:
        if attached:
            user32.AttachThreadInput(foreground_thread, target_thread, False)

    for _ in range(20):
        if foreground_resolve(expected_pid):
            return True
        time.sleep(0.05)
    return False


def freeze_tail_frame_to_two_seconds(resolve_pid: int, duration_frames: int) -> None:
    app = Application(backend="uia").connect(process=resolve_pid)
    if not foreground_resolve(resolve_pid):
        raise RuntimeError("Resolve lost foreground focus before automation started")
    # Audited against DaVinci Resolve-grk key preset:
    # Shift+V Select Item at Playhead; Ctrl+B Blade Razor; Shift+R Freeze
    # Frame; Ctrl+D Change Clip Duration.  The plug-in has already positioned
    # the playhead on the last frame of the tail clip.
    keyboard.send_keys("+v")
    keyboard.send_keys("^b")
    keyboard.send_keys("+v")
    keyboard.send_keys("+r")
    keyboard.send_keys("^d")
    # Resolve exposes this as an embedded dialog inside its main window, not a
    # separate Window.  Its automation id was verified on the live instance.
    duration = app.top_window().child_window(
        auto_id="UiMainWindow.UiTiItemDurationChangeDialog.frameBody.frameBodyInternal.frameControls.frameDurationContainer.m_DurationLineEdit",
        control_type="Edit",
    ).wait("visible", timeout=1, retry_interval=0.05)
    duration.click_input()
    duration.type_keys(f"^a{duration_frames}{{ENTER}}", with_spaces=True, set_foreground=False)


def normalize_audio_to_zero(resolve_pid: int) -> dict[str, object]:
    app = Application(backend="uia").connect(process=resolve_pid)
    if not foreground_resolve(resolve_pid):
        raise RuntimeError("Resolve lost foreground focus before normalization started")
    main = app.top_window()
    mode = main.child_window(
        auto_id="UiMainWindow.UiNormalizeAudioLevelsDialog.frameBody.frameBodyInternal.m_BodyFrame.frameControls.frameNormalizationMode.normalizationModeComboBox",
        control_type="ComboBox",
    )
    apply_button = main.child_window(
        auto_id="UiMainWindow.UiNormalizeAudioLevelsDialog.frameBody.frameBodyInternal.frameButtonsContainer.pushButton_Apply",
        control_type="Button",
    )

    # A page or timeline switch in Resolve is asynchronous.  Retry opening the
    # dialog locally so a dropped first shortcut does not turn into a false
    # success.  Escape closes a partially opened dialog before the next try.
    opened_attempt = 0
    for attempt in range(1, 4):
        opened_attempt = attempt
        if not foreground_resolve(resolve_pid) and not activate_resolve(resolve_pid):
            raise RuntimeError("Resolve lost foreground focus during normalization")
        keyboard.send_keys("{ESC}")
        time.sleep(0.15)
        keyboard.send_keys("^a")
        time.sleep(0.15)
        keyboard.send_keys("s")
        try:
            mode.wait("visible enabled", timeout=2.5, retry_interval=0.05)
            break
        except Exception:
            audit("normalization_retry", attempt=attempt, reason="dialog_not_visible")
    else:
        raise RuntimeError("Normalize Audio Levels dialog did not open after 3 attempts")

    # Do not rely on whichever field Resolve happened to focus.  Locate the
    # visible numeric edit inside this exact dialog, focus it explicitly and
    # replace its value.
    target_level = None
    for edit in main.descendants(control_type="Edit"):
        automation_id = str(getattr(edit.element_info, "automation_id", "") or "")
        if "UiNormalizeAudioLevelsDialog" in automation_id and edit.is_visible() and edit.is_enabled():
            target_level = edit
            break
    if target_level is None:
        raise RuntimeError("Normalize target-level field was not found")
    target_level.click_input()
    target_level.type_keys("^a0", with_spaces=True, set_foreground=False)
    apply_button.wait("visible enabled", timeout=2, retry_interval=0.05)
    apply_button.click_input()
    mode.wait_not("visible", timeout=5, retry_interval=0.05)
    return {
        "verified": True,
        "verification": "dialog_applied_and_closed",
        "dialog_attempt": opened_attempt,
        "target_level": 0,
    }


def visible_ui_roots(app: Application, main: object) -> list[object]:
    roots: list[object] = []
    seen: set[object] = set()
    candidates = [main]
    try:
        candidates.extend(app.windows())
    except Exception:
        pass
    for candidate in candidates:
        try:
            handle = candidate.handle
        except Exception:
            handle = id(candidate)
        if handle in seen:
            continue
        try:
            if candidate.is_visible():
                roots.append(candidate)
                seen.add(handle)
        except Exception:
            continue
    return roots


def control_text(control: object) -> str:
    try:
        name = str(getattr(control.element_info, "name", "") or "").strip()
    except Exception:
        name = ""
    if name:
        return name
    try:
        return str(control.window_text() or "").strip()
    except Exception:
        return ""


def control_automation_id(control: object) -> str:
    try:
        return str(getattr(control.element_info, "automation_id", "") or "")
    except Exception:
        return ""


def is_visible_enabled(control: object) -> bool:
    try:
        return bool(control.is_visible() and control.is_enabled())
    except Exception:
        return False


def find_control_by_id_suffix(app: Application, main: object, suffix: str, timeout: float = 4.0) -> object:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for root in visible_ui_roots(app, main):
            try:
                descendants = root.descendants()
            except Exception:
                continue
            for control in descendants:
                if control_automation_id(control).endswith(suffix) and is_visible_enabled(control):
                    return control
        time.sleep(0.08)
    raise RuntimeError(f"Resolve UI control not found: {suffix}")


def visible_menu_items(app: Application, main: object) -> list[object]:
    items: list[object] = []
    seen: set[tuple[str, str, str]] = set()
    for root in visible_ui_roots(app, main):
        try:
            descendants = root.descendants(control_type="MenuItem")
        except Exception:
            continue
        for item in descendants:
            if not is_visible_enabled(item):
                continue
            key = (control_automation_id(item), control_text(item), str(getattr(item.element_info, "control_type", "")))
            if key in seen:
                continue
            seen.add(key)
            items.append(item)
    return items


def normalized_menu_text(value: str) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip().casefold()


def find_menu_item(app: Application, main: object, labels: set[str]) -> object | None:
    normalized = {normalized_menu_text(label) for label in labels}
    for item in visible_menu_items(app, main):
        if normalized_menu_text(control_text(item)) in normalized:
            return item
    return None


def is_load_preset_item(item: object) -> bool:
    text = normalized_menu_text(control_text(item))
    return text in LOAD_PRESET_LABELS or text.startswith("load preset") or text.startswith("加载预设") or text.startswith("载入预设")


def open_subtitle_options(app: Application, main: object) -> None:
    # This is the fixed shortcut already used by the installed Resolve
    # keyboard preset: select the subtitle item under the playhead. The caller
    # controls only the playhead through the Resolve API, never this key.
    keyboard.send_keys("+v")
    time.sleep(0.35)
    track = find_control_by_id_suffix(app, main, SUBTITLE_TRACK_ID_SUFFIX)
    try:
        if int(track.get_toggle_state()) == 0:
            track.click_input()
            time.sleep(0.25)
    except Exception as error:
        raise RuntimeError(f"无法切换到字幕轨道样式：{error}") from error
    options = find_control_by_id_suffix(app, main, SUBTITLE_OPTIONS_ID_SUFFIX)
    options.click_input()
    time.sleep(0.3)


def preset_names_from_menu(items: list[object]) -> list[str]:
    names: list[str] = []
    seen: set[str] = set()
    for item in items:
        text = control_text(item)
        normalized = normalized_menu_text(text)
        if not text or normalized in {"cancel", "close", "取消", "关闭"}:
            continue
        if any(normalized.startswith(prefix) for prefix in PRESET_MENU_ACTION_PREFIXES):
            continue
        if normalized not in seen:
            names.append(text)
            seen.add(normalized)
    return names


def list_subtitle_presets(resolve_pid: int) -> dict[str, object]:
    app = Application(backend="uia").connect(process=resolve_pid)
    if not foreground_resolve(resolve_pid):
        raise RuntimeError("Resolve lost foreground focus before reading subtitle presets")
    main = app.top_window()
    open_subtitle_options(app, main)
    try:
        items = visible_menu_items(app, main)
        load = next((item for item in items if is_load_preset_item(item)), None)
        if load is not None:
            load.click_input()
            time.sleep(0.35)
        return {"presets": preset_names_from_menu(visible_menu_items(app, main))}
    finally:
        keyboard.send_keys("{ESC}")
        time.sleep(0.1)


def apply_subtitle_preset(resolve_pid: int, preset_name: object) -> dict[str, object]:
    name = str(preset_name or "").strip()
    if not name or len(name) > 200 or any(ord(char) < 32 or ord(char) == 127 for char in name):
        raise RuntimeError("Invalid subtitle preset name")
    app = Application(backend="uia").connect(process=resolve_pid)
    if not foreground_resolve(resolve_pid):
        raise RuntimeError("Resolve lost foreground focus before applying subtitle preset")
    main = app.top_window()
    open_subtitle_options(app, main)
    try:
        target = find_menu_item(app, main, {name})
        if target is None:
            load = next((item for item in visible_menu_items(app, main) if is_load_preset_item(item)), None)
            if load is None:
                raise RuntimeError(f"Subtitle preset not found: {name}")
            load.click_input()
            time.sleep(0.35)
            target = find_menu_item(app, main, {name})
        if target is None:
            raise RuntimeError(f"Subtitle preset not found: {name}")
        target.click_input()
        time.sleep(0.35)
        # Some Resolve versions expose an explicit Load Preset action after
        # selecting the preset name; if the menu closed, the click already did
        # the apply action.
        load = next((item for item in visible_menu_items(app, main) if is_load_preset_item(item)), None)
        if load is not None:
            load.click_input()
            time.sleep(0.4)
        return {"applied": True, "presetName": name}
    finally:
        keyboard.send_keys("{ESC}")
        time.sleep(0.1)


def main() -> int:
    try:
        request = json.loads(sys.stdin.read())
        nonce = uuid.UUID(str(request.get("nonce")))
        expires_at = float(request.get("expiresAt"))
        resolve_pid = int(request.get("resolvePid"))
        duration_frames = int(request.get("durationFrames", 0))
    except Exception as error:
        audit("rejected", reason="invalid_request", detail=str(error))
        print(json.dumps({"ok": False, "error": "invalid request"}))
        return 2
    action = request.get("action")
    audit("received", nonce=str(nonce), action=action, resolvePid=resolve_pid)
    now = time.time()
    if (
        action not in {"freeze_tail_frame_two_seconds", "normalize_audio_zero", "list_subtitle_presets", "apply_subtitle_preset"}
        or resolve_pid <= 0
        or expires_at <= now
        or expires_at > now + MAX_REQUEST_TTL_SECONDS
    ):
        audit("rejected", nonce=str(nonce), reason="action_expired_or_not_allowed")
        print(json.dumps({"ok": False, "error": "Request must be current and use an allowed action"}))
        return 3
    if not claim_nonce(nonce, expires_at):
        audit("rejected", nonce=str(nonce), action=action, reason="nonce_replayed")
        print(json.dumps({"ok": False, "error": "Request nonce was already used"}))
        return 3
    try:
        # The plug-in window owns focus while its IPC handler is running.
        # Explicitly activate the already-verified Resolve process before any
        # shortcut, then recheck that the activation succeeded.
        if not activate_resolve(resolve_pid):
            raise RuntimeError("Could not activate the target Resolve window")
        if action == "freeze_tail_frame_two_seconds":
            if duration_frames <= 0 or duration_frames > 240:
                raise RuntimeError("Invalid tail-frame duration")
            freeze_tail_frame_to_two_seconds(resolve_pid, duration_frames)
            mode = "tail_frame_freeze_2_seconds"
            result = {}
        elif action == "normalize_audio_zero":
            result = normalize_audio_to_zero(resolve_pid)
            mode = "normalize_audio_zero_default_mode"
        elif action == "list_subtitle_presets":
            result = list_subtitle_presets(resolve_pid)
            mode = "subtitle_presets_listed"
        else:
            result = apply_subtitle_preset(resolve_pid, request.get("presetName"))
            mode = "subtitle_preset_applied"
        audit("completed", nonce=str(nonce), action=action, mode=mode)
        response = {"ok": True, "action": action, "nonce": str(nonce)}
        response.update(result)
        print(json.dumps(response))
        return 0
    except Exception as error:
        audit("failed", nonce=str(nonce), action=action, detail=str(error))
        print(json.dumps({"ok": False, "error": str(error)}))
        return 4


if __name__ == "__main__":
    raise SystemExit(main())
