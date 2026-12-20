"""Resolve a local file, YouTube URL or public Spotify episode for any V4 entry point."""

import json
import re
import subprocess as sp
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import spotify


def local_metadata(path):
    info = path.with_name("source.json")
    if path.stem == "input" and info.is_file():
        try:
            data = json.loads(info.read_text(encoding="utf8"))
            if isinstance(data, dict) and data.get("provider") in ("spotify", "youtube"):
                return data
        except (ValueError, OSError):
            pass
    return {}


def youtube(url, folder, progress):
    u = urlsplit(url)
    if u.scheme != "https" or u.netloc.lower() not in {
        "youtube.com",
        "www.youtube.com",
        "m.youtube.com",
        "youtu.be",
    }:
        raise ValueError("Chọn tệp video, URL YouTube hoặc link tập Spotify.")
    progress("Đang tải video YouTube")
    sp.run(
        [
            sys.executable,
            "-B",
            "-m",
            "yt_dlp",
            "--ignore-config",
            "--no-playlist",
            "--js-runtimes",
            "deno",
            "-f",
            "bv[height<=1080][vcodec^=avc]+ba/b[height<=1080]",
            "--merge-output-format",
            "mp4",
            "-o",
            str(folder / "input.%(ext)s"),
            "--",
            url,
        ],
        check=True,
    )
    source = next(
        (p for p in folder.glob("input.*") if p.suffix.lower() in (".mp4", ".mkv", ".webm")), None
    )
    if source is None:
        raise FileNotFoundError("Không tìm thấy video sau khi tải YouTube.")
    ident = (parse_qs(u.query).get("v") or [u.path.rstrip("/").split("/")[-1]])[0]
    link = "https://www.youtube.com/watch?v=" + ident if re.fullmatch(r"[\w-]{11}", ident) else ""
    meta = dict(provider="youtube", url=link)
    (folder / "source.json").write_text(json.dumps(meta), encoding="utf8")
    return source, meta


def resolve(raw, folder, progress=print):
    value = str(raw).strip().strip('"')
    if value.startswith(("https://", "spotify:", "http://")):
        folder.mkdir(parents=True, exist_ok=True)
        if (
            any(folder.glob("input.*"))
            or (folder / "source.json").exists()
            or (folder / "source.sha256").exists()
        ):
            raise FileExistsError("Thư mục đã có nguồn. Chọn tệp input đã tải hoặc dùng thư mục mới.")
        if spotify.is_spotify(value):
            return spotify.download(value, folder, progress)
        return youtube(value, folder, progress)
    path = Path(value).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Không tìm thấy tệp {value}")
    return path, local_metadata(path)


def for_ranking(raw, folder):
    """Resolve an already downloaded episode offline. The caller also verifies SHA-256."""
    value = str(raw)
    if spotify.is_spotify(value):
        kind, code = spotify.parse_link(value)
        path = folder / "input.mp4"
        if kind != "episode" or local_metadata(path).get("url") != spotify.EPISODE + code:
            raise ValueError("Link tập không khớp với nguồn đã dùng để chấm điểm.")
    else:
        path = Path(value).resolve()
    if not path.is_file():
        raise FileNotFoundError("Chọn đúng video gốc của bảng điểm.")
    return path
