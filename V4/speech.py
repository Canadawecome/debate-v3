"""Local, word-level transcription and speech intensity."""

import bisect
import json
import re
import subprocess as sp
import sys
from pathlib import Path

import numpy as np


def waveform(src, d):
    d.mkdir(parents=True, exist_ok=True)
    snd = np.frombuffer(
        sp.check_output(
            ["ffmpeg", "-v", "error", "-i", str(src), "-f", "f32le", "-ac", "1", "-ar", "16000", "-"]
        ),
        np.float32,
    ).copy()
    power = np.sqrt(np.mean(snd[: len(snd) // 1600 * 1600].reshape(-1, 1600) ** 2, axis=1))
    np.save(d / "power.npy", power)
    return snd


def analyze(src, d):
    from faster_whisper import WhisperModel

    snd = waveform(src, d)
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


def sidecar(src):
    # Never silently treat a non-English translation as the spoken debate.
    files = {
        p.name.casefold(): p for p in src.parent.iterdir() if p.suffix.lower() == ".srt" and p.is_file()
    }
    stem = src.stem.casefold()
    for tag in (".en", ".en-us", ".en-gb", ".en_us", ".en_gb", ""):
        path = files.get(stem + tag + ".srt")
        if path and path.stat().st_size:
            return path
    return next(
        (
            files[k]
            for k in sorted(files)
            if k.startswith((stem + ".en-", stem + ".en_")) and files[k].stat().st_size
        ),
        None,
    )


def align_text(file, words, duration):
    peggy = Path(__file__).resolve().parents[1] / "V3" / "Peggy"
    if str(peggy) not in sys.path:
        sys.path.insert(0, str(peggy))
    from peggy_sync import align
    from zyphx_titles import parse_srt

    cues = []
    for c in parse_srt(file):
        if c["start"] >= duration:
            break
        text = re.sub(r"(?m)^\s*[–—-]\s+", "", c["text"]).strip()
        if text:
            cues.append(dict(start=c["start"], end=min(c["end"], duration), text=text))
    if not cues:
        raise ValueError("Phụ đề không có lời trong thời lượng video.")
    heard = [dict(start=a, end=b, text=s) for a, b, s, _ in words]
    aligned = align(cues, heard)
    # Avoid duplicated words at slightly offset SRT boundaries. Supplement only
    # substantial gaps, never the slivers between consecutive caption lines.
    starts = [c["start"] for c in cues]
    result = []
    for a, b, s, c in words:
        i = bisect.bisect_right(starts, a)
        lo = cues[i - 1]["end"] if i else 0
        hi = cues[i]["start"] if i < len(starts) else duration
        if hi - lo >= 0.75 and a >= lo and b <= hi and b <= duration:
            result.append([a, b, s, c])
    for w in aligned:
        if w["end"] > w["start"]:
            result.append([w["start"], w["end"], w["text"], 0.94 if w["timing"] == "aligned" else 0.66])
    if not result:
        raise ValueError("Không có từ trong phụ đề.")
    return sorted(result, key=lambda w: w[0])


def transcript(src, d, srt=None, fast=False, ignore_srt=False, progress=print):
    from select_v4 import load

    file = None if ignore_srt else (srt or sidecar(src))
    if fast and not file:
        raise ValueError("Chế độ nhanh cần phụ đề SRT tiếng Anh.")
    if not fast and not (d / "speech.ok").exists():
        progress("Whisper đang căn mốc từ theo tiếng gốc")
        try:
            analyze(src, d)
        except (ImportError, OSError) as exc:
            if not file:
                raise ValueError(
                    "Cần mô hình Whisper base cài trên máy hoặc phụ đề SRT tiếng Anh."
                ) from exc
            progress("Không có Whisper cục bộ. Dùng mốc ước lượng từ SRT.")
    if not (d / "power.npy").is_file():
        waveform(src, d)
    power = np.load(d / "power.npy")
    words = load(d) if not fast and (d / "speech.ok").exists() else []
    if file:
        try:
            words = align_text(file, words, len(power) / 10)
            label = (
                "SRT + Whisper"
                if not fast and (d / "speech.ok").exists()
                else "SRT · thời gian từ ước lượng"
            )
            progress(f"{label} · {file.name}")
            return words, power, label
        except (ValueError, OSError) as exc:
            if srt or not words:
                raise
            progress(f"Bỏ qua SRT không đọc được. Dùng Whisper. {exc}")
    return words, power, "Whisper"


if __name__ == "__main__":
    analyze(Path(sys.argv[1]), Path(sys.argv[2]))
