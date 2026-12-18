from __future__ import annotations

import argparse
from pathlib import Path
import sys

import numpy as np
import soundfile as sf
import torch


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="output/demucs_vocal_sep_api")
    parser.add_argument("--model", default="htdemucs")
    parser.add_argument("inputs", nargs="+")
    args = parser.parse_args()

    from demucs.apply import apply_model
    from demucs.audio import AudioFile
    from demucs.pretrained import get_model

    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    device = "cuda" if torch.cuda.is_available() else "cpu"
    model = get_model(args.model)
    model.to(device)
    model.eval()
    sample_rate = int(model.samplerate)
    channels = int(model.audio_channels)
    sources = list(model.sources)
    vocal_index = sources.index("vocals")

    for raw_input in args.inputs:
        input_path = Path(raw_input)
        print(f"separating {input_path.name} on {device}...")
        wav = AudioFile(input_path).read(samplerate=sample_rate, channels=channels)
        if wav.dim() == 3:
            wav = wav[0]
        ref = wav.mean(0)
        wav = (wav - ref.mean()) / (ref.std() + 1e-8)
        with torch.no_grad():
            separated = apply_model(
                model,
                wav[None].to(device),
                shifts=1,
                split=True,
                overlap=0.25,
                progress=True,
                device=device,
                num_workers=0,
            )[0]
        separated = separated * (ref.std() + 1e-8) + ref.mean()
        vocals = separated[vocal_index].detach().cpu().numpy()
        vocals = vocals.mean(axis=0).astype(np.float32)
        peak = float(np.max(np.abs(vocals))) if vocals.size else 0.0
        if peak > 1.0:
            vocals = vocals / peak
        episode_dir = output_dir / input_path.stem
        episode_dir.mkdir(parents=True, exist_ok=True)
        out_path = episode_dir / "vocals.wav"
        sf.write(out_path, vocals, sample_rate)
        print(f"  vocals: {out_path}")


if __name__ == "__main__":
    main()
