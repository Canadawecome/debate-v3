"""Offline Spotify import tests. Fixtures use fictional IDs, no media or credentials."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import sources
import speech
import spotify
from run import parser, run

CODE = "aB" * 11
URL = spotify.EPISODE + CODE
SHOW = spotify.ORIGIN + "/show/" + "s" * 22
SRT = """1
00:00:00,000 --> 00:00:01,000
- First line.

2
00:00:01,200 --> 00:00:02,000
Next.
"""


def page(video=None, **flags):
    data = {
        "entity": dict(id=CODE, title="Example", duration=5000, **flags),
        "defaultAudioFileObject": {
            "video": video if video is not None else [{"requiresDRM": False, "manifestId": "demo"}]
        },
    }
    body = json.dumps({"props": {"pageProps": {"state": {"data": data}}}})
    return f'<script id="__NEXT_DATA__">{body}</script>'.encode()


def manifest(**changes):
    profiles = [
        dict(id=i, file_type="mp4", video_codec="avc1", video_height=h, video_bitrate=h * 10)
        for i, h in enumerate([720, 1080])
    ]
    profiles.append(dict(id=2, file_type="m4a", audio_codec="mp4a", audio_bitrate=128000))
    content = dict(profiles=profiles, start_time_millis=0, end_time_millis=5000, segment_length=2)
    content.update(changes)
    return json.dumps(
        dict(
            contents=[content],
            base_urls=["https://example.spotify.com/"],
            initialization_template="{{profile_id}}/init",
            segment_template="{{profile_id}}/{{segment_timestamp}}",
        )
    ).encode()


class ImportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src = self.root / "input.mp4"

    def test_links(self):
        for v in (
            URL + "?si=sample#x",
            URL.replace("/episode/", "/intl-vi/embed/episode/") + "/video",
            "spotify:episode:" + CODE,
        ):
            self.assertEqual(spotify.parse_link(v), ("episode", CODE))
        for v in (
            URL[:-1],
            URL + "/extra",
            URL.replace(".com/", ".com.example/"),
            URL.replace("https:", "http:"),
            URL.replace("episode", "track"),
        ):
            with self.assertRaises(ValueError):
                spotify.parse_link(v)

    def test_show_deduplicates(self):
        body = f'<a href="{URL}"></a><a href="/episode/{CODE}"><span>First &amp; last</span></a>'
        with patch("spotify.fetch", return_value=body.encode()):
            self.assertEqual(spotify.episodes(SHOW), [("First & last", URL)])

    def test_gated_audio_only_and_drm(self):
        for body in (
            page(isGated=True),
            page(isPlayable=False),
            page([]),
            page([{"requiresDRM": True, "manifestId": "demo"}]),
            page([{"manifestId": "demo"}]),
        ):
            with patch("spotify.fetch", return_value=body) as fetch, self.assertRaises(ValueError):
                spotify.inspect(URL)
            fetch.assert_called_once()

    def test_partial_or_protected_tracks(self):
        for response in (
            manifest(encryption_infos=["protected"]),
            manifest(start_time_millis=1000),
            manifest(end_time_millis=1500),
            manifest(profiles=[]),
        ):
            with patch("spotify.fetch", side_effect=[page(), response]), self.assertRaises(ValueError):
                spotify.inspect(URL)

    def test_quality_and_order_of_fragments(self):
        with patch("spotify.fetch", side_effect=[page(), manifest()]):
            ep = spotify.inspect(URL + "?si=test")
        self.assertEqual(ep.url, URL)
        self.assertEqual(ep.tracks[0]["video_height"], 1080)
        with patch("spotify.retrieve", side_effect=lambda bases, path, marker: path.encode()):
            spotify.write_tracks(ep, self.root, lambda msg: None)
        self.assertEqual((self.root / "video.mp4").read_bytes(), b"1/init1/01/21/4")
        self.assertEqual((self.root / "audio.mp4").read_bytes(), b"2/init2/02/22/4")

    def test_network_failure_discards_partial_files(self):
        with (
            patch("spotify.fetch", side_effect=[page(), manifest()]),
            patch("spotify.retrieve", side_effect=ValueError),
            self.assertRaises(ValueError),
        ):
            sources.resolve(URL, self.root, lambda msg: None)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_original_is_never_overwritten_and_link_must_match(self):
        self.src.write_bytes(b"existing")
        (self.root / "source.json").write_text(json.dumps(dict(provider="spotify", url=URL)))
        with patch("spotify.fetch") as fetch:
            with self.assertRaises(FileExistsError):
                sources.resolve(URL, self.root)
            self.assertEqual(sources.for_ranking(URL + "?si=demo", self.root), self.src)
            with self.assertRaises(ValueError):
                sources.for_ranking(URL[:-1] + "z", self.root)
            fetch.assert_not_called()
        self.assertEqual(self.src.read_bytes(), b"existing")

    def test_download_only_skips_ranking_for_trailer(self):
        with (
            patch("spotify.download", return_value=(self.src, dict(seconds=22))),
            patch("speech.transcript") as transcript,
        ):
            self.assertEqual(
                run(parser().parse_args([URL, str(self.root), "--download-only"])), self.src
            )
            with self.assertRaisesRegex(ValueError, "61"):
                run(parser().parse_args([URL, str(self.root)]))
            transcript.assert_not_called()

    def test_fast_srt_uses_english_without_recognition(self):
        np.save(self.root / "power.npy", np.ones(40))
        (self.root / "input.fr.srt").write_text(SRT)
        with self.assertRaises(ValueError):
            speech.transcript(self.src, self.root, fast=True)
        file = self.root / "input.en-US.srt"
        file.write_text(SRT)
        self.assertEqual(speech.sidecar(self.src), file)
        with patch("speech.analyze") as analyze:
            words, _, label = speech.transcript(
                self.src, self.root, fast=True, progress=lambda msg: None
            )
            analyze.assert_not_called()
        self.assertEqual([w[2] for w in words], ["First", "line.", "Next."])
        self.assertIn("ước lượng", label)

    def test_only_fill_real_gaps_between_cues(self):
        file = self.root / "input.srt"
        file.write_text(SRT)
        heard = [
            [0.1, 0.5, "first", 0.9],
            [0.5, 0.98, "line", 0.85],
            [1.02, 1.14, "Next", 0.8],
            [2.1, 2.6, "Extra", 0.9],
        ]
        words = speech.align_text(file, heard, 3)
        self.assertEqual([w[2] for w in words], ["First", "line.", "Next.", "Extra"])
        self.assertTrue(all(a[1] <= b[0] for a, b in zip(words, words[1:])))
