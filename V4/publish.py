"""Create local review cuts, a decision list and an offline HTML dashboard."""

import csv
import json
import subprocess as sp
from pathlib import Path

from niche import END, OPEN, fit
from select_v4 import CRITERIA, MAXIMA

HERE = Path(__file__).resolve().parent


def info(p):
    streams = json.loads(
        sp.check_output(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(p)])
    )["streams"]
    v = next(s for s in streams if s["codec_type"] == "video")
    a = next(s for s in streams if s["codec_type"] == "audio")
    return v, a


def preview(source, d, r, cpu=False):
    dest = d / "clips" / (r["id"] + ".mp4")
    dest.parent.mkdir(exist_ok=True)
    if not dest.exists():
        tmp = dest.with_suffix(".tmp.mp4")
        args = []
        filtergraph = []
        names = ""
        for i, (a, b) in enumerate(r["parts"]):
            args += ["-ss", str(a), "-t", str(round(b - a, 4)), "-threads", "3", "-i", str(source)]
            # Preserve both original faces on review copies, including reverse angles.
            filtergraph += [
                f"[{i}:v]fps=25,scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1,setpts=PTS-STARTPTS[v{i}]",
                f"[{i}:a]aresample=48000,atrim=duration={b - a:.4f},asetpts=PTS-STARTPTS,afade=in:d=0.008,afade=out:st={b - a - 0.012:.3f}:d=0.012[a{i}]",
            ]
            names += f"[v{i}][a{i}]"
        filtergraph.append(names + f"concat=n={len(r['parts'])}:v=1:a=1[v][a]")
        engines = [
            ["h264_nvenc", "-preset", "p2", "-rc", "vbr", "-cq", "19", "-b:v", "3300k"],
            ["libx264", "-preset", "veryfast", "-threads", "5", "-crf", "19"],
        ]
        for engine in engines[1:] if cpu else engines:
            proc = sp.run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-y",
                    *args,
                    "-filter_complex_threads",
                    "3",
                    "-filter_complex",
                    ";".join(filtergraph),
                    "-map",
                    "[v]",
                    "-map",
                    "[a]",
                    "-c:v",
                    *engine,
                    "-pix_fmt",
                    "yuv420p",
                    "-c:a",
                    "aac",
                    "-b:a",
                    "160k",
                    "-movflags",
                    "+faststart",
                    "-t",
                    str(r["seconds"]),
                    str(tmp),
                ]
            )
            if proc.returncode == 0:
                break
        proc.check_returncode()
        tmp.replace(dest)
    v, a = info(dest)
    sec = float(v["duration"])
    if not (
        61 <= sec <= 89 and abs(sec - r["seconds"]) < 0.1 and abs(sec - float(a["duration"])) < 0.1
    ):
        raise ValueError(f"Check duration {dest}: {sec}, {r['seconds']}, {a['duration']}")
    r["file"] = "clips/" + dest.name
    jpg = dest.with_suffix(".jpg")
    if not jpg.exists():
        sp.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-ss",
                "2.4",
                "-i",
                str(dest),
                "-vf",
                "scale=480:270",
                "-frames:v",
                "1",
                "-q:v",
                "3",
                str(jpg),
            ],
            check=True,
        )
    r["poster"] = "clips/" + jpg.name


def feedback(rows, measurements):
    # Conservative update from comparable 7-day cohorts. Ignore sparse samples.
    if not measurements:
        return
    from statistics import median

    with Path(measurements).open(encoding="utf-8-sig") as f:
        hist = []
        for item in csv.DictReader(f):
            try:
                if int(item["views"]) < 100 or abs(float(item["hours"]) - 168) > 12:
                    continue
                v = [float(item[k]) for k in ["hold3_pct", "avg_view_pct", "completion_pct"]]
                if not all(0 <= x <= 200 for x in v):
                    continue
                hist.append(
                    (item["hook_type"], item["end_type"], 0.35 * v[0] + 0.35 * v[1] + 0.30 * v[2])
                )
            except (ValueError, KeyError, TypeError):
                continue
    for r in rows:
        boost = 0
        for i, key in enumerate(["hook_type", "end_type"]):
            same = [item[2] for item in hist if item[i] == r[key]]
            rest = [item[2] for item in hist if item[i] != r[key]]
            if min(len(same), len(rest)) >= 4:
                boost += max(-2, min(2, (median(same) - median(rest)) * 0.1))
        from niche import grade

        r["feedback"] = round(boost, 1)
        r["score"] = min(100, max(0, round(r["score"] + boost)))
        r["grade"] = grade(r["score"])
    rows.sort(key=lambda r: -r["score"])
    for i, r in enumerate(rows, 1):
        r["rank"] = i


def safe(s):
    return "'" + s if isinstance(s, str) and s[:1] in ("=", "+", "-", "@") else s


def report(d, rows, profile, title, link="", timing="Whisper"):
    for r in rows:
        phrases = [
            f"{OPEN[r['hook_type']]} trong {r['hook'][1] - r['hook'][0]:.1f} giây",
            END[r["end_type"]].lower() + " ở cuối",
        ]
        if profile["n"]:
            r["platform_match"] = {}
            for platform, sub in profile.get("platforms", {}).items():
                m = sub["pair"].get(r["hook_type"] + "|" + r["end_type"], 0)
                r["platform_match"][platform] = round(
                    15
                    * fit({"n": sub["n"], "platforms": {platform: sub}}, r["hook_type"], r["end_type"]),
                    1,
                )
                phrases.append(f"{platform} có {m}/{sub['n']} mẫu cùng cặp mở–kết")
        parts = [
            (val / maximum, i)
            for i, (val, maximum) in enumerate(zip(r["points"], MAXIMA))
            if val is not None
        ]
        r["reason"] = (
            " · ".join(phrases)
            + ". Mạnh nhất ở mục "
            + CRITERIA[max(parts)[1]].lower()
            + ", thấp nhất ở mục "
            + CRITERIA[min(parts)[1]].lower()
            + "."
        )
    metadata = dict(
        title=title,
        source=link,
        timing=timing,
        rows=rows,
        niche=profile,
        criteria=CRITERIA,
        maxima=MAXIMA,
        opening=OPEN,
        ending=END,
    )
    blob = json.dumps(metadata, ensure_ascii=False, indent=1)
    (d / "ranking.json").write_text(blob, encoding="utf8")
    with (d / "ranking.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "STT",
                "Điểm",
                "Hạng",
                "Giây",
                "Tiêu đề gợi ý",
                "Mở đầu",
                "Kết thúc",
                "Kiểu mở",
                "Kiểu kết",
                "Hook từ",
                "Hook đến",
                "Thân từ",
                "Thân đến",
                "Kết từ",
                "Dựng lại hook",
                "Video",
                *CRITERIA,
                "Hiệu chỉnh",
                "Nhận xét",
                "Hợp YouTube /15",
                "Hợp TikTok /15",
            ]
        )
        for r in rows:
            writer.writerow(
                [
                    r["rank"],
                    r["score"],
                    r["grade"],
                    r["seconds"],
                    safe(r.get("title", "")),
                    safe(r.get("intro_vi", r["opening"])),
                    safe(r.get("end_vi", r["ending"])),
                    OPEN[r["hook_type"]],
                    END[r["end_type"]],
                    *r["hook"],
                    r["start"],
                    r["end"],
                    r["closing"][0],
                    int(r["cold"]),
                    r.get("file", ""),
                    *r["points"],
                    r.get("feedback", 0),
                    r["reason"],
                    *[r.get("platform_match", {}).get(k, "") for k in ["YouTube", "TikTok"]],
                ]
            )
    with (d / "metrics-template.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "clip_id",
                "hook_type",
                "end_type",
                "hours",
                "views",
                "hold3_pct",
                "avg_view_pct",
                "completion_pct",
            ]
        )
        for r in rows:
            writer.writerow([r["id"], r["hook_type"], r["end_type"], 168, "", "", "", ""])
    html = (
        (HERE / "review.html")
        .read_text(encoding="utf8")
        .replace("/*DATA*/", blob.replace("<", r"\u003c"))
    )
    (d / "Xem-V4.html").write_text(html, encoding="utf8")
