from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
import shutil
import statistics
import subprocess
import sys

import numpy as np
import soundfile as sf

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from qc.asr import extract_audio
from qc.subtitle import parse_srt, strip_subtitle_markup


PUNCT = set(" \t\r\n，。！？、；：,.!?“”‘’\"'（）()【】[]《》<>-—_")


@dataclass(frozen=True)
class EvalRow:
    episode: str
    ref_index: int
    ref_text: str
    gen_text: str
    match_ratio: float
    ref_start_ms: int
    ref_end_ms: int
    original_start_ms: int
    original_end_ms: int
    raw_start_ms: int
    raw_end_ms: int
    vocal_start_ms: int
    vocal_end_ms: int
    original_start_delta_ms: int
    raw_start_delta_ms: int
    vocal_start_delta_ms: int
    original_end_delta_ms: int
    raw_end_delta_ms: int
    vocal_end_delta_ms: int
    raw_start_shift_ms: int
    vocal_start_shift_ms: int


def normalize_text(text: str) -> str:
    clean = strip_subtitle_markup(text)
    return "".join(ch for ch in clean if ch not in PUNCT)


def char_spans(items: list[dict]) -> tuple[str, list[tuple[int, int]]]:
    chunks: list[str] = []
    spans: list[tuple[int, int]] = []
    cursor = 0
    for item in items:
        text = normalize_text(str(item["text"]))
        chunks.append(text)
        spans.append((cursor, cursor + len(text)))
        cursor += len(text)
    return "".join(chunks), spans


def build_char_mapping(ref_text: str, gen_text: str) -> dict[int, int]:
    mapping: dict[int, int] = {}
    matcher = SequenceMatcher(None, ref_text, gen_text, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for offset in range(i2 - i1):
                mapping[i1 + offset] = j1 + offset
        elif tag == "replace":
            length = min(i2 - i1, j2 - j1)
            for offset in range(length):
                mapping[i1 + offset] = j1 + offset
    return mapping


def segment_range_for_chars(
    mapped_positions: list[int],
    segments: list[dict],
    spans: list[tuple[int, int]],
) -> tuple[int, int, str] | None:
    if not mapped_positions:
        return None
    mapped_start = min(mapped_positions)
    mapped_end = max(mapped_positions) + 1
    indexes = [
        idx
        for idx, (start, end) in enumerate(spans)
        if start < mapped_end and end > mapped_start
    ]
    if not indexes:
        return None
    selected = [segments[idx] for idx in indexes]
    return (
        int(selected[0]["start_ms"]),
        int(selected[-1]["end_ms"]),
        "".join(str(seg.get("text", "")) for seg in selected),
    )


def enhance_vocals(input_wav: Path, output_wav: Path) -> None:
    if output_wav.exists():
        return
    output_wav.parent.mkdir(parents=True, exist_ok=True)
    command = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(input_wav),
        "-af",
        "highpass=f=120,lowpass=f=4200,afftdn=nf=-28,acompressor=threshold=-18dB:ratio=3:attack=5:release=80",
        "-ac",
        "1",
        "-ar",
        "16000",
        str(output_wav),
    ]
    subprocess.run(command, check=True)


def load_audio(path: Path) -> tuple[np.ndarray, int]:
    audio, sr = sf.read(str(path), always_2d=False)
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    audio = audio.astype(np.float32)
    peak = float(np.max(np.abs(audio))) if audio.size else 0.0
    if peak > 0:
        audio = audio / peak
    return audio, int(sr)


def speech_intervals(path: Path) -> list[tuple[int, int]]:
    audio, sr = load_audio(path)
    if audio.size == 0:
        return []
    frame_ms = 20
    hop_ms = 10
    frame = max(1, int(sr * frame_ms / 1000))
    hop = max(1, int(sr * hop_ms / 1000))
    if len(audio) < frame:
        return []

    rms = []
    for start in range(0, len(audio) - frame + 1, hop):
        chunk = audio[start : start + frame]
        rms.append(float(np.sqrt(np.mean(chunk * chunk) + 1e-10)))
    energy = np.asarray(rms, dtype=np.float32)
    if energy.size == 0:
        return []

    kernel = np.ones(5, dtype=np.float32) / 5
    energy = np.convolve(energy, kernel, mode="same")
    noise = float(np.quantile(energy, 0.20))
    high = float(np.quantile(energy, 0.92))
    threshold = max(noise + (high - noise) * 0.22, noise * 2.2, 0.008)
    mask = energy > threshold

    intervals: list[tuple[int, int]] = []
    start_idx: int | None = None
    for idx, active in enumerate(mask):
        if active and start_idx is None:
            start_idx = idx
        elif not active and start_idx is not None:
            intervals.append((start_idx * hop_ms, idx * hop_ms + frame_ms))
            start_idx = None
    if start_idx is not None:
        intervals.append((start_idx * hop_ms, len(mask) * hop_ms + frame_ms))

    merged: list[tuple[int, int]] = []
    for start, end in intervals:
        if end - start < 70:
            continue
        if merged and start - merged[-1][1] <= 130:
            merged[-1] = (merged[-1][0], end)
        else:
            merged.append((start, end))
    return merged


def align_segments(segments: list[dict], intervals: list[tuple[int, int]]) -> list[dict]:
    aligned: list[dict] = []
    for seg in segments:
        original_start = int(seg["start_ms"])
        original_end = int(seg["end_ms"])
        start_min = max(0, original_start - 1000)
        start_max = original_start + 300
        end_min = max(0, original_end - 300)
        end_max = original_end + 800

        candidates = [
            (start, end)
            for start, end in intervals
            if end >= original_start and start <= original_start + 80
        ]
        connected_candidates = [
            item for item in candidates
            if original_start - 600 <= item[0] <= original_start - 60
        ]
        if connected_candidates:
            interval = min(connected_candidates, key=lambda item: abs(item[0] - original_start))
            new_start = interval[0]
        else:
            new_start = original_start

        end_candidates = [
            (start, end)
            for start, end in intervals
            if start <= original_end <= end and original_end + 60 <= end <= original_end + 600
        ]
        if end_candidates:
            interval = min(end_candidates, key=lambda item: abs(item[1] - original_end))
            new_end = interval[1]
        else:
            new_end = original_end

        new_start = max(0, max(original_start - 600, min(new_start, original_start)))
        new_end = max(new_start + 250, max(original_end, min(new_end, original_end + 600)))
        aligned.append({**seg, "start_ms": int(new_start), "end_ms": int(new_end)})
    return aligned


def read_generated_segments(path: Path) -> list[dict]:
    return [
        {"text": entry.text, "start_ms": entry.start_ms, "end_ms": entry.end_ms}
        for entry in parse_srt(path.read_text(encoding="utf-8-sig", errors="ignore"))
    ]


def evaluate_episode(
    episode: str,
    ref_srt: Path,
    generated_srt: Path,
    raw_audio: Path,
    vocal_audio: Path,
) -> list[EvalRow]:
    original_segments = read_generated_segments(generated_srt)
    raw_segments = align_segments(original_segments, speech_intervals(raw_audio))
    vocal_segments = align_segments(original_segments, speech_intervals(vocal_audio))

    ref_items = [
        {"text": entry.text, "start_ms": entry.start_ms, "end_ms": entry.end_ms}
        for entry in parse_srt(ref_srt.read_text(encoding="utf-8-sig", errors="ignore"))
    ]
    ref_text, ref_spans = char_spans(ref_items)
    gen_text, gen_spans = char_spans(original_segments)
    mapping = build_char_mapping(ref_text, gen_text)

    rows: list[EvalRow] = []
    for entry, (ref_start_char, ref_end_char) in zip(ref_items, ref_spans, strict=True):
        mapped_positions = [mapping[pos] for pos in range(ref_start_char, ref_end_char) if pos in mapping]
        original_range = segment_range_for_chars(mapped_positions, original_segments, gen_spans)
        raw_range = segment_range_for_chars(mapped_positions, raw_segments, gen_spans)
        vocal_range = segment_range_for_chars(mapped_positions, vocal_segments, gen_spans)
        if original_range is None or raw_range is None or vocal_range is None:
            continue
        original_start, original_end, gen_segment_text = original_range
        raw_start, raw_end, _ = raw_range
        vocal_start, vocal_end, _ = vocal_range
        ref_start = int(entry["start_ms"])
        ref_end = int(entry["end_ms"])
        ref_len = max(1, ref_end_char - ref_start_char)
        rows.append(
            EvalRow(
                episode=episode,
                ref_index=len(rows) + 1,
                ref_text=normalize_text(str(entry["text"])),
                gen_text=normalize_text(gen_segment_text),
                match_ratio=round(len(mapped_positions) / ref_len, 3),
                ref_start_ms=ref_start,
                ref_end_ms=ref_end,
                original_start_ms=original_start,
                original_end_ms=original_end,
                raw_start_ms=raw_start,
                raw_end_ms=raw_end,
                vocal_start_ms=vocal_start,
                vocal_end_ms=vocal_end,
                original_start_delta_ms=original_start - ref_start,
                raw_start_delta_ms=raw_start - ref_start,
                vocal_start_delta_ms=vocal_start - ref_start,
                original_end_delta_ms=original_end - ref_end,
                raw_end_delta_ms=raw_end - ref_end,
                vocal_end_delta_ms=vocal_end - ref_end,
                raw_start_shift_ms=raw_start - original_start,
                vocal_start_shift_ms=vocal_start - original_start,
            )
        )
    return rows


def write_csv(path: Path, rows: list[EvalRow]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=list(EvalRow.__dataclass_fields__))
        writer.writeheader()
        for row in rows:
            writer.writerow(row.__dict__)


def stats(values: list[int]) -> dict[str, float]:
    if not values:
        return {}
    abs_values = sorted(abs(v) for v in values)
    return {
        "avg": round(statistics.mean(values), 1),
        "median": round(statistics.median(values), 1),
        "p75_abs": abs_values[int(len(abs_values) * 0.75)],
        "p90_abs": abs_values[int(len(abs_values) * 0.90)],
        "within_300ms": round(sum(abs(v) <= 300 for v in values) / len(values), 3),
        "within_500ms": round(sum(abs(v) <= 500 for v in values) / len(values), 3),
    }


def print_summary(rows: list[EvalRow], title: str) -> None:
    quality = [
        row for row in rows
        if row.match_ratio >= 0.8 and abs(row.original_start_delta_ms) <= 3000
    ]
    print(f"\n{title}")
    print(f"rows: {len(rows)}, quality rows: {len(quality)}")
    for prefix in ("original", "raw", "vocal"):
        print(f"{prefix}_start_delta_ms", stats([getattr(row, f"{prefix}_start_delta_ms") for row in quality]))
        print(f"{prefix}_end_delta_ms", stats([getattr(row, f"{prefix}_end_delta_ms") for row in quality]))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True)
    parser.add_argument("--generated-dir", default="output/asr_timestamp_eval")
    parser.add_argument("--output", default="output/vocal_wave_alignment_eval")
    parser.add_argument("--episodes", nargs="*", default=["62", "68", "70"])
    args = parser.parse_args()

    root = Path(args.root)
    generated_dir = Path(args.generated_dir)
    output_dir = Path(args.output)
    audio_dir = output_dir / "audio"
    vocal_dir = output_dir / "vocal_enhanced"
    output_dir.mkdir(parents=True, exist_ok=True)
    audio_dir.mkdir(parents=True, exist_ok=True)
    vocal_dir.mkdir(parents=True, exist_ok=True)

    all_rows: list[EvalRow] = []
    for episode in args.episodes:
        print(f"evaluating {episode}...")
        video_path = root / "4.纯净版" / f"{episode}.mp4"
        ref_srt = root / "5.SRT" / f"{episode}.srt"
        generated_srt = generated_dir / f"{episode}.generated.srt"
        raw_audio = generated_dir / f"{episode}.wav"
        if not raw_audio.exists():
            raw_audio = audio_dir / f"{episode}.wav"
            extract_audio(video_path, output_path=raw_audio)
        else:
            copied = audio_dir / f"{episode}.wav"
            if not copied.exists():
                shutil.copy2(raw_audio, copied)
            raw_audio = copied

        vocal_audio = vocal_dir / f"{episode}.vocal_enhanced.wav"
        enhance_vocals(raw_audio, vocal_audio)
        rows = evaluate_episode(episode, ref_srt, generated_srt, raw_audio, vocal_audio)
        all_rows.extend(rows)
        print(f"  matched rows: {len(rows)}")

    csv_path = output_dir / "vocal_wave_alignment_eval.csv"
    write_csv(csv_path, all_rows)
    print(f"\ncsv: {csv_path}")
    print_summary(all_rows, "A/B timestamp alignment")
    print("\nTop vocal changes:")
    for row in sorted(all_rows, key=lambda item: abs(item.vocal_start_shift_ms), reverse=True)[:10]:
        print(
            f"{row.episode}#{row.ref_index}: shift {row.vocal_start_shift_ms:+}ms, "
            f"orig {row.original_start_delta_ms:+}ms -> vocal {row.vocal_start_delta_ms:+}ms | {row.ref_text[:24]}"
        )


if __name__ == "__main__":
    main()
