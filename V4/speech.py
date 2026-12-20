"""Local, word-level transcription and speech intensity."""

import json
import subprocess as sp
import sys
from pathlib import Path

import numpy as np


def analyze(src, d):
    from faster_whisper import WhisperModel

    d.mkdir(parents=True, exist_ok=True)
    snd = np.frombuffer(
        sp.check_output(
            ["ffmpeg", "-v", "error", "-i", str(src), "-f", "f32le", "-ac", "1", "-ar", "16000", "-"]
        ),
        np.float32,
    ).copy()
    power = np.sqrt(np.mean(snd[: len(snd) // 1600 * 1600].reshape(-1, 1600) ** 2, axis=1))
    np.save(d / "power.npy", power)
    model = WhisperModel(
        "base", device="cpu", compute_type="int8", cpu_threads=6, local_files_only=True
    )
    parts, _ = model.transcribe(
        snd,
        language="en",
        beam_size=3,
        word_timestamps=True,
        vad_filter=True,
        condition_on_previous_text=False,
    )
    with (d / "speech.jsonl").open("w", encoding="utf8") as f:
        for p in parts:
            line = [
                [round(x.start, 3), round(x.end, 3), x.word.strip(), round(x.probability, 3)]
                for x in p.words
                if x.word.strip()
            ]
            print(json.dumps(line, ensure_ascii=False), file=f, flush=True)
            print(p.start, p.text, flush=True)
    (d / "speech.ok").write_text(str(len(snd) / 16000))


if __name__ == "__main__":
    analyze(Path(sys.argv[1]), Path(sys.argv[2]))
