"""Prepare a fixed-rate edit and verify every frame and AAC packet before publication."""

import json
import math
import subprocess as sp
import wave

import cv2 as cv
import numpy as np
from adaptive import FPS

RATE = 48000
SAMPLES = RATE // FPS
FF = ["ffmpeg", "-nostdin", "-loglevel", "error", "-y"]


def timeline(row):
    parts = []
    for start, end in row["parts"]:
        length = round((end - start) * FPS)
        if not 0 <= start < end or length < 1:
            raise ValueError("Mốc cắt không hợp lệ.")
        parts.append((start, length))
    if (
        not parts
        or len(parts) > 2
        or abs(sum(length for _, length in parts) / FPS - row["seconds"]) > 0.001
    ):
        raise ValueError("Thời lượng không khớp danh sách cắt.")
    return parts


def prepare(source, row, tmp):
    """Decode from source timestamps. PCM stays separate from the video encoder."""
    parts = timeline(row)
    count = sum(n for _, n in parts)
    video = tmp / "source.mp4"
    audio = tmp / "source.wav"
    args = []
    filters = []
    names = []
    for i, (start, n) in enumerate(parts):
        args += ["-ss", str(start), "-t", str(n / FPS + 0.12), "-threads", "3", "-i", str(source)]
        filters.extend(
            [
                f"[{i}:v]fps={FPS},trim=end_frame={n},setpts=PTS-STARTPTS,"
                f"scale=1280:720:force_original_aspect_ratio=decrease:flags=lanczos,"
                f"pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p[v{i}]",
                f"[{i}:a]aresample={RATE}:async=1:first_pts=0,atrim=end_sample={n * SAMPLES},"
                f"asetpts=N/SR/TB,afade=in:d=0.008,afade=out:st={max(0, n / FPS - 0.022):.4f}:d=0.022[a{i}]",
            ]
        )
        names.append(f"[v{i}][a{i}]")
    filters.append("".join(names) + f"concat=n={len(parts)}:v=1:a=1[v][a]")
    sp.run(
        [
            *FF,
            *args,
            "-filter_complex_threads",
            "3",
            "-filter_complex",
            ";".join(filters),
            "-map",
            "[v]",
            "-c:v",
            "libx264",
            "-threads",
            "5",
            "-crf",
            "12",
            "-preset",
            "veryfast",
            "-fps_mode",
            "passthrough",
            str(video),
            "-map",
            "[a]",
            "-ac",
            "2",
            "-c:a",
            "pcm_s16le",
            str(audio),
        ],
        check=True,
    )
    with wave.open(str(audio), "rb") as stream:
        if stream.getnframes() != count * SAMPLES or stream.getframerate() != RATE:
            raise ValueError("Nguồn bị thiếu tiếng ở mốc cắt. Kiểm tra danh sách cắt.")
        samples = np.frombuffer(stream.readframes(stream.getnframes()), dtype="<i2").astype(float)
    peak = np.abs(samples).max() / 32768
    rms = np.sqrt(np.mean((samples / 32768) ** 2))
    if peak < 1e-5:
        raise ValueError("Không nghe thấy tiếng trong đoạn nguồn.")
    # A fixed gain keeps sample positions intact, including the final three seconds.
    gain = min(10.0, -18.0 - 20 * math.log10(rms), -1.6 - 20 * math.log10(peak))
    return video, audio, round(gain, 2)


def encoder(cpu):
    if not cpu:
        test = sp.run(
            [
                *FF,
                "-f",
                "lavfi",
                "-i",
                "color=size=2160x3840:rate=25",
                "-frames:v",
                "1",
                "-c:v",
                "h264_nvenc",
                "-f",
                "null",
                "-",
            ],
            stderr=sp.PIPE,
        )
        if test.returncode == 0:
            return ["h264_nvenc", "-preset", "p4", "-rc", "vbr", "-cq", "17", "-b:v", "20M"]
    return ["libx264", "-threads", "8", "-preset", "veryfast", "-crf", "16"]


def encode(panel, media, audio, gain, target, codec, progress=print):
    w, h = panel.size
    args = [
        *FF,
        "-f",
        "rawvideo",
        "-video_size",
        f"{w}x{h}",
        "-pixel_format",
        "yuv420p",
        "-framerate",
        str(FPS),
        "-i",
        "pipe:0",
        "-i",
        str(audio),
        "-map",
        "0:v",
        "-map",
        "1:a",
        "-c:v",
        *codec,
        "-profile:v",
        "high",
        "-colorspace",
        "smpte170m",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-g",
        "50",
        "-maxrate",
        "38M",
        "-bufsize",
        "50M",
        "-af",
        f"volume={gain}dB,asetpts=N/SR/TB",
        "-c:a",
        "aac",
        "-b:a",
        "224k",
        "-movflags",
        "+faststart",
        str(target),
    ]
    cap = cv.VideoCapture(str(media))
    try:
        with sp.Popen(args, stdin=sp.PIPE) as proc:
            for i in range(panel.total):
                ok, image = cap.read()
                if not ok:
                    raise ValueError(f"Không đọc được khung hình {i}.")
                frame = panel.compose(image, i)
                raw = cv.cvtColor(frame, cv.COLOR_BGR2YUV_I420)
                proc.stdin.write(memoryview(raw))
                if i % 100 == 0:
                    progress(f"{codec[0]} · {i}/{panel.total}")
            proc.stdin.close()
            if proc.wait():
                raise RuntimeError(f"Lỗi mã hóa {codec[0]}")
    finally:
        cap.release()


def check_audio(packets):
    if not packets or abs(float(packets[0]["pts_time"])) > 0.023:
        raise ValueError("Mốc bắt đầu âm thanh không hợp lệ.")
    for p, q in zip(packets, packets[1:]):
        if abs(float(q["pts_time"]) - float(p["pts_time"]) - 1024 / RATE) > 0.00001:
            raise ValueError(f"Tiếng bị gián đoạn tại giây {p['pts_time']}.")


def verify(file, size, count):
    def probe(*args):
        return json.loads(sp.check_output(["ffprobe", "-v", "error", *args, "-of", "json", str(file)]))

    streams = probe("-show_streams")["streams"]
    v = next(s for s in streams if s["codec_type"] == "video")
    a = next(s for s in streams if s["codec_type"] == "audio")
    if (
        (v["width"], v["height"]) != size
        or int(v["nb_frames"]) != count
        or v["avg_frame_rate"] != f"{FPS}/1"
        or int(a["sample_rate"]) != RATE
        or any(abs(float(s["duration"]) - count / FPS) > 0.001 for s in (v, a))
    ):
        raise ValueError("Sai độ phân giải, số khung hình hoặc độ dài âm thanh.")
    check_audio(
        probe("-select_streams", "a", "-show_packets", "-show_entries", "packet=pts_time")["packets"]
    )
    sp.run(
        [
            *FF,
            "-xerror",
            "-threads",
            "5",
            "-i",
            str(file),
            "-map",
            "0:v",
            "-map",
            "0:a",
            "-f",
            "null",
            "-",
        ],
        check=True,
    )
