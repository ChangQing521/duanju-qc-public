"""Qwen3-ASR subtitle pipeline.

The module deliberately keeps recognition, text decisions and alignment separate:
the caller may change text through the subtitle agents, but timestamps are always
generated again from the final text by Qwen3-ForcedAligner.
"""
from __future__ import annotations

import gc
import os
import re
import subprocess
import tempfile
import threading
import unicodedata
import wave
from difflib import SequenceMatcher
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable
from qc.asr_languages import DEFAULT_ASR_LANGUAGE
from qc.chinese_boundary import BoundaryAnalysis
from qc.runtime import runtime_paths
from qc.subtitle import clean_subtitle_text, strip_subtitle_markup

MODELS_DIR = runtime_paths().models / "qwen3-asr"
MODELS_DIR.mkdir(parents=True, exist_ok=True)
TEMP_DIR = runtime_paths().temp
TEMP_DIR.mkdir(parents=True, exist_ok=True)

# Never let ModelScope/HuggingFace write model files to the system drive.
os.environ.setdefault("MODELSCOPE_CACHE", str(MODELS_DIR / "modelscope"))
os.environ.setdefault("HF_HOME", str(MODELS_DIR / "huggingface"))

_SMALL_ASR_MODEL = MODELS_DIR / "Qwen3-ASR-0.6B"
_LARGE_ASR_MODEL = MODELS_DIR / "Qwen3-ASR-1.7B"
ASR_MODEL_ID = os.getenv(
    "QC_QWEN_ASR_MODEL",
    str(_SMALL_ASR_MODEL if _SMALL_ASR_MODEL.exists() else _LARGE_ASR_MODEL),
)
ALIGNER_MODEL_ID = os.getenv("QC_QWEN_ALIGNER_MODEL", str(MODELS_DIR / "Qwen3-ForcedAligner-0.6B"))
ASR_DEVICE = os.getenv("QC_ASR_DEVICE", "cuda:0")
_model_lock = threading.Lock()
# 全局模型会话锁：recognize()/align() 全程持锁，防止并发任务互相清空
# 全局模型指针，导致同一时刻多份模型驻留显存（8GB 卡会 OOM）。
_session_lock = threading.RLock()
_recognizer: Any | None = None
_aligner: Any | None = None
_vad: Any | None = None
VAD_MODEL_DIR = runtime_paths().models / "iic" / "speech_fsmn_vad_zh-cn-16k-common-pytorch"


@dataclass(frozen=True)
class Recognition:
    text: str
    language: str | None = None
    raw: dict[str, Any] | None = None
    chunks: list[dict[str, Any]] | None = None



# ── VAD / 断句 / 对齐参数（原先散落的魔法数字，集中命名便于调参）──

#: VAD 短于此时长的窗口直接丢弃（毫秒）
VAD_MIN_WINDOW_MS = 180
#: VAD 窗口前后扩展（毫秒），防止起止被截断
VAD_PAD_MS = 120
#: 相邻 VAD 窗口间距小于此值时合并（毫秒）
VAD_MERGE_GAP_MS = 450
#: 合并后窗口总时长上限（毫秒）
VAD_MAX_WINDOW_MS = 28_000

#: 强制对齐时单字最大持续时长（毫秒），超过则截断
ALIGN_MAX_CHAR_MS = 600
#: 对齐字间间隙超过此值（毫秒）时重新锚定
ALIGN_GAP_REANCHOR_MS = 1_000
#: 重新锚定后单字占位时长（毫秒）
ALIGN_FALLBACK_CHAR_MS = 160

#: 字幕断句：间隙 ≥ 此值（毫秒）优先断句
BREAK_GAP_MS = 600
#: 字幕断句：间隙 ≥ 此值（毫秒）可断句
BREAK_SOFT_GAP_MS = 180

#: 合并短字幕时的最大间隙（毫秒）
MERGE_GAP_MS = 400
#: 音频起始偏移小于此值（毫秒）不额外裁剪
AUDIO_OFFSET_SKIP_MS = 500

def get_device() -> str:
    return ASR_DEVICE


def set_device(device: str) -> None:
    """Keep the existing admin control endpoint, but reload Qwen on device change."""
    global ASR_DEVICE
    wanted = device.lower()
    ASR_DEVICE = "cuda:0" if wanted in {"cuda", "cuda:0"} else "cpu"
    unload_models()


def unload_models() -> None:
    global _recognizer, _aligner
    # 等待进行中的识别/对齐会话结束，避免在会话中途清空模型指针
    with _session_lock:
        with _model_lock:
            _recognizer = None
            _aligner = None
        gc.collect()
        try:
            import torch
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except ImportError:
            pass


def extract_audio(video_path: str | Path, output_path: str | Path | None = None) -> Path:
    """Extract a lossless, ASR-ready waveform without changing its timeline."""
    if output_path is None:
        handle = tempfile.NamedTemporaryFile(delete=False, suffix=".wav", dir=TEMP_DIR)
        handle.close()
        output_path = handle.name
    output = Path(output_path)
    command = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(video_path),
        "-vn", "-ac", "1", "-ar", "16000", "-acodec", "pcm_s16le", str(output),
    ]
    completed = subprocess.run(command, capture_output=True, check=False)
    if completed.returncode:
        output.unlink(missing_ok=True)
        raise RuntimeError(f"FFmpeg 音频提取失败: {completed.stderr.decode('utf-8', 'replace')[:500]}")
    return output


def _dtype():
    import torch
    if ASR_DEVICE.startswith("cuda"):
        return torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
    # Float16 CPU matmul is not implemented on all Windows builds.  The
    # explicit float32 fallback is slower but keeps low-VRAM machines usable.
    return torch.float32


def _load_recognizer():
    global _recognizer
    if _recognizer is None:
        with _model_lock:
            if _recognizer is None:
                from qwen_asr import Qwen3ASRModel
                _recognizer = Qwen3ASRModel.from_pretrained(
                    ASR_MODEL_ID,
                    dtype=_dtype(),
                    device_map=ASR_DEVICE,
                    max_inference_batch_size=1,
                )
    return _recognizer


def _speech_windows(audio_path: str | Path) -> list[tuple[int, int]]:
    """Return VAD windows, merged only across natural short pauses."""
    if not VAD_MODEL_DIR.exists():
        return []
    global _vad
    if _vad is None:
        from funasr import AutoModel
        _vad = AutoModel(model=str(VAD_MODEL_DIR), device="cpu", disable_update=True)
    result = _vad.generate(input=str(audio_path))
    raw = result[0].get("value", []) if result else []
    windows: list[list[int]] = []
    for start, end in raw:
        if end - start < VAD_MIN_WINDOW_MS:
            continue
        start, end = max(0, int(start) - VAD_PAD_MS), int(end) + VAD_PAD_MS
        if windows and start - windows[-1][1] < VAD_MERGE_GAP_MS and end - windows[-1][0] < VAD_MAX_WINDOW_MS:
            windows[-1][1] = end
        else:
            windows.append([start, end])
    return [tuple(item) for item in windows]


def _clip_audio(audio_path: str | Path, start_ms: int, end_ms: int) -> Path:
    handle = tempfile.NamedTemporaryFile(delete=False, suffix=".wav", dir=TEMP_DIR)
    handle.close()
    target = Path(handle.name)
    # `-to` combined with input seeking is interpreted differently by ffmpeg
    # versions. `-t` is unambiguous: every VAD clip must be end - start long.
    duration_ms = max(1, end_ms - start_ms)
    command = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{start_ms / 1000:.3f}", "-t", f"{duration_ms / 1000:.3f}", "-i", str(audio_path), "-ac", "1", "-ar", "16000", "-acodec", "pcm_s16le", str(target)]
    if subprocess.run(command, capture_output=True, check=False).returncode:
        target.unlink(missing_ok=True)
        raise RuntimeError("无法切分 VAD 音频片段")
    return target


def _load_aligner():
    global _aligner
    if _aligner is None:
        with _model_lock:
            if _aligner is None:
                from qwen_asr import Qwen3ForcedAligner
                _aligner = Qwen3ForcedAligner.from_pretrained(
                    ALIGNER_MODEL_ID, dtype=_dtype(), device_map=ASR_DEVICE,
                )
    return _aligner


def _as_dict(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if hasattr(value, "model_dump"):
        return value.model_dump()
    if hasattr(value, "__dict__"):
        return dict(value.__dict__)
    return {"text": str(value)}


def recognize(audio_path: str | Path, progress_callback: Callable[[float, str], None] | None = None, *, language: str = DEFAULT_ASR_LANGUAGE) -> Recognition:
    """Run the high-quality ASR model only; it never supplies final timestamps.

    The whole recognition session holds ``_session_lock``: concurrent jobs
    must not clear each other's global model pointers and load duplicate
    model instances into the 8GB card.
    """
    with _session_lock:
        return _recognize_locked(audio_path, progress_callback, language)


def _recognize_locked(audio_path: str | Path, progress_callback: Callable[[float, str], None] | None, language: str) -> Recognition:
    # Consecutive jobs alternate ASR and forced alignment. Keeping the prior
    # aligner resident while loading ASR exceeds the available 8GB VRAM.
    release_aligner()
    if progress_callback:
        progress_callback(0.05, "正在加载 Qwen3-ASR 模型")
    model = _load_recognizer()
    if progress_callback:
        progress_callback(0.15, "正在识别语音")
    windows = _speech_windows(audio_path)
    if not windows:
        windows = [(0, 0)]
    chunks: list[dict[str, Any]] = []
    for index, (start_ms, end_ms) in enumerate(windows):
        clip = _clip_audio(audio_path, start_ms, end_ms) if end_ms else Path(audio_path)
        try:
            result = model.transcribe(audio=[str(clip)], language=[language], return_time_stamps=False)[0]
            raw = _as_dict(result)
            text = str(raw.get("text") or raw.get("transcript") or "").strip()
            if language != DEFAULT_ASR_LANGUAGE:
                text = " ".join(unicodedata.normalize("NFC", text).split())
            if text:
                chunks.append({"text": text, "start_ms": start_ms, "end_ms": end_ms or None, "language": raw.get("language")})
        finally:
            if end_ms:
                clip.unlink(missing_ok=True)
        if progress_callback:
            progress_callback(0.15 + 0.8 * (index + 1) / len(windows), f"正在识别语音片段 {index + 1}/{len(windows)}")
    text = "".join(item["text"] for item in chunks)
    if not text:
        raise RuntimeError("Qwen3-ASR 未识别到语音内容")
    if progress_callback:
        progress_callback(1.0, "语音识别完成")
    return Recognition(text=text, language=chunks[0].get("language") or language, raw=None, chunks=chunks)


def release_recognizer() -> None:
    global _recognizer
    with _session_lock:
        with _model_lock:
            _recognizer = None
        gc.collect()
        try:
            import torch
            if torch.cuda.is_available(): torch.cuda.empty_cache()
        except ImportError:
            pass


def release_aligner() -> None:
    """Release the forced aligner before loading ASR on an 8GB GPU."""
    global _aligner
    with _session_lock:
        with _model_lock:
            _aligner = None
        gc.collect()
        try:
            import torch
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except ImportError:
            pass


def _time_value(item: dict[str, Any], names: Iterable[str]) -> float | None:
    for name in names:
        value = item.get(name)
        if value is not None:
            return float(value)
    return None


def _timestamp_ms(value: float) -> int:
    # Qwen returns seconds in its public examples. Accept milliseconds too for
    # compatibility with future runtimes.
    return round(value * 1000) if abs(value) < 10000 else round(value)


def _leading_speech_offset_ms(audio_path: str | Path) -> int:
    """Find genuine leading silence before forcing an alignment.

    Long leading silence is a known failure mode for CTC-style alignment: it
    can spread the first sentence across the silence.  This lightweight energy
    gate only crops the prefix and does not alter any later timestamps.
    """
    global _vad
    # Use the already-local VAD checkpoint first. It detects dialogue even
    # when the opening contains music, where plain RMS gating is unreliable.
    try:
        if VAD_MODEL_DIR.exists():
            if _vad is None:
                from funasr import AutoModel
                _vad = AutoModel(model=str(VAD_MODEL_DIR), device="cpu", disable_update=True)
            result = _vad.generate(input=str(audio_path))
            windows = result[0].get("value", []) if result else []
            if windows:
                return max(0, int(windows[0][0]) - VAD_PAD_MS)
    except Exception:
        pass
    try:
        import numpy as np
        with wave.open(str(audio_path), "rb") as stream:
            if stream.getsampwidth() != 2 or stream.getnchannels() != 1:
                return 0
            rate = stream.getframerate()
            samples = np.frombuffer(stream.readframes(stream.getnframes()), dtype=np.int16).astype(np.float32)
        frame = max(1, rate * 30 // 1000)
        values = samples[:len(samples) // frame * frame].reshape(-1, frame)
        rms = np.sqrt(np.mean(values * values, axis=1))
        # -42dBFS is deliberately conservative: music/noise should not make a
        # silent prefix look like dialogue, but quiet speech still passes.
        threshold = max(200.0, float(np.percentile(rms, 15)) * 3.0)
        active = np.flatnonzero(rms >= threshold)
        if not len(active):
            return 0
        return int(active[0] * 30)
    except Exception:
        return 0


def _alignment_audio(audio_path: str | Path) -> tuple[Path, int, Path | None]:
    offset = _leading_speech_offset_ms(audio_path)
    if offset < AUDIO_OFFSET_SKIP_MS:
        return Path(audio_path), 0, None
    handle = tempfile.NamedTemporaryFile(delete=False, suffix=".wav", dir=TEMP_DIR)
    handle.close()
    trimmed = Path(handle.name)
    command = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{offset / 1000:.3f}", "-i", str(audio_path), "-acodec", "pcm_s16le", "-ar", "16000", "-ac", "1", str(trimmed)]
    if subprocess.run(command, capture_output=True, check=False).returncode:
        trimmed.unlink(missing_ok=True)
        return Path(audio_path), 0, None
    return trimmed, offset, trimmed


def _has_alignment_timing(char: str, language: str) -> bool:
    if language == DEFAULT_ASR_LANGUAGE:
        return not char.isspace() and char not in _PUNCT
    # Match the forced aligner's retained glyphs, including straight apostrophes.
    return char == "'" or unicodedata.category(char)[0] in "LN"


def _flatten_alignment(result: Any, expected_text: str, language: str = DEFAULT_ASR_LANGUAGE) -> list[dict[str, Any]]:
    raw = _as_dict(result)
    values = raw.get("time_stamps") or raw.get("timestamps") or raw.get("words") or raw.get("items") or []
    if isinstance(values, dict):
        values = values.get("items", [])
    chars: list[dict[str, Any]] = []
    for value in values:
        item = _as_dict(value)
        text = str(item.get("text") or item.get("word") or item.get("token") or "")
        start, end = _time_value(item, ("start", "start_time", "start_time_s")), _time_value(item, ("end", "end_time", "end_time_s"))
        if start is None or end is None or not text:
            continue
        visible = [ch for ch in text if not ch.isspace()]
        if not visible:
            continue
        duration = max(1, _timestamp_ms(end) - _timestamp_ms(start))
        for index, char in enumerate(visible):
            chars.append({"char": char, "start_ms": _timestamp_ms(start) + duration * index // len(visible), "end_ms": _timestamp_ms(start) + duration * (index + 1) // len(visible), "score": item.get("score")})
            if language != DEFAULT_ASR_LANGUAGE:
                chars[-1]["word_start"] = index == 0
    # The forced aligner deliberately omits punctuation. Verify all spoken
    # characters, then restore punctuation at adjacent exact boundaries for
    # subtitle layout (punctuation itself has no acoustic duration).
    spoken = [ch for ch in expected_text if _has_alignment_timing(ch, language)]
    if len(chars) != len(spoken) or "".join(item["char"] for item in chars) != "".join(spoken):
        raise RuntimeError("强制对齐返回的字符序列与最终文本不一致，已拒绝生成不可信时间戳")
    restored: list[dict[str, Any]] = []
    cursor = 0
    for char in expected_text:
        if char.isspace() and language == DEFAULT_ASR_LANGUAGE:
            continue
        if not _has_alignment_timing(char, language):
            boundary = restored[-1]["end_ms"] if restored else (chars[0]["start_ms"] if chars else 0)
            restored.append({"char": char, "start_ms": boundary, "end_ms": boundary, "score": None})
        else:
            restored.append(chars[cursor])
            cursor += 1
    return restored


def _repair_alignment_tail(chars: list[dict[str, Any]], language: str = DEFAULT_ASR_LANGUAGE) -> list[dict[str, Any]]:
    """Prevent CTC end-of-clip silence from becoming a subtitle duration.

    The aligner can occasionally attach all trailing non-speech audio to the
    final character of a long VAD window. Preserve normal timings, but cap that
    clearly non-linguistic character hold at 600ms.
    """
    spoken_indexes = [index for index, item in enumerate(chars) if _has_alignment_timing(item["char"], language)]
    for index in spoken_indexes:
        item = chars[index]
        if item["end_ms"] - item["start_ms"] > ALIGN_MAX_CHAR_MS:
            item["end_ms"] = item["start_ms"] + ALIGN_MAX_CHAR_MS
    if len(spoken_indexes) >= 2:
        previous, final = spoken_indexes[-2:]
        gap = chars[final]["start_ms"] - chars[previous]["end_ms"]
        # CTC can place one final glyph at the end of a long silent tail with
        # a near-zero duration. Keep that isolated glyph adjacent to its word.
        if gap > ALIGN_GAP_REANCHOR_MS and chars[final]["end_ms"] - chars[final]["start_ms"] <= 10:
            chars[final]["start_ms"] = chars[previous]["end_ms"] + ALIGN_FALLBACK_CHAR_MS
            chars[final]["end_ms"] = chars[final]["start_ms"] + ALIGN_FALLBACK_CHAR_MS
    for index in range(1, len(chars)):
        if not _has_alignment_timing(chars[index]["char"], language):
            chars[index]["start_ms"] = chars[index - 1]["end_ms"]
            chars[index]["end_ms"] = chars[index - 1]["end_ms"]
            continue
        chars[index]["start_ms"] = max(chars[index]["start_ms"], chars[index - 1]["end_ms"])
        chars[index]["end_ms"] = max(chars[index]["end_ms"], chars[index]["start_ms"])
    return chars


def _rewrite_anchors(anchors: list[dict[str, Any]], final_text: str) -> list[dict[str, Any]]:
    """Apply safe Agent text corrections to one VAD anchor at a time.

    Operations are applied right-to-left per anchor, so an insertion never
    invalidates the offsets of another correction in the same speech window.
    """
    original = "".join(str(item["text"]) for item in anchors)
    starts: list[int] = []
    cursor = 0
    for item in anchors:
        starts.append(cursor)
        cursor += len(str(item["text"]))

    changes: dict[int, list[tuple[int, int, str]]] = {}
    matcher = SequenceMatcher(None, original, final_text, autojunk=False)
    for tag, a0, a1, b0, b1 in matcher.get_opcodes():
        if tag == "equal":
            continue
        affected = [
            index for index, item in enumerate(anchors)
            if starts[index] < a1 and starts[index] + len(str(item["text"])) > a0
        ]
        # An insertion has an empty source range. At an anchor boundary, attach
        # it to the preceding spoken window; otherwise attach it to that window.
        if not affected and a0 == a1:
            affected = [
                index for index, item in enumerate(anchors)
                if starts[index] <= a0 <= starts[index] + len(str(item["text"]))
            ][-1:]
        if len(affected) != 1:
            raise RuntimeError("Agent 修改跨越多个语音片段，需人工复核，未生成不可信时间戳")
        index = affected[0]
        changes.setdefault(index, []).append((a0 - starts[index], a1 - starts[index], final_text[b0:b1]))

    rewritten = [dict(item) for item in anchors]
    for index, operations in changes.items():
        value = str(rewritten[index]["text"])
        for local_start, local_end, replacement in sorted(operations, reverse=True):
            value = value[:local_start] + replacement + value[local_end:]
        if not value:
            raise RuntimeError("Agent 删除了整段语音，需人工复核")
        rewritten[index]["text"] = value
    if "".join(str(item["text"]) for item in rewritten) != final_text:
        raise RuntimeError("Agent 文本修改无法安全映射到语音片段，未生成不可信时间戳")
    return rewritten


def align(audio_path: str | Path, text: str, progress_callback: Callable[[float, str], None] | None = None, anchors: list[dict[str, Any]] | None = None, *, language: str = DEFAULT_ASR_LANGUAGE) -> list[dict[str, Any]]:
    """Forced-align final text and return one timestamp record per visible char.

    The whole alignment session holds ``_session_lock``: concurrent jobs
    must not clear each other's global model pointers and load duplicate
    model instances into the 8GB card.
    """
    with _session_lock:
        return _align_locked(audio_path, text, progress_callback, anchors, language)


def _align_locked(audio_path: str | Path, text: str, progress_callback: Callable[[float, str], None] | None, anchors: list[dict[str, Any]] | None, language: str) -> list[dict[str, Any]]:
    release_recognizer()  # 8GB VRAM: ASR and aligner must not coexist.
    if progress_callback:
        progress_callback(0.05, "正在加载 Qwen3 强制对齐模型")
    if anchors:
        # Do not silently align a rewritten whole file: on an 8GB card each VAD
        # window is aligned separately, preserving reliable local boundaries.
        anchors = _rewrite_anchors(anchors, text)
    if anchors and "".join(item["text"] for item in anchors) == text:
        all_chars = []
        for index, anchor in enumerate(anchors):
            # end_ms 为 None/0 表示整段音频锚点（VAD 无语音窗口时的回退），
            # 直接对齐完整音频，而不是交给 _clip_audio 触发 TypeError
            if anchor.get("end_ms"):
                clip = _clip_audio(audio_path, anchor["start_ms"], anchor["end_ms"])
                needs_cleanup = True
            else:
                clip = Path(audio_path)
                needs_cleanup = False
            try:
                result = _load_aligner().align(audio=str(clip), text=anchor["text"], language=language)[0]
                chars = _repair_alignment_tail(_flatten_alignment(result, anchor["text"], language), language)
                for char in chars:
                    char["start_ms"] += anchor["start_ms"]; char["end_ms"] += anchor["start_ms"]
                if all_chars and chars and language not in {DEFAULT_ASR_LANGUAGE, "Cantonese", "Japanese"}:
                    boundary = all_chars[-1]["end_ms"]
                    all_chars.append({"char": " ", "start_ms": boundary, "end_ms": boundary, "score": None})
                all_chars.extend(chars)
            finally:
                if needs_cleanup:
                    clip.unlink(missing_ok=True)
            if progress_callback: progress_callback((index + 1) / len(anchors), "正在对齐语音片段")
        return all_chars
    source, offset_ms, temporary = _alignment_audio(audio_path)
    try:
        result = _load_aligner().align(audio=str(source), text=text, language=language)
        if isinstance(result, (list, tuple)):
            result = result[0]
        chars = _repair_alignment_tail(_flatten_alignment(result, text, language), language)
        if offset_ms:
            for char in chars:
                char["start_ms"] += offset_ms
                char["end_ms"] += offset_ms
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)
    if progress_callback:
        progress_callback(1.0, "字符级时间戳对齐完成")
    return chars


_PUNCT = set("，。！？；：、,.!?;:")
_LEADING_PARTICLES = set("的了吗呢吧嘛啊呀哦呃而且但却就都也还")

# Lightweight, deterministic phrase knowledge for subtitle line breaks.  This
# intentionally covers high-frequency drama dialogue patterns rather than
# pretending to be a full Chinese tokenizer.
_SEMANTIC_PHRASES = (
    "前途不可限量", "不可限量", "前途无量", "前途", "以后", "贵公子", "两位", "各位",
    "图书馆", "房地产", "董事长", "校长", "书记", "领导", "先生", "女士",
    "孩子们", "学生们", "时间差不多", "开始吧", "没关系", "怎么样",
    "为什么", "怎么了", "什么事", "对不起", "谢谢你", "辛苦了",
)

# A small deterministic floor for ordinary words that must not depend on the
# optional tokenizer being present or on its model choosing the same cut as us.
# These are deliberately short, high-frequency dialogue words rather than an
# attempt to turn the subtitle planner into a full Chinese dictionary. Agent
# extracted domain terms and jieba still provide the broad lexical coverage.
_COMMON_CJK_COMPOUNDS = (
    "办法", "法子", "时候", "东西", "事情", "问题", "地方", "情况", "关系",
    "方法", "方式", "原因", "结果", "部分", "可能", "应该", "已经", "现在",
    "然后", "因为", "所以", "但是", "如果", "只是", "还是", "真的", "当然",
    "可以", "不会", "不能", "没有", "知道", "觉得", "看到", "听到", "找到",
    "发生", "需要", "准备", "开始", "继续", "怎么", "什么", "哪里", "他们",
    "我们", "你们", "自己", "大家", "这个", "那个", "这些", "那些", "别的",
    "一样", "一起", "一点", "一下", "前面", "后面", "里面", "外面", "之前",
    "之后", "关键", "部位",
)


class SubtitleLayoutError(RuntimeError):
    """The transcript cannot be laid out without violating hard constraints."""


def _effective_length(text: str) -> int:
    return sum(1 for char in text if char not in _PUNCT and not char.isspace())


def _normalise_protected_terms(terms: Iterable[str] | None) -> tuple[str, ...]:
    """Return exact terms; the planner must surface constraint conflicts."""
    unique: set[str] = set()
    for raw in tuple(terms or ()) + _SEMANTIC_PHRASES + _COMMON_CJK_COMPOUNDS:
        term = "".join(char for char in str(raw).strip() if not char.isspace())
        if len(term) >= 2 and _effective_length(term) <= 9:
            unique.add(term)
    return tuple(sorted(unique, key=lambda item: (-len(item), item)))


def _protected_spans(
    text: str,
    *,
    protected_terms: Iterable[str] | None,
    boundary_analysis: BoundaryAnalysis | None = None,
) -> tuple[list[tuple[int, int, str]], set[int]]:
    """Build immutable word spans and all lexical boundary candidates.

    Explicit/Agent terms take precedence. Jieba supplies ordinary Chinese word
    boundaries, so unseen common nouns are not reduced to single characters.
    A boundary may equal a span edge but may never fall inside the span.
    """
    spans: set[tuple[int, int, str]] = set()
    lexical_boundaries: set[int] = set()
    terms = _normalise_protected_terms(protected_terms)
    for term in terms:
        start = text.find(term)
        while start >= 0:
            end = start + len(term)
            spans.add((start, end, term))
            lexical_boundaries.update((start, end))
            start = text.find(term, start + 1)

    if boundary_analysis is not None:
        if boundary_analysis.text != text:
            raise SubtitleLayoutError("断词模型文本与强制对齐文本不一致")
        lexical_boundaries.update(boundary_analysis.lexical_boundaries)
        for span in boundary_analysis.spans:
            if span.hard:
                spans.add((span.start, span.end, span.text))
    else:
        try:
            import jieba

            # Standalone callers retain the deterministic legacy path. The
            # production service supplies a HanLP analysis (or its explicit
            # jieba degraded result) so the model is never loaded implicitly.
            for token, start, end in jieba.tokenize(text, mode="default", HMM=True):
                clean = token.strip()
                if clean:
                    lexical_boundaries.update((start, end))
                if len(clean) >= 2 and _effective_length(clean) <= 9:
                    spans.add((start, end, clean))
        except Exception:
            # Explicit terms and acoustic/script boundaries still provide a
            # safe degraded path.
            pass

    return sorted(spans, key=lambda item: (item[0], item[1], item[2])), lexical_boundaries


def _boundary_inside_span(position: int, spans: Iterable[tuple[int, int, str]]) -> bool:
    return any(start < position < end for start, end, _term in spans)


def _boundary_reason(
    position: int,
    *,
    text: str,
    hard_pauses: set[int],
    soft_pauses: set[int],
    preferred_breaks: set[int],
    lexical_boundaries: set[int],
) -> str:
    if position >= len(text):
        return "end"
    if position in hard_pauses:
        return "hard_pause"
    if position in preferred_breaks:
        return "script"
    if text[position - 1] in _PUNCT:
        return "punctuation"
    if position in soft_pauses:
        return "pause"
    if position in lexical_boundaries:
        return "word"
    return "fallback"


def _validate_layout(
    chars: list[dict[str, Any]],
    segments: list[dict[str, Any]],
    *,
    max_chars: int,
    protected_spans: list[tuple[int, int, str]],
    language: str = DEFAULT_ASR_LANGUAGE,
) -> None:
    """Enforce the contracts that the old character splitter could violate."""
    expected_text = "".join(str(item["char"]) for item in chars)
    actual_text = "".join(str(item["text"]) for item in segments)
    if actual_text != expected_text:
        raise SubtitleLayoutError("字幕编排丢失或重复了识别文本")

    cursor = 0
    for index, segment in enumerate(segments, 1):
        start = int(segment["char_start"])
        end = int(segment["char_end"])
        text = str(segment["text"])
        if start != cursor or end <= start:
            raise SubtitleLayoutError(f"第 {index} 条字幕的字符范围不连续")
        visible = _effective_length(text) if language == DEFAULT_ASR_LANGUAGE else sum(char.isalnum() for char in text)
        if visible > max_chars:
            raise SubtitleLayoutError(f"第 {index} 条字幕超过 {max_chars} 字硬上限")
        if language == DEFAULT_ASR_LANGUAGE and text and text[0] in _PUNCT:
            raise SubtitleLayoutError(f"第 {index} 条字幕以标点开头")
        if end < len(chars) and _boundary_inside_span(end, protected_spans):
            term = next(term for left, right, term in protected_spans if left < end < right)
            raise SubtitleLayoutError(f"第 {index} 条字幕拆分了词语「{term}」")
        if int(segment["start_ms"]) != int(chars[start]["start_ms"]):
            raise SubtitleLayoutError(f"第 {index} 条字幕起始时间戳不匹配")
        if int(segment["end_ms"]) != int(chars[end - 1]["end_ms"]):
            raise SubtitleLayoutError(f"第 {index} 条字幕结束时间戳不匹配")
        cursor = end
    if cursor != len(chars):
        raise SubtitleLayoutError("字幕编排未覆盖全部识别文本")


def _semantic_break(chars: list[dict[str, Any]], start: int, target: int, limit: int) -> int:
    """Choose a nearby word-group boundary, falling back to the target."""
    text = "".join(str(item["char"]) for item in chars)
    lower = max(start + 2, target - 3)
    upper = min(limit, len(chars) - 1, target + 3)
    if lower > upper:
        return target
    best, best_score = target, -0.75 * abs(target - target)
    for index in range(lower, upper + 1):
        score = -0.75 * abs(index - target)
        for phrase in _SEMANTIC_PHRASES:
            phrase_start = text.find(phrase, max(0, start - len(phrase)), min(len(text), limit + len(phrase)))
            while phrase_start >= 0:
                phrase_end = phrase_start + len(phrase)
                if phrase_start < index < phrase_end:
                    score -= 8.0  # never split a known word group
                elif index == phrase_end:
                    score += 2.5
                phrase_start = text.find(phrase, phrase_start + 1, min(len(text), limit + len(phrase)))
        if chars[index - 1]["char"] in _PUNCT:
            score += 5.0
        # When phrase-boundary candidates are equally good, retain the later
        # one.  This keeps a title with its immediately following time or
        # manner phrase ("贵公子以后") instead of producing a clipped address
        # ("贵公子｜以后…").
        if score >= best_score:
            best, best_score = index, score
    return best


def _aligned_word_spans(
    chars: list[dict[str, Any]], text: str, max_chars: int, language: str,
) -> tuple[list[tuple[int, int, str]], set[int]]:
    if language in {"Japanese", "Cantonese"}:
        starts = [index for index, item in enumerate(chars) if item.get("word_start")]
        ranges = zip(starts, starts[1:] + [len(chars)])
    else:
        ranges = (match.span() for match in re.finditer(r"\S+", text))
    spans = []
    boundaries = set()
    for start, end in ranges:
        boundaries.update((start, end))
        word = text[start:end]
        if 1 < sum(char.isalnum() for char in word) <= max_chars:
            spans.append((start, end, word))
    return spans, boundaries


def layout_subtitles(
    chars: list[dict[str, Any]],
    max_chars: int = 9,
    max_cps: float = 8.0,
    *,
    protected_terms: Iterable[str] | None = None,
    preferred_breaks: set[int] | None = None,
    boundary_analysis: BoundaryAnalysis | None = None,
    language: str = DEFAULT_ASR_LANGUAGE,
) -> list[dict[str, Any]]:
    """Plan the complete subtitle layout under word and length constraints.

    The previous greedy algorithm filled roughly nine raw characters at a
    time. Once it made an early choice, a later noun could only be split. This
    planner considers every legal word boundary across the whole transcript
    and then validates the winning path before it may become SRT output.
    """
    if not chars:
        return []
    max_chars = max(2, min(int(max_chars), 30))
    text = "".join(str(item["char"]) for item in chars)
    preferred_breaks = set(preferred_breaks or ())
    chinese_layout = language == DEFAULT_ASR_LANGUAGE
    if chinese_layout:
        protected_spans, lexical_boundaries = _protected_spans(
            text,
            protected_terms=protected_terms,
            boundary_analysis=boundary_analysis,
        )
    else:
        protected_spans, lexical_boundaries = _aligned_word_spans(chars, text, max_chars, language)

    prefix = [0]
    for char in text:
        visible = (char not in _PUNCT and not char.isspace()) if chinese_layout else char.isalnum()
        prefix.append(prefix[-1] + int(visible))

    hard_pauses: set[int] = set()
    soft_pauses: set[int] = set()
    for position in range(1, len(chars)):
        gap = int(chars[position]["start_ms"]) - int(chars[position - 1]["end_ms"])
        if gap >= BREAK_GAP_MS:
            hard_pauses.add(position)
        elif gap >= BREAK_SOFT_GAP_MS:
            soft_pauses.add(position)

    def boundary_score(position: int) -> float:
        if position >= len(chars):
            return 3.0
        score = -4.0
        if position in lexical_boundaries:
            score = 2.0
        if position in soft_pauses:
            score += 7.0
        if text[position - 1] in _PUNCT:
            score += 14.0
        if position in preferred_breaks:
            score += 18.0
        if position in hard_pauses:
            score += 24.0
        return score

    count = len(chars)
    scores = [float("-inf")] * (count + 1)
    previous: list[int | None] = [None] * (count + 1)
    scores[0] = 0.0

    for start in range(count):
        if scores[start] == float("-inf"):
            continue
        for end in range(start + 1, count + 1):
            visible = prefix[end] - prefix[start]
            if visible > max_chars:
                break
            if visible == 0:
                continue
            if end < count and (text[end] in _PUNCT or (not chinese_layout and text[end].isspace())):
                continue
            if end < count and _boundary_inside_span(end, protected_spans):
                continue

            duration_ms = max(1, int(chars[end - 1]["end_ms"]) - int(chars[start]["start_ms"]))
            cps = visible / (duration_ms / 1000)
            score = scores[start] + boundary_score(end)
            score -= 0.18 * (max_chars - visible) ** 2
            if visible == 1:
                score -= 12.0
            elif visible == 2:
                score -= 3.0
            if chinese_layout and start and text[start] in _LEADING_PARTICLES:
                score -= 8.0
            if cps > max_cps:
                score -= (cps - max_cps) * 1.5
            # A subtitle spanning an acoustic scene break is almost always
            # worse than taking the break, even when the resulting lines are
            # less balanced.
            score -= 30.0 * sum(1 for point in hard_pauses if start < point < end)

            if score > scores[end]:
                scores[end] = score
                previous[end] = start

    if previous[count] is None:
        blocking = sorted({term for left, right, term in protected_spans if right - left > max_chars})
        detail = f": {', '.join(blocking[:5])}" if blocking else ""
        raise SubtitleLayoutError(f"无法在 {max_chars} 字上限内找到不拆词的字幕方案{detail}")

    boundaries: list[tuple[int, int]] = []
    end = count
    while end:
        start = previous[end]
        if start is None:
            raise SubtitleLayoutError("字幕规划路径不完整")
        boundaries.append((start, end))
        end = start
    boundaries.reverse()

    segments: list[dict[str, Any]] = []
    for start, end in boundaries:
        batch = chars[start:end]
        segments.append({
            "text": "".join(str(item["char"]) for item in batch),
            "start_ms": int(batch[0]["start_ms"]),
            "end_ms": int(batch[-1]["end_ms"]),
            "char_start": start,
            "char_end": end,
            "boundary_reason": _boundary_reason(
                end,
                text=text,
                hard_pauses=hard_pauses,
                soft_pauses=soft_pauses,
                preferred_breaks=preferred_breaks,
                lexical_boundaries=lexical_boundaries,
            ),
        })

    _validate_layout(chars, segments, max_chars=max_chars, protected_spans=protected_spans, language=language)
    return segments


def _visible_char_count(chars: list[dict[str, Any]], start: int, end: int) -> int:
    return sum(1 for item in chars[start:end] if item["char"] not in _PUNCT and not item["char"].isspace())


def merge_short_subtitle_segments(
    chars: list[dict[str, Any]],
    segments: list[dict[str, Any]],
    *,
    max_chars: int = 9,
    merge_gap_ms: int = 400,
    preferred_breaks: set[int] | None = None,
) -> list[dict[str, Any]]:
    """Repair a one-character layout residue by merging then re-splitting it.

    Character-level alignment can legitimately place the final glyph of a
    10--15 character utterance after a 9-character subtitle.  Showing that
    glyph alone is worse than rebalancing the complete utterance into two
    readable subtitles.  Do not touch isolated one-character utterances: a
    visible pause means they are probably intentional speech.
    """
    if not segments:
        return []
    max_chars = max(2, min(int(max_chars), 30))
    preferred_breaks = preferred_breaks or set()
    output = [dict(segment) for segment in segments]
    index = 0
    while index < len(output):
        current = output[index]
        start, end = int(current["char_start"]), int(current["char_end"])
        if _visible_char_count(chars, start, end) != 1:
            index += 1
            continue

        merge_index: int | None = None
        if index and int(current["start_ms"]) - int(output[index - 1]["end_ms"]) <= merge_gap_ms:
            merge_index = index - 1
        elif index + 1 < len(output) and int(output[index + 1]["start_ms"]) - int(current["end_ms"]) <= merge_gap_ms:
            merge_index = index + 1
        if merge_index is None:
            index += 1
            continue

        first, second = sorted((index, merge_index))
        merged_start, merged_end = int(output[first]["char_start"]), int(output[second]["char_end"])
        merged_length = _visible_char_count(chars, merged_start, merged_end)
        if merged_length <= max_chars:
            boundaries = [merged_end]
        elif merged_length <= max_chars * 2:
            target = merged_start + (merged_end - merged_start + 1) // 2
            script_candidates = [
                point for point in preferred_breaks
                if merged_start + 2 <= point <= merged_end - 2
            ]
            if script_candidates:
                # A script comma/full stop is a stronger grammatical cue than
                # a generic word list. Choose the closest such cue to a
                # balanced two-line layout.
                boundary = min(script_candidates, key=lambda point: abs(point - target))
            else:
                boundary = _semantic_break(chars, merged_start, target, merged_end - 1)
            boundary = max(merged_start + 2, min(boundary, merged_end - 2))
            boundaries = [boundary, merged_end]
        else:
            index += 1
            continue

        replacement: list[dict[str, Any]] = []
        cursor = merged_start
        for boundary in boundaries:
            batch = chars[cursor:boundary]
            replacement.append({
                "text": "".join(item["char"] for item in batch),
                "start_ms": batch[0]["start_ms"],
                "end_ms": batch[-1]["end_ms"],
                "char_start": cursor,
                "char_end": boundary,
            })
            cursor = boundary
        output[first:second + 1] = replacement
        index = max(0, first - 1)
    return output


def sanitize_subtitle_segments(segments: list[dict[str, Any]], *, language: str = DEFAULT_ASR_LANGUAGE) -> list[dict[str, Any]]:
    """Create the display-safe segment list used by the final subtitle output."""
    cleaned = clean_subtitle_text if language == DEFAULT_ASR_LANGUAGE else strip_subtitle_markup
    sanitized: list[dict[str, Any]] = []
    for segment in segments:
        text = cleaned(str(segment.get("text") or ""))
        if not text:
            continue
        sanitized.append({**segment, "text": text})
    return sanitized


def segments_to_srt(segments: list[dict[str, Any]], *, language: str = DEFAULT_ASR_LANGUAGE) -> str:
    safe_segments = sanitize_subtitle_segments(segments, language=language)
    return "\n\n".join(
        f"{index}\n{_srt_time(item['start_ms'])} --> {_srt_time(item['end_ms'])}\n{item['text']}"
        for index, item in enumerate(safe_segments, 1)
    ) + ("\n" if safe_segments else "")


def _srt_time(value: int) -> str:
    hours, remainder = divmod(max(0, int(value)), 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    seconds, milliseconds = divmod(remainder, 1_000)
    return f"{hours:02}:{minutes:02}:{seconds:02},{milliseconds:03}"
