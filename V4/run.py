"""Offline debate ranking and review export."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from niche import DEFAULT_PROFILE, learn
from publish import feedback, preview, report
from select_v4 import load, score


def run(opt):
    src = opt.source.resolve()
    out = opt.out.resolve()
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
    if not (d / "speech.ok").exists():
        import speech

        speech.analyze(src, d)
    if not (d / "shots.json").exists():
        import shots

        shots.analyze(src, d)
    rows = load(d)
    shots = json.loads((d / "shots.json").read_text())
    power = np.load(d / "power.npy")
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
    report(out, best, profile, opt.name or src.stem, opt.link)
    return out / "Xem-V4.html"


def parser():
    p = argparse.ArgumentParser()
    p.add_argument("source", type=Path)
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
    print(run(parser().parse_args()))
