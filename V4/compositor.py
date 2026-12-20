"""Portrait layout for live pairs and single-camera shots, with native Peggy text."""

import bisect

import cv2 as cv
import numpy as np
from adaptive import FPS
from peggy_captions import PeggyTitles, timed_cues

Z = 600
X = (1080 - Z) // 2
Y = 1264
u = np.arange(384)
border = np.minimum.outer(np.minimum(u, 383 - u), np.minimum(u, 383 - u))
soft = np.clip(border / 40, 0, 1).astype("float32")
a = np.arange(Z) - (Z - 1) * 0.5
rad = Z * 0.5 - 0.6 - np.sqrt(a[:, None] ** 2 + a**2)
mask = np.clip(rad, 0, 1).astype("float32")
edge = np.clip(2.6 - rad, 0, 1).astype("float32") * 0.63
rim = np.full((Z, Z, 3), (214, 230, 244), np.uint8)


def softcut(x):
    x = np.minimum(1, np.maximum(0, x))
    return x * x * (3.0 - 2.0 * x)


def unit(theta):
    return 0.5 - 0.5 * np.cos(np.pi * theta)


def sample(img, x, y, w, h):
    return cv.getRectSubPix(img, (int(w), int(h)), (float(x), float(y)))


def detail(tile, diff, amount):
    y = cv.cvtColor(tile, cv.COLOR_BGR2YCrCb)
    y[:, :, 0] = cv.addWeighted(
        y[:, :, 0],
        1,
        cv.resize(
            diff.astype(np.float32) * soft,
            (tile.shape[1], tile.shape[0]),
            interpolation=cv.INTER_LINEAR,
        ),
        amount,
        0,
        dtype=cv.CV_8U,
    )
    return cv.cvtColor(y, cv.COLOR_YCrCb2BGR)


def enrich(img, box, delta):
    x, y, h = box
    length = round(h * (2.28 if h < 120 else 1.61))
    x0, y0 = round(x - length / 2), round(y - length / 2)
    tile = sample(img, x0 + (length - 1) * 0.5, y0 + (length - 1) * 0.5, length, length)
    tile = detail(tile, delta, 0.85 if h < 120 else 0.67)
    l = max(0, x0)
    t = max(0, y0)
    r = min(img.shape[1], x0 + length)
    b = min(img.shape[0], y0 + length)
    img[t:b, l:r] = tile[t - y0 : b - y0, l - x0 : r - x0]


def get_circle(img, box):
    x, y, h = box
    wide = h < 120
    l = min(720, round(h * (2.13 if wide else 1.94)))
    crop = sample(
        img, np.clip(x, l / 2, 1280 - l / 2), np.clip(y - 0.035 * h, l / 2, 720 - l / 2), l, l
    )
    v = cv.resize(crop, (Z, Z), interpolation=cv.INTER_CUBIC)
    return cv.blendLinear(v, rim, 1 - edge, edge)


def enhance_faces(img, tracks, model):
    # Match the SPAN model's 192-pixel input per face. Never invent a missing view.
    tile = np.zeros((400, 192, 3), np.uint8)
    for j, (x, y, h) in enumerate(tracks):
        if not np.isfinite(x):
            continue
        length = round(h * (2.28 if h < 120 else 1.61))
        tile[j * 208 : j * 208 + 192] = cv.resize(
            sample(img, x, y, length, length),
            (192, 192),
            interpolation=cv.INTER_AREA if length > 192 else cv.INTER_CUBIC,
        )
    tile[192:200] = tile[191]
    tile[200:208] = tile[208]
    base = cv.resize(cv.cvtColor(tile, cv.COLOR_BGR2GRAY), (384, 800), interpolation=cv.INTER_CUBIC)
    delta = cv.subtract(model(tile), base, dtype=cv.CV_16S).clip(-22, 22)
    for j, box in enumerate(tracks):
        if np.isfinite(box[0]):
            enrich(img, box, delta[j * 416 : j * 416 + 384])


def subtitles(words, pair):
    seconds = len(pair) / FPS
    tokens = []
    for a, b, text, section in words:
        start = max(0, float(a))
        end = min(seconds, float(b))
        if text.strip() and start < end:
            tokens.append(dict(start=start, end=end, word=text, section=section))
    if not tokens:
        raise ValueError("Thiếu mốc lời thoại cho phụ đề.")
    cues = timed_cues(tokens, seconds, [])
    for q in cues:
        live = pair[max(0, int(q["start"] * FPS) - 1) : int(q["end"] * FPS) + 2]
        q["y"] = 0.62 if q["slot"] == "single" and not live.any() else 0.58
    return cues


def wide_frame(img):
    # Preserve context when neither face is reliable.
    bg = cv.GaussianBlur(cv.resize(img, (32, 32)), (0, 0), 3)
    frame = cv.resize(cv.convertScaleAbs(bg, alpha=0.45), (1080, 1920))
    frame[365:973] = cv.resize(img, (1080, 608), interpolation=cv.INTER_AREA)
    return frame


class Panel:
    def __init__(self, path, boundaries, words, ultra=False, model=None):
        self.track = path
        self.model = model
        self.pair = np.isfinite(path[:, 1, 0])
        self.total = len(path)
        self.size = (2160, 3840) if ultra else (1080, 1920)
        self.cue = subtitles(words, self.pair)
        self.painter = PeggyTitles(*self.size, self.cue)
        self.camera = []
        for a, b in zip(boundaries, boundaries[1:] + [self.total]):
            p = path[a:b, 0]
            if not np.isfinite(p[0, 0]):
                self.camera.extend([None] * (b - a))
                continue
            h = np.median(p[:, 2])
            wide = h < 120
            for t, (x, y, size) in enumerate(p):
                target = 418 if wide else 616
                if not self.pair[a]:
                    target *= 1.04
                z = (
                    1.0 + 0.045 * unit((t % 226) / 113)
                    if b - a >= 230
                    else 1.0 + 0.044 * unit(t / (b - a))
                )
                sw = min(1280, round(1080 * (0.42 * h + 0.58 * size) / (target * z)))
                factor = 1080 / sw
                if self.pair[a]:
                    x -= size * (0.13 if wide else 0.044) * np.sign(x - self.track[a, 1, 0])
                y0 = max(0, y - (562 if self.pair[a] else 624) / factor)
                x = max(sw * 0.5, min(x, 1280 - sw * 0.5))
                end = min(1590 if self.pair[a] else 1920, int((max(583, y + size * 0.6) - y0) * factor))
                self.camera.append((x, y0, sw, round(end / factor), end))
        assert self.total == len(self.camera)

    def plate(self, img, i):
        if self.camera[i] is None:
            return wide_frame(img)
        if self.model is not None:
            enhance_faces(img, self.track[i], self.model)
        both = self.pair[i]
        x, top, w, h, ht = self.camera[i]
        crop = sample(img, x, top + (h - 1) * 0.5, w, h)
        bg = cv.resize(crop[max(0, int(h * 0.26)) :], (36, 36), interpolation=cv.INTER_AREA)
        bg = cv.GaussianBlur(bg, (0, 0), 3.6)
        bg = cv.convertScaleAbs(bg, alpha=0.47 if both else 0.53, beta=3.0)
        full = cv.resize(bg, (1080, 1920))
        fg = cv.resize(crop, (1080, ht), interpolation=cv.INTER_CUBIC)
        k = int(max(0, min(ht - (210 if both else 243), 1030 if both else 1530)))
        fade = softcut(np.linspace(0, 1, ht - k, dtype="float32"))
        weights = np.tile(fade[:, None], (1, 1080))
        full[:k] = fg[:k]
        full[k:ht] = cv.blendLinear(fg[k:], full[k:ht], 1 - weights, weights)
        if both:
            circle = get_circle(img, self.track[i, 1])
            region = full[Y : Y + Z, X : X + Z]
            region[:] = cv.blendLinear(circle, region, mask, 1 - mask)
        return full

    def compose(self, f, i):
        plate = self.plate(f, i)
        canvas = (
            plate if self.size[0] == 1080 else cv.resize(plate, self.size, interpolation=cv.INTER_CUBIC)
        )
        t = i / FPS
        painter = self.painter
        for j in range(bisect.bisect_right(painter.ends, t), bisect.bisect_right(painter.starts, t)):
            if t < painter.cues[j]["end"]:
                painter._line(j).draw(canvas, t)
        return canvas
