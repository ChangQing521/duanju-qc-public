from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
import statistics
import sys

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from qc.asr import align, extract_audio, layout_subtitles, recognize, segments_to_srt
from qc.subtitle import parse_srt, strip_subtitle_markup


PUNCT = set(" \t\r\n，。！？、；：,.!?“”‘’\"'（）()【】[]《》<>-—_")


@dataclass(frozen=True)
class EvalRow:
    episode: str
    ref_index: int
    ref_text: str
    gen_text: str
    ref_start_ms: int
    ref_end_ms: int
    gen_start_ms: int
    gen_end_ms: int
    start_delta_ms: int
    end_delta_ms: int
    duration_delta_ms: int
    matched_chars: int


def normalize_text(text: str) -> str:
    clean = strip_subtitle_markup(text)
    return "".join(ch for ch in clean if ch not in PUNCT)


def char_spans(entries) -> tuple[str, list[tuple[int, int]]]:
    chunks = []
    spans = []
    cursor = 0
    for entry in entries:
        text = normalize_text(entry.text)
        chunks.append(text)
        spans.append((cursor, cursor + len(text)))
        cursor += len(text)
    return "".join(chunks), spans


def aligned_char_stream(chars: list[dict]) -> tuple[str, list[dict]]:
    """Keep the exact Qwen aligner bounds while discarding formatting marks."""
    visible = [item for item in chars if str(item.get("char", "")) not in PUNCT]
    return "".join(str(item["char"]) for item in visible), visible


def build_char_mapping(ref_text: str, gen_text: str) -> dict[int, int]:
    mapping: dict[int, int] = {}
    matcher = SequenceMatcher(None, ref_text, gen_text, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for offset in range(i2 - i1):
                mapping[i1 + offset] = j1 + offset
        # A substituted ASR character has no known acoustic correspondence to
        # the reference character. Excluding it prevents an ASR error from
        # masquerading as a timestamp error in the benchmark.
    return mapping


def evaluate_episode(video_path: Path, srt_path: Path, output_dir: Path, reuse_generated: bool = False) -> list[EvalRow]:
    episode = video_path.stem
    audio_path = output_dir / f"{episode}.wav"
    generated_srt_path = output_dir / f"{episode}.generated.srt"

    if not audio_path.exists():
        extract_audio(video_path, output_path=audio_path)

    aligned_chars_path = output_dir / f"{episode}.aligned_chars.json"
    if reuse_generated and aligned_chars_path.exists():
        import json
        aligned_chars = json.loads(aligned_chars_path.read_text(encoding="utf-8"))
    else:
        # Evaluation deliberately uses the same Qwen recognition + final forced
        # alignment path as production.  The reference SRT is never fed in.
        recognized = recognize(audio_path)
        aligned_chars = align(audio_path, recognized.text, anchors=recognized.chunks)
        segments = layout_subtitles(aligned_chars)
        generated_srt_path.write_text(segments_to_srt(segments), encoding="utf-8")
        import json
        aligned_chars_path.write_text(json.dumps(aligned_chars, ensure_ascii=False, indent=2), encoding="utf-8")

    ref_entries = parse_srt(srt_path.read_text(encoding="utf-8-sig", errors="ignore"))
    ref_text, ref_spans = char_spans(ref_entries)
    gen_text, generated_chars = aligned_char_stream(aligned_chars)
    mapping = build_char_mapping(ref_text, gen_text)

    rows: list[EvalRow] = []
    for entry, (ref_start_char, ref_end_char) in zip(ref_entries, ref_spans, strict=True):
        mapped_positions = [
            mapping[pos]
            for pos in range(ref_start_char, ref_end_char)
            if pos in mapping
        ]
        if not mapped_positions:
            continue
        selected = [generated_chars[position] for position in mapped_positions]
        gen_start = int(selected[0]["start_ms"])
        gen_end = int(selected[-1]["end_ms"])
        gen_segment_text = "".join(str(item["char"]) for item in selected)
        rows.append(
            EvalRow(
                episode=episode,
                ref_index=entry.index,
                ref_text=normalize_text(entry.text),
                gen_text=normalize_text(gen_segment_text),
                ref_start_ms=entry.start_ms,
                ref_end_ms=entry.end_ms,
                gen_start_ms=gen_start,
                gen_end_ms=gen_end,
                start_delta_ms=gen_start - entry.start_ms,
                end_delta_ms=gen_end - entry.end_ms,
                duration_delta_ms=(gen_end - gen_start) - (entry.end_ms - entry.start_ms),
                matched_chars=len(mapped_positions),
            )
        )
    return rows


def stats(values: list[int]) -> dict[str, float]:
    if not values:
        return {}
    sorted_values = sorted(values)
    return {
        "avg": round(statistics.mean(values), 1),
        "median": round(statistics.median(values), 1),
        "p75_abs": sorted(abs(v) for v in values)[int(len(values) * 0.75)],
        "p90_abs": sorted(abs(v) for v in values)[int(len(values) * 0.90)],
        "max_abs": max(abs(v) for v in values),
    }


def write_csv(path: Path, rows: list[EvalRow]) -> None:
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(EvalRow.__dataclass_fields__))
        writer.writeheader()
        for row in rows:
            writer.writerow(row.__dict__)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True)
    parser.add_argument("--episodes", nargs="*", default=None)
    parser.add_argument("--output", default="output/asr_timestamp_eval")
    parser.add_argument("--reuse-generated", action="store_true")
    args = parser.parse_args()

    root = Path(args.root)
    video_dir = root / "4.纯净版"
    srt_dir = root / "5.SRT"
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    episodes = args.episodes or sorted(path.stem for path in srt_dir.glob("*.srt"))
    all_rows: list[EvalRow] = []
    for episode in episodes:
        video_path = video_dir / f"{episode}.mp4"
        srt_path = srt_dir / f"{episode}.srt"
        if not video_path.exists() or not srt_path.exists():
            print(f"skip {episode}: missing video or srt")
            continue
        print(f"evaluating {episode}...")
        rows = evaluate_episode(video_path, srt_path, output_dir, reuse_generated=args.reuse_generated)
        all_rows.extend(rows)
        print(f"  matched subtitle rows: {len(rows)}")

    csv_path = output_dir / "timestamp_eval.csv"
    write_csv(csv_path, all_rows)
    print(f"csv: {csv_path}")
    print(f"matched rows: {len(all_rows)}")
    print("start_delta_ms", stats([r.start_delta_ms for r in all_rows]))
    print("end_delta_ms", stats([r.end_delta_ms for r in all_rows]))
    print("duration_delta_ms", stats([r.duration_delta_ms for r in all_rows]))
    print("worst start deltas:")
    for row in sorted(all_rows, key=lambda r: abs(r.start_delta_ms), reverse=True)[:10]:
        print(
            f"{row.episode}#{row.ref_index}: start {row.start_delta_ms:+}ms, "
            f"end {row.end_delta_ms:+}ms | ref={row.ref_text} | gen={row.gen_text[:30]}"
        )


if __name__ == "__main__":
    main()
