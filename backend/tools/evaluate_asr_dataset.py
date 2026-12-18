from __future__ import annotations

import argparse
from pathlib import Path
import sys

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from evaluate_asr_timestamps import evaluate_episode, stats, write_csv


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--video-dir", required=True)
    parser.add_argument("--srt-dir", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--episodes", nargs="*", default=None)
    parser.add_argument("--reuse-generated", action="store_true")
    args = parser.parse_args()

    video_dir = Path(args.video_dir)
    srt_dir = Path(args.srt_dir)
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    episodes = args.episodes or sorted(
        {path.stem for path in video_dir.glob("*.mp4")} & {path.stem for path in srt_dir.glob("*.srt")}
    )
    all_rows = []
    for episode in episodes:
        video_path = video_dir / f"{episode}.mp4"
        srt_path = srt_dir / f"{episode}.srt"
        if not video_path.exists() or not srt_path.exists():
            print(f"skip {episode}: missing video or srt")
            continue
        print(f"evaluating {episode}...")
        rows = evaluate_episode(
            video_path,
            srt_path,
            output_dir,
            reuse_generated=args.reuse_generated,
        )
        all_rows.extend(rows)
        print(f"  matched subtitle rows: {len(rows)}")

    csv_path = output_dir / "timestamp_eval.csv"
    write_csv(csv_path, all_rows)
    print(f"csv: {csv_path}")
    print(f"matched rows: {len(all_rows)}")
    print("start_delta_ms", stats([row.start_delta_ms for row in all_rows]))
    print("end_delta_ms", stats([row.end_delta_ms for row in all_rows]))
    print("duration_delta_ms", stats([row.duration_delta_ms for row in all_rows]))


if __name__ == "__main__":
    main()
