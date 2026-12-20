"""Regression tests for V4. No video, network or GPU required."""

import hashlib
import tempfile
import unittest
from pathlib import Path

import numpy as np
from adaptive import Sample, assignment, reference, track
from compositor import Panel, subtitles
from media import check_audio, timeline
from niche import DEFAULT_PROFILE, fit, learn
from render_v4 import choose, gallery, load_ranking, summary
from run import parser
from shots import plausible_faces


def shot(start, who):
    observations = []
    for t in (start, start + 5):
        boxes = np.array([[210 + 850 * i, 220, 100] for i in range(len(who))], float).reshape(-1, 3)
        observations.append(Sample(t, boxes, np.eye(3)[list(who)], np.ones(len(who))))
    return {"start": start, "end": start + 10, "samples": observations}


class FaceTests(unittest.TestCase):
    def test_background_next_to_speaker_is_not_a_pair(self):
        face = [194, 70, 89, 109, 204, 104, 242, 105, 211, 126, 207, 147, 240, 149, 0.93]
        tree = [379, -8, 218, 293, 401, 33, 470, 36, 385, 90, 410, 177, 467, 179, 0.79]
        group = plausible_faces(np.array([face, tree]))
        self.assertEqual(group.tolist(), [face])
        sequence = [shot(0, [0, 1])]
        for sample in sequence[0]["samples"]:
            sample.xyh[1, 2] = 250
        self.assertIsNone(reference(sequence))

    def test_reversal_and_solo(self):
        sequence = [shot(0, [0, 1]), shot(10, [0]), shot(20, [1, 0])]
        refs, at = reference(sequence)
        self.assertEqual(at, 0)
        path, edges = track(sequence, refs)
        self.assertEqual(edges, [0, 10, 20])
        self.assertTrue(np.allclose(path[:10, 1, 0], 210))
        self.assertTrue(np.isnan(path[10:20, 1, :]).all())
        self.assertTrue(np.allclose(path[20:, 1, 0], 1060))
        self.assertEqual(summary(path)["circle_intervals"], [[0, 0.4], [0.8, 1.2]])
        reverse, _ = track(sequence, refs, 1)
        self.assertTrue(np.allclose(reverse[20:, 1, 0], 210))

    def test_obscured_or_unknown(self):
        refs = np.eye(3)[None, :2]
        path, _ = track([shot(0, [0, 2]), shot(10, [])], refs)
        self.assertEqual(summary(path)["circle_frames"], 0)
        self.assertEqual(summary(path)["wide_frames"], 20)
        self.assertIsNone(reference([shot(0, [1])]))
        self.assertIsNone(assignment(np.array([[0.61, 0.60], [0.55, 0.59]])))

    def test_extra_detection(self):
        self.assertEqual(assignment(np.array([[0.26, 0.75], [0.71, 0.18], [0.01, 0.02]])), (1, 0))
        self.assertIsNone(assignment(np.array([[0.26, 0.75], [0.71, 0.18], [0.7, 0.05]])))

    def test_no_freezing_when_face_lost(self):
        path, edges = track([shot(0, [0])], None)
        p = Panel(path, edges, [[0, 0.35, "Really?", 0]])
        a = p.plate(np.full((720, 1280, 3), 20, np.uint8), 0)
        b = p.plate(np.full((720, 1280, 3), 180, np.uint8), 1)
        self.assertGreater(b.mean() - a.mean(), 50)


class PipelineTests(unittest.TestCase):
    def test_profile(self):
        profile = learn(DEFAULT_PROFILE)
        self.assertEqual(profile["n"], 42)
        self.assertEqual(set(profile["platforms"]), {"YouTube", "TikTok"})
        self.assertLessEqual(fit(profile, "claim", "counter"), 1)
        self.assertIsNone(fit(learn(None), "claim", "counter"))
        self.assertEqual(parser().parse_args(["a", "b"]).refs, DEFAULT_PROFILE)
        self.assertIsNone(parser().parse_args(["a", "b", "--no-refs"]).refs)

    def test_ranks_and_filter(self):
        rows = [dict(rank=n, score=90 - n) for n in range(1, 7)]
        self.assertEqual(choose(rows, "1, 2,6,2", 85), rows[:2])
        self.assertEqual(choose(rows), rows)
        for bad in ("0", "9", "1-2", "2,"):
            with self.assertRaises(ValueError):
                choose(rows, bad)

    def test_source_guard(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            source = d / "sample.mp4"
            source.write_bytes(b"source")
            (d / "source.sha256").write_text(hashlib.sha256(b"other").hexdigest())
            with self.assertRaises(ValueError):
                load_ranking(source, d / "ranking.json")

    def test_splice(self):
        self.assertEqual(timeline(dict(seconds=66, parts=[[22, 28], [1, 61]])), [(22, 150), (1, 1500)])
        with self.assertRaises(ValueError):
            timeline(dict(seconds=61, parts=[[1, 61]]))
        cues = subtitles([[0.1, 0.45, "One", 0], [0.49, 0.94, "two", 1]], np.ones(25, dtype=bool))
        self.assertEqual(len(cues), 2)
        self.assertLessEqual(cues[0]["end"], cues[1]["start"])
        self.assertEqual(cues[1]["y"], 0.58)

    def test_audio_gap(self):
        good = [{"pts_time": i * 1024 / 48000} for i in range(12)]
        check_audio(good)
        for gap in (0.02, 0.08):
            bad = good[:-1] + [dict(pts_time=good[-1]["pts_time"] + gap)]
            with self.assertRaises(ValueError):
                check_audio(bad)

    def test_gallery_escapes_text(self):
        with tempfile.TemporaryDirectory() as t:
            folder = Path(t)
            gallery(
                folder,
                [
                    dict(
                        rank=1,
                        title="<tag>",
                        circle_intervals=[[0.4, 1.6]],
                        file="Clip-01.mp4",
                        seconds=62,
                        circle_seconds=1.2,
                    )
                ],
                {},
            )
            page = (folder / "Xem-doc.html").read_text(encoding="utf8")
            self.assertIn("&lt;tag&gt;", page)
            self.assertIn('data-time="0.4"', page)


if __name__ == "__main__":
    unittest.main()
