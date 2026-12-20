"""Track the original two people through close-ups, wide shots and reversed angles.

Coordinates are in the 1280x720 editing copy. A missing inset is represented by
NaNs. Only the crop coordinates are interpolated, never video pixels or reactions.
"""

import sys
from dataclasses import dataclass
from pathlib import Path

import cv2 as cv
import numpy as np
from scipy.ndimage import gaussian_filter1d
from shots import plausible_faces

V3 = Path(__file__).resolve().parents[1] / "V3"
sys.path.insert(0, str(V3))
from face_lock import FaceModels as FaceModels
from face_lock import boxes

FPS = 25


@dataclass
class Sample:
    frame: int
    xyh: np.ndarray
    vectors: np.ndarray
    confidence: np.ndarray


def observe(models, image, frame):
    small = cv.resize(image, (640, 360), interpolation=cv.INTER_AREA)
    rows = plausible_faces(models.detect(small))
    rows = rows[(rows[:, 1] < 260) & (rows[:, 3] > 26)]
    if len(rows) == 0 or rows[:, 3].min() < 42 or (len(rows) == 1 and rows[0, 3] < 78):
        rows = plausible_faces(models.detect(image, large=True))
        rows = rows[(rows[:, 1] < 260) & (rows[:, 3] > 24)]
    return Sample(frame, boxes(rows).reshape(-1, 3) * 2, models.features(image, rows), rows[:, 14])


def scan(media, models, boundaries=()):
    """Sample every 200 ms and at hard cuts, including editorial splices."""
    shots = []
    previous = None
    video = cv.VideoCapture(str(media))
    i = 0
    try:
        while True:
            ok, image = video.read()
            if not ok:
                break
            thumb = cv.resize(image, (96, 54), interpolation=cv.INTER_AREA)
            cut = previous is None or i in boundaries
            if not cut:
                delta = cv.absdiff(thumb, previous)
                cut = delta.mean() > 13 or max(delta[:35, :48].mean(), delta[:35, 48:].mean()) > 19
            if cut:
                if shots:
                    shots[-1]["end"] = i
                shots.append({"start": i, "samples": []})
            current = shots[-1]
            if (i - current["start"]) % 5 == 0:
                current["samples"].append(observe(models, image, i))
            previous = thumb
            i += 1
    finally:
        video.release()
    if not shots:
        raise ValueError("Không đọc được hình để theo dõi mặt.")
    shots[-1]["end"] = i
    return shots


def reference(shots):
    """Prefer sharp, separated faces. The first reliable pair fixes the sides."""
    pairs = [
        s
        for shot in shots
        for s in shot["samples"]
        if len(s.xyh) == 2
        and s.confidence.min() >= 0.74
        and s.xyh[:, 2].min() >= 0.5 * s.xyh[:, 2].max()
        and s.xyh[0, 0] < 640 < s.xyh[1, 0]
        and s.xyh[1, 0] - s.xyh[0, 0] > 180
        and s.vectors[0] @ s.vectors[1] < 0.38
    ]
    if len(pairs) < 2:
        return None
    # Give priority to clear frontal pairs over small profile views.
    ranked = sorted(pairs, key=lambda s: -min(s.xyh[:, 2]))
    for seed in ranked[:8]:
        refs = [seed.vectors]
        for s in ranked:
            if s is seed or abs(s.frame - seed.frame) < 5:
                continue
            sim = s.vectors @ seed.vectors.T
            order = sim.argmax(axis=0)
            if len(set(order)) == 2 and sim.max(axis=0).min() >= 0.43:
                refs.append(s.vectors[order])
                if len(refs) == 5:
                    break
        if len(refs) >= 2:
            # Reorder to the earliest reliable sample of the same two people.
            for early in pairs:
                sim = early.vectors @ seed.vectors.T
                ids = sim.argmax(axis=1)
                if len(set(ids)) == 2 and sim.max(axis=1).min() >= 0.35:
                    return with_profiles(shots, np.stack(refs)[:, ids]), early.frame
    return None


def assignment(scores):
    """Return face indices for the two anchored identities, or hide the inset."""
    if scores.shape[0] < 2 or scores.shape[1] != 2:
        return None
    ids = scores.argmax(axis=0)
    if ids[0] == ids[1]:
        return None
    if min(np.diff(np.sort(scores, axis=0)[-2:], axis=0)[0]) < 0.075:
        return None
    aligned = scores[ids]
    good = aligned.diagonal()
    if good.min() < 0.32 or good.mean() < 0.40 or min(good - np.fliplr(aligned).diagonal()) < 0.08:
        return None
    return tuple(ids.tolist())


def with_profiles(shots, anchors):
    """Add profile views only when independently confirmed by the original pair."""
    extra = []
    for shot in shots:
        confirmed = []
        for s in shot["samples"]:
            if len(s.xyh) != 2 or s.xyh[:, 2].max() > 150:
                continue
            scores = (s.vectors @ anchors.transpose(0, 2, 1)).max(axis=0)
            ids = assignment(scores)
            if ids and scores[list(ids)].diagonal().min() >= 0.4:
                confirmed.append(s.vectors[list(ids)])
        if len(confirmed) >= 3:
            extra.extend(confirmed[:: max(1, len(confirmed) // 3)][:3])
    return np.concatenate([anchors, np.array(extra[:9])]) if extra else anchors


def spans(values):
    edges = np.flatnonzero(np.diff(np.r_[False, values, False]))
    return [(int(a), int(b)) for a, b in edges.reshape(-1, 2)]


def track(shots, refs, inset=0):
    """Return [frame, main/inset, x/y/face-height] without smoothing across cuts."""
    if inset not in (0, 1):
        raise ValueError("Vị trí vòng tròn không hợp lệ.")
    path = np.full((shots[-1]["end"], 2, 3), np.nan)
    boundaries = []
    for shot in shots:
        samples = shot["samples"]
        raw = []
        for sample in samples:
            if len(sample.xyh) >= 2 and refs is not None:
                raw.append((sample.vectors @ refs.transpose(0, 2, 1)).max(axis=0))
            else:
                raw.append(None)
        layouts = []
        for i, s in enumerate(samples):
            score = raw[i]
            pair = None
            if score is not None:
                # Stabilize profile views only within one cut and spatial track.
                near = []
                for j in range(max(0, i - 2), min(len(samples), i + 3)):
                    if (
                        raw[j] is not None
                        and raw[j].shape == score.shape
                        and np.max(np.abs(samples[j].xyh - s.xyh) / s.xyh[:, 2:]) < 0.72
                    ):
                        near.append(raw[j])
                pair = assignment(np.median(near, axis=0))
                if pair is not None and any(
                    score[k, actor] < 0.21 or score[k, actor] <= score[k, 1 - actor]
                    for actor, k in enumerate(pair)
                ):
                    pair = None
            if pair:
                layouts.append((pair[1 - inset], pair[inset]))
            elif len(s.xyh) == 1:
                layouts.append((0,))
            else:
                # Ambiguous, occluded or additional faces: show the whole scene.
                layouts.append(())
        start = 0
        while start < len(samples):
            layout = layouts[start]
            stop = start + 1
            while stop < len(samples) and layouts[stop] == layout:
                if layout:
                    prev = samples[stop - 1].xyh[list(layout)]
                    now = samples[stop].xyh[list(layout)]
                    if np.max(np.abs(now - prev) / prev[:, 2:]) > 0.8:
                        break
                stop += 1
            a = samples[start].frame
            b = samples[stop].frame if stop < len(samples) else shot["end"]
            boundaries.append(a)
            if layout:
                group = samples[start:stop]
                times = [s.frame for s in group]
                for col, idx in enumerate(layout):
                    data = np.array([s.xyh[idx] for s in group])
                    curve = np.array([np.interp(np.arange(a, b), times, v) for v in data.T]).T
                    curve[:, :2] = gaussian_filter1d(curve[:, :2], 4.6, axis=0, mode="nearest")
                    curve[:, 2] = 0.38 * gaussian_filter1d(
                        curve[:, 2], 13.0, mode="nearest"
                    ) + 0.62 * np.median(data[:, 2])
                    path[a:b, col] = curve
            start = stop
    # Very short flashes of a circle are distracting. A single shot stays live.
    for a, b in spans(np.isfinite(path[:, 1, 0])):
        if b - a < 8:
            path[a:b, 1] = np.nan
    return path, boundaries
