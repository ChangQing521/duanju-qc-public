"""Local Qwen3-TTS voice cloning service for a single 8GB GPU."""
from __future__ import annotations

import gc
import json
import logging
import os
import subprocess
import sys
import threading
from functools import lru_cache
from pathlib import Path
from typing import Callable
from qc.runtime import runtime_paths

MODEL_CACHE_DIR = runtime_paths().models / "tts"
MODEL_CACHE_DIR.mkdir(parents=True, exist_ok=True)

# Keep all downloaded TTS checkpoints and auxiliary Hugging Face / ModelScope
# artifacts inside the project drive.  This module is also imported by the web
# server before a model is loaded, so these defaults prevent C: from becoming
# an implicit cache location on Windows.
os.environ.setdefault("HF_HOME", str(MODEL_CACHE_DIR / "huggingface"))
os.environ.setdefault("MODELSCOPE_CACHE", str(MODEL_CACHE_DIR / "modelscope"))
os.environ.setdefault("TORCH_HOME", str(MODEL_CACHE_DIR / "torch"))

MODEL_ID = os.getenv("QC_QWEN_TTS_MODEL", "Qwen/Qwen3-TTS-12Hz-0.6B-Base")
DEVICE = os.getenv("QC_TTS_DEVICE", "cuda:0")
_model = None
_lock = threading.Lock()
logger = logging.getLogger(__name__)


def _model_source() -> str:
    """Return the configured model directory without triggering a network lookup."""
    configured_path = Path(MODEL_ID).expanduser()
    if configured_path.is_dir():
        return str(configured_path)

    # Windows installations without Developer Mode cannot create the
    # symlinks used by Hugging Face's shared cache.  Accept a project-local
    # direct checkout as a no-admin fallback before scanning the hub cache.
    direct_candidates = (
        MODEL_CACHE_DIR / MODEL_ID.rsplit("/", 1)[-1],
        MODEL_CACHE_DIR / MODEL_ID.replace("/", "--"),
    )
    for candidate in direct_candidates:
        if (candidate / "config.json").is_file():
            return str(candidate)

    repository = MODEL_CACHE_DIR / "huggingface" / "hub" / f"models--{MODEL_ID.replace('/', '--')}"
    snapshots = repository / "snapshots"
    revision = repository / "refs" / "main"
    candidates: list[Path] = []
    if revision.is_file():
        candidates.append(snapshots / revision.read_text(encoding="utf-8").strip())
    if snapshots.is_dir():
        candidates.extend(sorted(snapshots.iterdir(), reverse=True))

    for candidate in candidates:
        if (candidate / "config.json").is_file():
            return str(candidate)

    raise RuntimeError(
        f"Qwen3-TTS model is not available locally: {MODEL_ID}. "
        f"Download it to {repository} before starting voice cloning."
    )


def _load_model():
    global _model
    if _model is None:
        with _lock:
            if _model is None:
                import torch
                from qwen_tts import Qwen3TTSModel
                dtype = torch.bfloat16 if DEVICE.startswith("cuda") and torch.cuda.is_bf16_supported() else torch.float16
                _model = Qwen3TTSModel.from_pretrained(
                    _model_source(),
                    device_map=DEVICE,
                    dtype=dtype,
                    local_files_only=True,
                    attn_implementation=_attention_implementation(),
                )
    return _model


def _attention_implementation() -> str:
    """Use Torch SDPA by default; it is fused on CUDA and works on Windows."""
    requested = os.getenv("QC_TTS_ATTENTION", "sdpa").strip().lower()
    if requested not in {"sdpa", "eager", "flash_attention_2"}:
        requested = "sdpa"
    if requested == "flash_attention_2":
        try:
            import flash_attn  # noqa: F401
        except ImportError:
            logger.warning("FlashAttention-2 requested but unavailable; falling back to Torch SDPA")
            return "sdpa"
    return requested


def _safe_waveform(waveform):
    """Clamp occasional out-of-range model samples before writing a WAV."""
    import numpy as np

    if hasattr(waveform, "detach"):
        waveform = waveform.detach().float().cpu().numpy()
    samples = np.asarray(waveform, dtype=np.float32).squeeze()
    samples = np.nan_to_num(samples, nan=0.0, posinf=1.0, neginf=-1.0)
    peak = float(np.max(np.abs(samples))) if samples.size else 0.0
    if peak > 0.999:
        samples = samples * (0.999 / peak)
    return np.clip(samples, -0.999, 0.999)


def release_model() -> None:
    global _model
    with _lock:
        _model = None
        gc.collect()
        try:
            import torch
            if torch.cuda.is_available(): torch.cuda.empty_cache()
        except (ImportError, OSError):
            pass


@lru_cache(maxsize=1)
def _probe_torch_status() -> dict[str, object]:
    """Probe PyTorch outside the API process so a broken native DLL cannot crash it."""
    command = (
        "import json, torch; "
        "cuda=torch.cuda.is_available(); "
        "print(json.dumps({'cuda': cuda}, separators=(',', ':')))"
    )
    creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    try:
        result = subprocess.run(
            [sys.executable, "-c", command],
            capture_output=True,
            text=True,
            timeout=15,
            check=True,
            creationflags=creationflags,
        )
        return json.loads(result.stdout.strip().splitlines()[-1])
    except (OSError, subprocess.SubprocessError, ValueError, IndexError, json.JSONDecodeError):
        return {"cuda": False, "error": "PyTorch runtime unavailable"}


def status() -> dict[str, object]:
    probe = _probe_torch_status()
    cuda = bool(probe.get("cuda"))
    available = cuda or (DEVICE == "cpu" and "error" not in probe)
    return {
        "available": available,
        "device": DEVICE if cuda else ("cpu" if available else "unavailable"),
        "model": MODEL_ID,
        "loaded": _model is not None,
    }


def synthesize(*, text: str, reference_audio: str | Path, reference_text: str, output_path: str | Path,
               progress: Callable[[float, str], None] | None = None) -> Path:
    if not text.strip(): raise ValueError("待合成文本不能为空")
    if not reference_text.strip(): raise ValueError("请先补全参考音频的文字稿")
    if progress: progress(0.1, "正在释放语音识别模型显存")
    # ASR/TTS cannot coexist reliably on the 8GB card.
    from qc.asr import unload_models
    unload_models()
    if progress: progress(0.25, "正在加载 Qwen3-TTS 模型")
    model = _load_model()
    if progress: progress(0.5, "正在生成克隆语音")
    wavs, sample_rate = model.generate_voice_clone(
        text=text, language="Chinese", ref_audio=str(reference_audio), ref_text=reference_text,
    )
    if progress: progress(0.9, "正在写入音频文件")
    import soundfile as sf
    from qc.infrastructure.atomic_files import publish, staging_path
    target = Path(output_path)
    staged = staging_path(target)
    try:
        sf.write(staged, _safe_waveform(wavs[0]), sample_rate)
        publish(staged, target)
    finally:
        staged.unlink(missing_ok=True)
    if progress: progress(1.0, "克隆语音生成完成")
    return target
