"""Offline debate ranking and review export."""

import argparse
import hashlib
import json
from pathlib import Path

import sources
import speech
from niche import DEFAULT_PROFILE, learn
from publish import feedback, preview, report
from select_v4 import score


def run(opt, progress=print):
    out = opt.out.resolve()
    src, metadata = sources.resolve(opt.source, out, progress)
    if opt.download_only:
        return src
    if metadata.get("seconds", 100) < 61:
        raise ValueError(f"Tập ngắn hơn 61 giây. Video đã lưu tại {src}")

    d = opt.cache.resolve() if opt.cache else out / "analysis"
    out.mkdir(parents=True, exist_ok=True)
    d.mkdir(exist_ok=True, parents=True)
    with src.open("rb") as stream:
        fingerprint = hashlib.file_digest(stream, "sha256").hexdigest()
    if (out / "source.sha256").exists() and (out / "source.sha256").read_text().strip() != fingerprint:
        raise ValueError("Thư mục đã dùng cho nguồn khác.")
    token = d / "source.sha256"
    if token.exists() and token.read_text().strip() != fingerprint:
        raise ValueError("Chọn thư mục mới cho video nguồn khác.")
    token.write_text(fingerprint)
    rows, power, timing = speech.transcript(src, d, opt.srt, opt.fast_srt, opt.no_srt, progress)
    if len(power) < 610:
        raise ValueError("Video cần dài ít nhất 61 giây để chọn clip.")
    import shots as detector

    if not (d / detector.SHOT_CACHE).exists():
        progress("Đang quét góc quay và phản ứng của hai người")
        detector.analyze(src, d)
    shots = json.loads((d / detector.SHOT_CACHE).read_text())
    progress("Đang so sánh và xếp hạng các đoạn")
    profile = learn(opt.refs)
    if opt.refs and profile["n"] < 20:
        raise ValueError(
            "Cần ít nhất 20 video YouTube hoặc TikTok có đủ dữ liệu mở và kết. Kiểm tra tệp tham chiếu."
        )
    best = score(rows, shots, power, profile, opt.count, opt.start, opt.end)
    if not best:
        raise ValueError("Không có đoạn đủ dài và đủ lời thoại.")
    feedback(best, opt.metrics)
    titles = json.loads(opt.titles.read_text(encoding="utf-8-sig")) if opt.titles else {}
    for x in best:
        x["title"] = titles.get(
            x["id"],
            x["opening"][:92].rsplit(" ", 1)[0] + "…" if len(x["opening"]) > 92 else x["opening"],
        )
        x["words"] = []
        offset = 0
        for k, (a, b) in enumerate(x["parts"]):
            x["words"].extend(
                [
                    [round(offset + max(a, u) - a, 3), round(offset + min(b, v) - a, 3), s, k]
                    for u, v, s, c in rows
                    if a <= (u + v) / 2 < b
                ]
            )
            offset += b - a
    assert len(best) <= opt.count and all(
        61 <= r["seconds"] <= 89 and 5 <= r["hook"][1] - r["hook"][0] <= 10 for r in best
    )
    assert all(
        x is y or min(x["end"], y["end"]) <= max(x["start"], y["start"]) for x in best for y in best
    )
    (out / "source.sha256").write_text(fingerprint)
    (out / "cuts.json").write_text(json.dumps(best, ensure_ascii=False), encoding="utf8")
    print("Selected:", len(best), "References:", profile["n"], flush=True)
    if not opt.plan:
        for x in best:
            print("MP4", x["rank"], x["id"], flush=True)
            preview(src, out, x)
    report(
        out,
        best,
        profile,
        opt.name or metadata.get("title") or src.stem,
        opt.link or metadata.get("url", ""),
        timing,
    )
    return out / "Xem-V4.html"


def parser():
    p = argparse.ArgumentParser()
    p.add_argument("source", help="Tệp video, URL YouTube hoặc link tập Spotify")
    p.add_argument("--download-only", action="store_true")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--srt", type=Path)
    mode.add_argument("--no-srt", action="store_true")
    p.add_argument("--fast-srt", action="store_true", help="Dùng SRT và bỏ lượt nhận dạng Whisper")
    p.add_argument("out", type=Path)
    p.add_argument("--count", type=int, default=28, choices=range(1, 31))
    for key in ["cache", "refs", "metrics", "titles"]:
        p.add_argument("--" + key, type=Path)
    p.add_argument("--name")
    p.add_argument("--link", default="")
    p.add_argument("--start", type=float, default=0)
    p.add_argument("--end", type=float, default=1e8)
    p.set_defaults(refs=DEFAULT_PROFILE)
    p.add_argument("--no-refs", dest="refs", action="store_const", const=None)
    p.add_argument("--plan", action="store_true")
    return p


if __name__ == "__main__":
    try:
        print(run(parser().parse_args()))
    except (ValueError, OSError) as exc:
        raise SystemExit(str(exc)) from None
