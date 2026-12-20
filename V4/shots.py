"""Sample faces and scene changes on the source timeline."""

import json
import subprocess as sp
import sys
from pathlib import Path

import cv2 as cv
import numpy as np

SHOT_CACHE = "shots-v2.json"


def plausible_faces(rows):
    """Reject background detections before they can become a second participant.

    YuNet coordinates here are always in the 640 x 360 analysis frame. A big box
    covering the set can persist for an entire shot, even with a high score.
    """
    if not len(rows):
        return rows
    x, y, w, h = rows[:, :4].T
    eyes = (rows[:, 5] + rows[:, 7]) * 0.5 - y
    mouth = (rows[:, 11] + rows[:, 13]) * 0.5 - y
    center = x + 0.5 * w
    return rows[
        (eyes > 0.23 * h)
        & (eyes < 0.60 * h)
        & (mouth > eyes + 0.15 * h)
        & (center > 0.45 * h)
        & (center < 640 - 0.45 * h)
        & ((h < 180) | (rows[:, 14] >= 0.85))
    ]


def analyze(src, folder):
    cv.setNumThreads(2)
    model = Path(__file__).resolve().parents[1] / "yunet.onnx"
    det = cv.FaceDetectorYN.create(str(model), "", (640, 360), 0.49, 0.32, 100)
    prev = None
    prev_patches = []
    rows = []
    with sp.Popen(
        [
            "ffmpeg",
            "-v",
            "error",
            "-threads",
            "3",
            "-i",
            str(src),
            "-vf",
            "fps=2,scale=640:360:flags=area",
            "-pix_fmt",
            "bgr24",
            "-f",
            "rawvideo",
            "-",
        ],
        stdout=sp.PIPE,
    ) as p:
        while True:
            raw = p.stdout.read(640 * 360 * 3)
            if not raw:
                break
            frame = np.frombuffer(raw, np.uint8).reshape(360, 640, 3)
            faces = det.detect(frame)[1]
            g = cv.cvtColor(frame, cv.COLOR_BGR2GRAY)
            small = cv.resize(g, (48, 27), interpolation=cv.INTER_AREA)
            delta = 0 if prev is None else float(cv.absdiff(prev, small).mean())
            prev = small
            obs = []
            patches = []
            if faces is not None:
                for row in sorted(plausible_faces(faces), key=lambda x: -x[3])[:4]:
                    x, y, w, h = map(float, row[:4])
                    x += w / 2
                    y += h / 2
                    if h < 21 or y > 272 or row[-1] < 0.58:
                        continue
                    patch = cv.resize(
                        cv.getRectSubPix(g, (int(0.76 * w), int(0.9 * h)), (x, y)), (36, 44)
                    )
                    motion = [
                        cv.absdiff(q, patch).mean()
                        for a, b, z, q in prev_patches
                        if abs(a - x) < 0.45 * h and abs(y - b) < 0.4 * h and 0.74 < z / h < 1.35
                    ]
                    obs.append(
                        [
                            round(x, 1),
                            round(y, 1),
                            round(h, 1),
                            round(float(min(motion)), 2) if motion else None,
                            round(float(row[-1]), 3),
                        ]
                    )
                    patches.append((x, y, h, patch))
            prev_patches = patches
            rows.append([round(delta, 2), obs])
            if len(rows) % 500 == 0:
                print(len(rows) / 2, flush=True)
        if p.wait():
            raise ValueError("FFmpeg scan failed")
    (folder / SHOT_CACHE).write_text(json.dumps(rows))
    print("Single, dual", sum(len(x[1]) == 1 for x in rows) / 2, sum(len(x[1]) >= 2 for x in rows) / 2)


if __name__ == "__main__":
    analyze(Path(sys.argv[1]), Path(sys.argv[2]))
