"""Render selected V4 ranks without transcribing or choosing clips again."""

import argparse
import hashlib
import html
import json
import subprocess as sp
import tempfile
import time
from pathlib import Path

import cv2 as cv
import numpy as np
from adaptive import FPS, FaceModels, reference, scan, spans, track
from compositor import Panel
from media import encode, encoder, prepare, timeline, verify


def choose(rows, ranks="", minimum=0):
    requested = set()
    for item in ranks.split(",") if ranks.strip() else []:
        if not item.strip().isdecimal():
            raise ValueError("Nhập số thứ tự, ví dụ 1,2,6.")
        requested.add(int(item))
    available = {r["rank"] for r in rows}
    if requested - available:
        raise ValueError(f"Không có hạng {sorted(requested - available)} trong bảng.")
    result = [r for r in rows if (not requested or r["rank"] in requested) and r["score"] >= minimum]
    if not result:
        raise ValueError("Không còn clip sau khi lọc hạng và điểm.")
    return result


def load_ranking(source, ranking):
    ranking = Path(ranking)
    expected = ranking.with_name("source.sha256").read_text().strip()
    with Path(source).open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
            raise ValueError("Video gốc không khớp với bảng điểm này.")
    data = json.loads(ranking.read_text(encoding="utf-8-sig"))
    for row in data["rows"]:
        if not 61 <= row["seconds"] <= 89 or not isinstance(row["rank"], int) or row["rank"] < 1:
            raise ValueError("Bảng điểm có hạng hoặc thời lượng không hợp lệ.")
        timeline(row)
    return data


def summary(path):
    visible = np.isfinite(path[:, 1, 0])
    return dict(
        frames=len(path),
        circle_frames=int(visible.sum()),
        circle_seconds=round(visible.sum() / FPS, 2),
        circle_intervals=[[a / FPS, b / FPS] for a, b in spans(visible)],
        wide_frames=int(np.isnan(path[:, 0, 0]).sum()),
    )


def gallery(destination, rows, failed):
    page = [
        """<!doctype html><html lang="vi"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1"><title>Debate V4 · Bản dọc</title>
    <style>body{max-width:1300px;margin:auto;padding:32px 5vw;background:#11181c;color:#f4f4ef;font:16px/1.45 'Segoe UI',sans-serif}
    main{display:grid;gap:24px;grid-template-columns:repeat(auto-fit,minmax(min(100%,305px),1fr))}
    article{max-width:400px;padding-top:16px;border-top:1px solid #596568}h2{font-size:18px}video{width:100%;aspect-ratio:9/16;background:black;border-radius:12px}
    a,button{color:#9de2be}button{background:#1c2d31;border:1px solid #405358;padding:6px 10px;cursor:pointer;border-radius:6px;margin:3px}
    p{color:#b7c4ca}</style><h1>Debate V4 · Bản dọc</h1>
    <p>Chọn một mốc dưới video để xem phản ứng của cả hai. Vòng tròn được ẩn khi thiếu góc quay phù hợp.</p><main>"""
    ]
    for r in rows:
        marks = [a for a, b in r["circle_intervals"] if b - a >= 0.4][:8]
        buttons = "".join(
            f'<button data-time="{a}">{int(a) // 60:02}:{int(a) % 60:02}</button>' for a in marks
        )
        page.append(f"""<article><video controls preload="metadata" playsinline src="{r["file"]}"></video>
        <h2>#{r["rank"]:02}　{html.escape(r["title"])}</h2>
        <p>{r["seconds"]:.2f} s · Vòng tròn {r["circle_seconds"]:.2f} s</p>
        {buttons}<p><a href="{r["file"]}">Mở MP4 ↗</a></p></article>""")
    page.append("</main>")
    for rank, reason in failed.items():
        page.append(f"<p>#{rank} · {html.escape(reason)}</p>")
    page.append("""<script>const videos=document.querySelectorAll('video');
    videos.forEach(v=>v.onplay=()=>videos.forEach(other=>{if(other!==v)other.pause()}));
    document.querySelectorAll('button').forEach(b=>b.onclick=()=>{
    const v=b.closest('article').querySelector('video');v.currentTime=Number(b.dataset.time);v.play()})</script></html>""")
    (destination / "Xem-doc.html").write_text("".join(page), encoding="utf8")


def render_batch(
    source, destination, rows, side=0, ultra=False, strict=False, cpu=False, ai=True, progress=print
):
    """One identity anchor per batch. Save completed files even if another rank fails."""
    destination.mkdir(parents=True, exist_ok=False)
    cv.setNumThreads(3)
    detector = FaceModels()
    anchor = None
    model = None
    if ultra and ai and not cpu:
        try:
            from superres import load_ai

            model = load_ai()
        except (ImportError, RuntimeError, ValueError, OSError) as exc:
            progress(f"Không chạy được SPAN. Dùng nội suy 4K. {exc}")
    codec = encoder(cpu)
    results = []
    failed = {}
    for r in rows:
        rank = r["rank"]
        name = f"Clip-{rank:02d}"
        progress(f"#{rank:02d} · Chuẩn bị hình và tiếng")
        try:
            with tempfile.TemporaryDirectory(dir=destination) as temp:
                tmp = Path(temp)
                video, audio, gain = prepare(source, r, tmp)
                progress(f"#{rank:02d} · Đối chiếu khuôn mặt")
                parts = timeline(r)
                shots = scan(video, detector, [parts[0][1]] if len(parts) > 1 else [])
                if anchor is None:
                    found = reference(shots)
                    if found is not None:
                        anchor = found[0]
                        sample = found[1] / FPS
                        (destination / "anchor.json").write_text(
                            json.dumps(dict(rank=rank, at=sample, side=side)), encoding="utf8"
                        )
                        progress(f"Khóa mặt tại #{rank:02d} · {sample:.2f}s")
                path, starts = track(shots, anchor, side)
                if len(path) != round(r["seconds"] * FPS):
                    raise ValueError("Không đọc đủ hình của đoạn đã chọn.")
                stats = summary(path)
                if strict and stats["circle_frames"] != len(path):
                    raise ValueError("Chế độ nghiêm ngặt cần đủ hai mặt trong toàn bộ clip.")
                if not stats["circle_frames"]:
                    progress(f"#{rank:02d} · Chưa xác minh được cặp mặt, chỉ dùng khung chính.")
                panel = Panel(path, starts, r["words"], ultra, model)
                target = tmp / (name + ".mp4")

                def notify(text):
                    progress(f"#{rank:02d} · {text}")

                try:
                    encode(panel, video, audio, gain, target, codec, notify)
                except (BrokenPipeError, RuntimeError) as exc:
                    if codec[0] == "libx264":
                        raise
                    progress(f"Chuyển sang CPU sau lỗi mã hóa. {exc}")
                    codec = encoder(True)
                    encode(panel, video, audio, gain, target, codec, notify)
                notify("Kiểm tra hình và tiếng")
                verify(target, panel.size, len(path))
                stats.update(
                    rank=rank,
                    title=str(r["title"]),
                    file=target.name,
                    seconds=r["seconds"],
                    size=panel.size,
                    encoder=codec[0],
                    span=model is not None,
                    gain_db=gain,
                )
                (destination / (name + ".peggy.json")).write_text(
                    json.dumps(panel.cue, ensure_ascii=False, indent=1), encoding="utf8"
                )
                target.rename(destination / target.name)
                results.append(stats)
        except (ValueError, RuntimeError, sp.CalledProcessError, OSError, cv.error) as exc:
            failed[rank] = str(exc)
            progress(f"#{rank:02d} · {exc}")
        (destination / "status.json").write_text(
            json.dumps({"clips": results, "skipped": failed}, ensure_ascii=False, indent=2),
            encoding="utf8",
        )
        gallery(destination, results, failed)
    return results, failed


def render_folder(root, ultra):
    label = "4K" if ultra else "HD"
    return root / "Portrait" / (label + "-" + time.strftime("%Y%m%d-%H%M%S"))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source")
    p.add_argument("ranking", type=Path)
    p.add_argument("--ranks", default="")
    p.add_argument("--minimum", type=int, default=0, choices=range(101), metavar="0-100")
    p.add_argument("--side", choices=["left", "right"], default="left")
    p.add_argument("--quality", choices=["hd", "4k"], default="hd")
    for arg in ("strict", "cpu", "no-ai"):
        p.add_argument("--" + arg, action="store_true")
    opt = p.parse_args()
    from sources import for_ranking

    source = for_ranking(opt.source, opt.ranking.resolve().parent)
    data = load_ranking(source, opt.ranking)
    rows = choose(data["rows"], opt.ranks, opt.minimum)
    ultra = opt.quality == "4k"
    destination = render_folder(opt.ranking.resolve().parent, ultra)
    _, failed = render_batch(
        source,
        destination,
        rows,
        int(opt.side == "right"),
        ultra,
        opt.strict,
        opt.cpu,
        not opt.no_ai,
    )
    print(destination / "Xem-doc.html")
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
