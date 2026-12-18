"""剧灵启动脚本

环境变量：
  QC_HOST              监听地址，默认 0.0.0.0（局域网可访问）
  QC_PORT              监听端口，默认 8863
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime
import importlib.util
import os
from pathlib import Path
import socket
import subprocess
import sys

LOG_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
STARTUP_MODULES = (
    "uvicorn",
    "fastapi",
    "pydantic",
    "httpx",
    "cv2",
    "numpy",
    "funasr",
    "qwen_asr",
    "qwen_tts",
    "demucs",
    "torchaudio",
)

_RUNTIME_PROXY_ENV_NAMES = (
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "ALL_PROXY",
    "http_proxy",
    "https_proxy",
    "all_proxy",
    "NPM_CONFIG_PROXY",
    "NPM_CONFIG_HTTPS_PROXY",
    "npm_config_proxy",
    "npm_config_https_proxy",
    "ELECTRON_GET_USE_PROXY",
)


def _disable_runtime_proxies() -> None:
    """Keep application HTTP calls direct; downloads set a proxy explicitly."""
    for name in _RUNTIME_PROXY_ENV_NAMES:
        os.environ.pop(name, None)


def _missing_startup_modules() -> list[str]:
    """Return dependencies required before Uvicorn can import ``main``."""
    missing: list[str] = []
    for module_name in STARTUP_MODULES:
        try:
            available = importlib.util.find_spec(module_name) is not None
        except (ImportError, ModuleNotFoundError, ValueError):
            available = False
        if not available:
            missing.append(module_name)
    return missing


def _python_has_startup_modules(python_executable: Path) -> bool:
    check = (
        "import importlib.util, sys; "
        f"names = {STARTUP_MODULES!r}; "
        "sys.exit(0 if all(importlib.util.find_spec(name) is not None for name in names) else 1)"
    )
    try:
        result = subprocess.run(
            [str(python_executable), "-c", check],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0


def _project_python() -> Path:
    """Return the only supported application interpreter."""
    project_root = Path(__file__).resolve().parents[1]
    isolated = project_root / ".venv" / "Scripts" / "python.exe"
    if not isolated.is_file():
        raise RuntimeError(
            f"项目 Python 环境不存在：{isolated}。"
            "请从项目根目录运行 powershell -ExecutionPolicy Bypass -File .\\scripts\\setup.ps1。"
        )
    return isolated.resolve()


def _relaunch_with(python_executable: Path) -> None:
    print(
        "自动切换到项目 .venv 解释器："
        f"{python_executable}",
        flush=True,
    )
    os.execv(
        str(python_executable),
        [str(python_executable), str(Path(__file__).resolve()), *sys.argv[1:]],
    )


def _ensure_startup_environment() -> None:
    """Always run the service from the repository-owned .venv."""
    project_python = _project_python()
    if Path(sys.executable).resolve() != project_python:
        if not _python_has_startup_modules(project_python):
            raise RuntimeError(
                f"项目 Python 缺少启动依赖：{project_python}。"
                "请运行 powershell -ExecutionPolicy Bypass -File .\\scripts\\setup.ps1。"
            )
        _relaunch_with(project_python)

    missing = _missing_startup_modules()
    if not missing:
        return

    missing_text = ", ".join(missing)
    raise RuntimeError(
        f"当前 Python ({sys.executable}) 缺少启动依赖：{missing_text}。"
        "请运行 powershell -ExecutionPolicy Bypass -File .\\scripts\\setup.ps1。"
    )


def _build_log_config() -> dict:
    """Add a full timestamp to every Uvicorn console log line."""
    from uvicorn.config import LOGGING_CONFIG

    config = deepcopy(LOGGING_CONFIG)
    config["formatters"]["default"].update(
        fmt="%(asctime)s %(levelprefix)s %(message)s",
        datefmt=LOG_DATE_FORMAT,
    )
    config["formatters"]["access"].update(
        fmt='%(asctime)s %(levelprefix)s %(client_addr)s - "%(request_line)s" %(status_code)s',
        datefmt=LOG_DATE_FORMAT,
    )
    return config


def _print_startup(message: str) -> None:
    """Keep the startup banner consistent with the server log format."""
    print(f"{datetime.now().strftime(LOG_DATE_FORMAT)} {message}", flush=True)


def _local_ip() -> str:
    """获取本机局域网 IP 地址。"""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def get_host() -> str:
    return os.environ.get("QC_HOST", "0.0.0.0")


def main() -> None:
    _disable_runtime_proxies()
    _ensure_startup_environment()
    import uvicorn

    host = get_host()
    port = int(os.environ.get("QC_PORT", "8863"))

    _print_startup("=" * 50)
    _print_startup("  剧灵")
    _print_startup("=" * 50)
    _print_startup(f"  本机访问：http://127.0.0.1:{port}/")
    if host == "0.0.0.0":
        lan_ip = _local_ip()
        _print_startup(f"  局域网访问：http://{lan_ip}:{port}/")
    _print_startup("=" * 50)

    uvicorn.run(
        "main:app",
        host=host,
        port=port,
        log_level="info",
        log_config=_build_log_config(),
    )


if __name__ == "__main__":
    main()
