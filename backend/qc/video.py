"""视频检测模块：规格校验。"""
from __future__ import annotations

from pathlib import Path

# 模块级缓存 cv2，避免重复 import
_cv2 = None

EXPECTED_FPS = 25.0
VALID_RESOLUTIONS = [(1080, 1920), (1920, 1080)]


def _get_cv2():
    global _cv2
    if _cv2 is None:
        try:
            import cv2
            _cv2 = cv2
        except ImportError as exc:
            raise RuntimeError("需要 opencv-python：pip install opencv-python") from exc
    return _cv2


# ── 规格检查 ──

def check_video_specs(
    video_path: str | Path,
    expected_fps: float = EXPECTED_FPS,
    valid_resolutions: list[tuple[int, int]] | None = None,
) -> dict[str, object]:
    if valid_resolutions is None:
        valid_resolutions = VALID_RESOLUTIONS

    cv2 = _get_cv2()
    capture = cv2.VideoCapture(str(video_path))
    if not capture.isOpened():
        raise ValueError(f"无法打开视频：{video_path}")

    try:
        fps = capture.get(cv2.CAP_PROP_FPS) or 0.0
        width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
    finally:
        capture.release()

    issues: list[str] = []
    if abs(fps - expected_fps) > 0.1:
        issues.append(f"帧率不符合要求：当前 {fps:.2f} fps，要求 {expected_fps:.0f} fps")

    resolution_ok = (width, height) in valid_resolutions
    if not resolution_ok:
        expected_str = " / ".join(f"{w}×{h}" for w, h in valid_resolutions)
        issues.append(f"分辨率不符合要求：当前 {width}×{height}，要求 {expected_str}")

    return {
        "fps": round(fps, 2),
        "width": width,
        "height": height,
        "expected_fps": expected_fps,
        "valid_resolutions": valid_resolutions,
        "issues": issues,
        "pass": len(issues) == 0,
    }
