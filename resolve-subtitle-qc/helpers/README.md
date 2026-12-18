# Resolve Input Helper

`resolve_input_helper.py` is a deliberately narrow Windows UI Automation bridge. It accepts one JSON request on stdin and supports the fixed actions `freeze_tail_frame_two_seconds`, `normalize_audio_zero`, `list_subtitle_presets`, and `apply_subtitle_preset`. It needs the installed Python package `pywinauto` (installed with `python -m pip install pywinauto`).

Before emitting any input it verifies that the requested process is the foreground `Resolve.exe`, validates a UUID nonce and a maximum 30-second expiry, atomically consumes the nonce to prevent replay, and writes JSONL audit events to `%ProgramData%\DuanjuQC\audit\resolve-input-helper.jsonl`.

The plugin uses Resolve API to position the playhead on the tail clip's final frame. The helper then applies the fixed shortcuts from the supplied `DaVinci Resolve-grk` preset: `Shift+V`, `Ctrl+B`, `Shift+V`, `Shift+R`, `Ctrl+D`, then sets the duration dialog to `00:00:02:00`. There are no hard-coded mouse coordinates or caller-defined keystrokes.

For subtitle presets, the plugin first positions the playhead on an existing subtitle item. The helper opens the Subtitle Inspector's track-style options menu through UI Automation, returns the visible saved preset names, and can apply only the exact preset name selected by the user. The preset actions never accept caller-defined keyboard shortcuts or coordinates.
