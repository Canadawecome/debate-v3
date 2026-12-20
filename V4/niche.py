"""Reference-set statistics. Never infer hook/ending labels from video titles."""

import csv
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

OPEN = {
    "counter": "Phản đòn",
    "question": "Gợi tò mò",
    "clash": "Ngắt lời / chất vấn",
    "claim": "Nêu lập trường",
    "number": "Dẫn số liệu",
    "story": "Dẫn chuyện",
}
END = {
    "counter": "Phản bác",
    "question": "Câu hỏi bỏ ngỏ",
    "clash": "Tranh luận tiếp",
    "claim": "Chốt quan điểm",
    "number": "Chốt bằng dữ kiện",
    "story": "Hạ nhịp",
    "reaction": "Phản ứng hình ảnh",
}


def classify(text, last=False):
    s = " " + text.lower().replace("’", "'").strip()
    if not last:
        s = " " + re.split(r"(?<=[.?!])\s+", s.strip())[0]
        if "?" in s and not re.match(r" (hold on|wait|let me|can i finish)", s):
            return "question"
        if re.match(
            r" (i think|i believe|i would|i want|the truth|the fact|there is|there are|if you|we have|we need|they have|he is|they are|i'm telling|it is|it's a|israel|america|russia|donald trump|kamala harris|this is)",
            s,
        ):
            return "claim"
    if last and s.endswith("?"):
        return "question"
    if re.search(
        r"\b(let me finish|interrupt|hang on|answer (my|the)|hold on|wait a|excuse me|can i finish|shut up|stop|one second|let me speak)\b",
        s,
    ):
        return "clash"
    if re.search(
        r"\b(you (just |never |didn't |did |have |keep )?(said|say|tell|told|claim|argue|suggest|admit)|hypocri\w*|double standard|disagree|wrong|false|lie|lying|ridiculous|nonsense|not true|that's not|i didn't|you don't|you can't|you haven't|you are not|yet you|on the contrary)\b",
        s,
    ) or re.match(r"^ no[,!.]", s):
        return "counter"
    if "?" in s or re.search(
        r"\b(why|how come|what if|how can|are you|would you|do you|did you|have you|can you|what about)\b",
        s,
    ):
        return "question"
    if re.search(r"\b\d|\bpercent|\bmillion|\bthousand", s):
        return "number"
    if last or re.search(
        r"\b(never|always|fact|truth|right|atrocit\w+|genocide|racist|crazy|killed|innocent|must|worst|illegal|immoral|exactly|obviously|absolutely|terrorist\w*)\b",
        s,
    ):
        return "claim"
    return "story"


def num(v):
    try:
        return max(0.0, float(str(v).replace(",", "").rstrip("x×")))
    except (ValueError, TypeError):
        return 0.0


def summary(rs):
    return dict(
        n=len(rs),
        channels=len({r["channel"].strip().casefold() for r in rs}),
        hook=dict(Counter(r["hook_type"] for r in rs)),
        end=dict(Counter(r["end_type"] for r in rs)),
        pair=dict(Counter(r["hook_type"] + "|" + r["end_type"] for r in rs)),
        replay=dict(Counter(r.get("replay") or "unknown" for r in rs)),
    )


DEFAULT_PROFILE = Path(__file__).resolve().with_name("debate-profile.json")


def learn(file=None):
    if file and Path(file).resolve() == DEFAULT_PROFILE:
        return json.loads(DEFAULT_PROFILE.read_text(encoding="utf8"))
    from urllib.parse import parse_qs, urlsplit

    seen = set()
    groups = defaultdict(list)
    excluded = []
    if file:
        with Path(file).open(encoding="utf-8-sig", newline="") as f:
            raw = json.load(f) if Path(file).suffix.lower() == ".json" else list(csv.DictReader(f))
        for r in raw:
            url = r.get("url", "").strip()
            u = urlsplit(url)
            if u.scheme != "https":
                continue
            if u.hostname in ("www.tiktok.com", "tiktok.com", "m.tiktok.com"):
                m = re.fullmatch(r"/@[\w.-]+/video/(\d{15,22})/?", u.path)
                if m is None:
                    continue
                platform = "TikTok"
                ident = m[1]
            elif u.hostname in ("youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"):
                ident = (parse_qs(u.query).get("v") or [u.path.rstrip("/").split("/")[-1]])[0]
                if not re.fullmatch(r"[\w-]{11}", ident):
                    continue
                platform = "YouTube"
            else:
                continue
            if (platform, ident) in seen or not r.get("channel"):
                continue
            seen.add((platform, ident))
            if str(r.get("include", 1)).lower() in ("0", "no", "false"):
                excluded.append(dict(url=url, note=r.get("note", ""), platform=platform))
                continue
            h = r.get("hook_type") or (classify(r["opening"]) if r.get("opening") else "")
            e = r.get("end_type") or (classify(r["closing"], True) if r.get("closing") else "")
            if h not in OPEN or e not in END:
                continue
            keep = {
                k: r[k]
                for k in (
                    "title",
                    "channel",
                    "views",
                    "vph",
                    "outlier",
                    "date",
                    "duration",
                    "note",
                    "replay",
                )
                if k in r
            }
            groups[platform].append(dict(keep, url=url, platform=platform, hook_type=h, end_type=e))
    # Percentile rank is computed inside each platform. Never mix raw VPH and TikTok ratios.
    weights = {"outlier": 0.45, "vph": 0.35, "views": 0.20}
    for key, rs in groups.items():
        fields = [k for k in weights if sum(num(r.get(k)) > 0 for r in rs) >= 0.8 * len(rs)]
        for r in rs:
            r["priority"] = round(
                sum(
                    weights[k] * sum(num(z.get(k)) < num(r.get(k)) for z in rs)
                    for k in fields
                    if num(r.get(k)) > 0
                )
                / len(rs),
                4,
            )
        rs.sort(key=lambda r: -r["priority"])
    ordered = [r for pair in __import__("itertools").zip_longest(*groups.values()) for r in pair if r]

    def uncertain(x):
        z = sorted(x.values(), reverse=True) + [0, 0]
        return z[0] < 7 or z[0] - z[1] < 3

    first = summary(ordered[:20])
    expand = uncertain(first["hook"]) or uncertain(first["end"]) or len(groups) > 1
    rows = ordered[: 50 if expand else 20]
    platforms = {}
    for k in groups:
        rs = [r for r in rows if r["platform"] == k]
        platforms[k] = dict(
            **summary(rs), target=summary([r for r in rs if 61 <= num(r.get("duration")) <= 89])
        )
    return dict(**summary(rows), platforms=platforms, examples=rows, expand=expand, excluded=excluded)


def fit(profile, h, e):
    if not profile["n"]:
        return None
    if profile.get("platforms"):
        scores = []
        for p in profile["platforms"].values():
            base = fit(p, h, e)
            if p["target"]["n"] >= 8:
                base = 0.65 * base + 0.35 * fit(p["target"], h, e)
            scores.append(base)
        return sum(scores) / len(scores)

    def rel(x, k):
        return (1 + x.get(k, 0)) / (1 + max(x.values(), default=0))

    a = rel(profile["hook"], h)
    b = rel(profile["end"], e)
    pairs = {k.split("|")[1]: v for k, v in profile["pair"].items() if k.startswith(h + "|")}
    n = sum(pairs.values())
    c = (n * rel(pairs, e) + 5 * b) / (n + 5)
    return 0.45 * a + 0.3 * b + 0.25 * c


def grade(x):
    return next(
        k for k, cut in [("S+", 96), ("S", 91), ("A", 80), ("B", 70), ("C", 60), ("D", 0)] if x >= cut
    )
