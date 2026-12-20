"""Import public Spotify video episodes. Adapted from the Peggy portrait workflow.

Only the public embed and its unencrypted H.264/AAC rendition are supported.
Never request account credentials or store CDN URLs in the project.
"""

import json
import re
import subprocess as sp
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

import requests

ORIGIN = "https://open.spotify.com"
EPISODE = ORIGIN + "/episode/"
ID = r"[a-zA-Z0-9]{22}"
WEB = re.compile(rf"/(?:intl-[a-zA-Z-]+/)?(?:embed/)?(episode|show)/({ID})(/video)?/?")
LOCAL = threading.local()


def parse_link(value):
    value = value.strip()
    uri = re.fullmatch(rf"spotify:(episode|show):({ID})", value)
    if uri:
        return uri.groups()
    u = urlsplit(value)
    match = WEB.fullmatch(u.path)
    if (
        u.scheme != "https"
        or u.netloc.lower() != "open.spotify.com"
        or not match
        or (match[1] == "show" and match[3])
    ):
        raise ValueError("Dán link tập open.spotify.com/episode/… hoặc kênh open.spotify.com/show/…")
    return match[1], match[2]


def is_spotify(value):
    return value.startswith("spotify:") or urlsplit(value).hostname == "open.spotify.com"


def fetch(url):
    u = urlsplit(url)
    if (
        u.scheme != "https"
        or not u.hostname
        or u.username
        or u.port not in (443, None)
        or not u.hostname.endswith((".spotify.com", ".scdn.co", ".spotifycdn.com"))
    ):
        raise ValueError("Địa chỉ dữ liệu Spotify không hợp lệ.")
    if not hasattr(LOCAL, "client"):
        LOCAL.client = requests.Session()
        LOCAL.client.headers.update({"Origin": ORIGIN, "Referer": ORIGIN + "/"})
    for attempt in range(3):
        try:
            with LOCAL.client.get(url, allow_redirects=False, timeout=(8, 25)) as response:
                if response.status_code == 200:
                    return response.content
                status = response.status_code
                if status not in (408, 429, 500, 502, 503, 504):
                    break
        except requests.RequestException:
            status = "lỗi mạng"
        if attempt < 2:
            time.sleep(2**attempt)
    raise ValueError(f"Không đọc được dữ liệu từ {u.hostname} ({status}).")


class EpisodeLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.episodes = {}
        self.current = None

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            path = dict(attrs).get("href") or ""
            match = WEB.fullmatch(urlsplit(path).path)
            self.current = match[2] if match and match[1] == "episode" else None
            self.parts = []

    def handle_data(self, value):
        if self.current:
            self.parts.append(value)

    def handle_endtag(self, tag):
        if tag == "a" and self.current:
            label = " ".join("".join(self.parts).split())
            if label or self.current not in self.episodes:
                self.episodes[self.current] = label
            self.current = None


def episodes(url):
    kind, code = parse_link(url)
    if kind != "show":
        raise ValueError("Cần link kênh Spotify để xem danh sách tập.")
    parser = EpisodeLinks()
    parser.feed(fetch(ORIGIN + "/show/" + code).decode("utf8"))
    if not parser.episodes:
        raise ValueError("Trang kênh không liệt kê tập. Dán trực tiếp link tập Spotify.")
    return [(title or code, EPISODE + code) for code, title in parser.episodes.items()]


@dataclass
class Episode:
    code: str
    title: str
    manifest: dict
    tracks: tuple
    milliseconds: int
    segment: int

    @property
    def url(self):
        return EPISODE + self.code


def inspect(url):
    kind, code = parse_link(url)
    if kind == "show":
        raise ValueError("Bấm Chọn tập để lấy một link tập từ kênh Spotify.")
    page = fetch(f"{ORIGIN}/embed/episode/{code}/video").decode("utf8")
    script = re.search(
        r'<script\b[^>]*\bid=["\x27]__NEXT_DATA__["\x27][^>]*>(.*?)</script>', page, re.S
    )
    if not script:
        raise ValueError("Không đọc được trang tập Spotify. Kiểm tra lại link tập.")
    try:
        state = json.loads(script[1])["props"]["pageProps"]["state"]["data"]
        entity = state["entity"]
        if entity.get("isGated") or entity.get("isPlayable") is False or entity.get("id", code) != code:
            raise ValueError("Tập này không phát công khai qua Spotify tại đây.")
        choices = (state.get("defaultAudioFileObject") or {}).get("video") or []
        if not choices:
            raise ValueError("Tập này không có video công khai, có thể chỉ có âm thanh.")
        key = next((v["manifestId"] for v in choices if v.get("requiresDRM") is False), None)
        if not key or not re.fullmatch(r"[a-zA-Z0-9_-]+", key):
            raise ValueError("Không có bản video công khai không DRM cho tập này.")
        manifest = json.loads(
            fetch(
                "https://spclient.wg.spotify.com/manifests/v9/unauth/json/sources/"
                + key
                + "/options/supports_drm"
            )
        )
        contents = manifest["contents"]
        if (
            len(contents) != 1
            or contents[0].get("encryption_infos")
            or contents[0]["start_time_millis"] != 0
        ):
            raise ValueError("Không hỗ trợ luồng mã hóa, nhiều phần hoặc có độ lệch đầu tập.")
        content = contents[0]
        profiles = content["profiles"]
        video = [p for p in profiles if p.get("video_codec", "").startswith("avc1")]
        audio = [p for p in profiles if p.get("audio_codec", "").startswith("mp4a")]
        if not video or not audio:
            raise ValueError("Tập thiếu bản H.264 hoặc AAC.")
        tracks = (
            max(video, key=lambda p: (p["video_height"], p["video_bitrate"])),
            max(audio, key=lambda p: p["audio_bitrate"]),
        )
        duration = content["end_time_millis"]
        step = content["segment_length"]
        if not all(isinstance(v, int) and v > 0 for v in (duration, step)):
            raise ValueError("Thời lượng tập không hợp lệ.")
        if entity.get("duration") and duration < entity["duration"] - 2000:
            raise ValueError("Spotify chỉ cung cấp một phần của tập này.")
        return Episode(code, entity.get("title") or code, manifest, tracks, duration, step)
    except (KeyError, TypeError, IndexError, AttributeError, json.JSONDecodeError) as exc:
        raise ValueError("Dữ liệu tập Spotify đã thay đổi hoặc chưa có video.") from exc


def retrieve(bases, path, marker):
    for base in bases:
        try:
            blob = fetch(base + path)
        except ValueError:
            continue
        if marker in blob[:512]:
            return blob
    raise ValueError("Không tải được dữ liệu hợp lệ từ máy chủ Spotify.")


def write_tracks(ep, folder, progress):
    manifest = ep.manifest

    def fragment(job):
        idx, t = job
        profile = ep.tracks[idx]
        template = manifest["initialization_template" if t < 0 else "segment_template"]
        path = (
            template.replace("{{profile_id}}", str(profile["id"]))
            .replace("{{segment_timestamp}}", str(t))
            .replace("{{file_type}}", profile["file_type"])
        )
        try:
            return idx, retrieve(manifest["base_urls"], path, b"ftyp" if t < 0 else b"moof")
        except ValueError as exc:
            raise ValueError(f"Lỗi tải đoạn Spotify ở giây {max(0, t)}. Thử lại sau.") from exc

    stamps = [-1, *range(0, (ep.milliseconds + 999) // 1000, ep.segment)]
    jobs = [(idx, t) for t in stamps for idx in (0, 1)]
    # Consume responses in timestamp order. Cap in-flight buffers even for long episodes.
    with (
        (folder / "video.mp4").open("xb") as v,
        (folder / "audio.mp4").open("xb") as a,
        ThreadPoolExecutor(max_workers=6) as pool,
    ):
        for i in range(0, len(jobs), 24):
            batch = jobs[i : i + 24]
            for idx, blob in pool.map(fragment, batch):
                (v, a)[idx].write(blob)
            progress(
                f"Spotify · {ep.tracks[0]['video_height']}p · {(i + len(batch)) * 100 // len(jobs)}%"
            )


def save_subtitles(ep, folder, progress):
    manifest = ep.manifest
    codes = manifest.get("subtitle_language_codes") or []
    tracks = {}
    for lang in dict.fromkeys(c for c in codes if isinstance(c, str)):
        if lang.casefold() in {k.casefold() for k in tracks} or not re.fullmatch(
            r"[a-zA-Z0-9_-]{1,32}", lang
        ):
            continue
        try:
            path = manifest["subtitle_template"].replace("{{language_code}}", lang)
            data = retrieve(manifest["subtitle_base_urls"], path, b"WEBVTT")
            sub = sp.run(
                [
                    "ffmpeg",
                    "-nostdin",
                    "-v",
                    "error",
                    "-f",
                    "webvtt",
                    "-i",
                    "pipe:0",
                    "-map",
                    "0:s:0",
                    "-f",
                    "srt",
                    "pipe:1",
                ],
                input=data,
                capture_output=True,
                check=True,
            )
            if b" --> " not in sub.stdout:
                raise ValueError("Phụ đề rỗng")
            file = folder / f"input.{lang}.srt"
            file.write_bytes(sub.stdout)
            tracks[lang] = file.name
        except (KeyError, TypeError, ValueError, sp.CalledProcessError):
            progress(f"Không lấy được phụ đề {lang}. Vẫn giữ video.")
    return tracks


def validate_mp4(path, expected):
    raw = sp.check_output(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(path)])
    streams = json.loads(raw)["streams"]
    for kind, codec in (("video", "h264"), ("audio", "aac")):
        item = next((s for s in streams if s["codec_type"] == kind), None)
        if (
            not item
            or item["codec_name"] != codec
            or abs(float(item.get("duration", 0)) - expected) > 1
        ):
            raise ValueError("Video Spotify chưa đủ thời lượng hoặc thiếu hình/tiếng.")


def download(url, folder, progress=print):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / "input.mp4"
    if target.exists() or (folder / "source.json").exists():
        raise FileExistsError("Thư mục đã có nguồn. Dùng MP4 đã tải hoặc chọn thư mục mới.")
    progress("Đang kiểm tra tập Spotify")
    ep = inspect(url)
    progress(ep.title)
    with tempfile.TemporaryDirectory(dir=folder) as td:
        temp = Path(td)
        write_tracks(ep, temp, progress)
        result = temp / target.name
        sp.run(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-xerror",
                "-i",
                str(temp / "video.mp4"),
                "-i",
                str(temp / "audio.mp4"),
                "-map",
                "0:v:0",
                "-map",
                "1:a:0",
                "-c",
                "copy",
                "-movflags",
                "+faststart",
                "-metadata",
                "title=" + ep.title,
                "-metadata",
                "comment=" + ep.url,
                str(result),
            ],
            check=True,
        )
        validate_mp4(result, ep.milliseconds / 1000)
        subs = save_subtitles(ep, temp, progress)
        meta = dict(
            provider="spotify",
            url=ep.url,
            title=ep.title,
            height=ep.tracks[0]["video_height"],
            seconds=ep.milliseconds / 1000,
            subtitles=subs,
        )
        (temp / "source.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf8"
        )
        files = [*subs.values(), "source.json", target.name]
        if any((folder / name).exists() for name in files):
            raise FileExistsError("Không ghi đè tệp nguồn đã có.")
        for name in files:
            (temp / name).rename(folder / name)
    progress(f"Đã tải MP4 và {len(subs)} bản phụ đề.")
    return target, meta


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser(description="Liệt kê các tập công khai trên trang kênh Spotify")
    p.add_argument("show")
    for title, link in episodes(p.parse_args().show):
        print(link, title, sep="\t")
