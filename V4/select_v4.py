"""Find self-contained 61–89 s exchanges. Times live on a 25 Hz cut grid."""

import bisect
import collections
import itertools
import json
import re

import numpy as np
from niche import END, OPEN, classify, fit, grade

MAXIMA = [25, 15, 15, 15, 10, 10, 5, 5]
CRITERIA = [
    "Hook",
    "Khớp ngách",
    "Diễn biến",
    "Câu kết",
    "Phản ứng",
    "Gợi tranh luận",
    "Liền mạch",
    "Kỹ thuật",
]


def clip(x):
    return float(min(1, max(0, x)))


def grid(t):
    return round(t * 25) / 25


def stamp(t):
    return f"{int(t // 60):02}:{int(t % 60):02}"


def cleaned(s):
    return re.sub(r"[^a-z0-9']+", " ", s.lower().replace("’", "'")).strip()


stop = set(
    "also and because have about been were would could that their there people then want this those them they have from with ever like more some much what where when which your into doing being think over right know just really going thing that's yourself than will don't doesn't you're mean let's these okay said only that's very well make take even didn't there we're actually".split()
)


def terms(s):
    return {x for x in cleaned(s).split() if len(x) >= 4 and x not in stop}


def load(d):
    words = []
    for line in (d / "speech.jsonl").read_text(encoding="utf8").splitlines():
        for a, b, s, c in json.loads(line):
            if b > a and (not words or a >= words[-1][0]):
                words.append([a, b, s, c])
    return words


def score(rows, shots, power, profile, count=28, lo=0, hi=1e8):
    w = [r for r in rows if lo <= r[0] and r[1] <= hi]
    if not w:
        return []
    lens = len(w)
    punct = lambda s: bool(re.search(r'[?!.]["”’]*$', s)) and not s.endswith("...")
    txt = lambda i, j: re.sub(r" (?=[,%])", "", " ".join(r[2] for r in w[i:j]))

    def gap(i):
        return max(0, w[i][0] - w[i - 1][1]) if 0 < i < lens else 0.6

    bounds = [i for i in range(1, lens) if punct(w[i - 1][2]) or gap(i) > 0.34]
    start = lambda i: grid(max(0, w[i][0] - min(0.095, gap(i) * 0.47)))
    end = lambda i: grid(w[i - 1][1] + min(0.19, gap(i) * 0.47))

    def starts_ok(i):
        return not re.match(
            r"^(and|or|so that|as|because|which|whereas|if you will|then|than|of|that the|for the|to the)\b",
            cleaned(w[i][2]),
        )

    starts = [
        i
        for i in [0] + bounds
        if (w[i][2][:1].isupper() or gap(i) >= 0.48) and starts_ok(i) and not w[i][2].startswith("...")
    ]
    ends = [i for i in bounds + [lens] if punct(w[i - 1][2]) and len(cleaned(w[i - 1][2])) > 0]
    amp = np.array(power, dtype=float)
    norm = np.percentile(amp, 85) + 1e-6

    def energy(a, b):
        ar = amp[int(a * 10) : int(b * 10)]
        return clip(np.mean(ar) / norm) if len(ar) else 0.0

    # Face-region variation is measured only on continuous tracks.
    visual = []
    for diff, faces in shots:
        changes = [f[3] for f in faces if f[3] is not None and diff < 26]
        visual.append(
            [
                float(len(faces) > 0),
                float(len(faces) > 1),
                clip(max(changes, default=0) / 22),
                int(diff > 22),
                clip(max([f[2] for f in faces] or [0]) / 90),
            ]
        )
    visual = np.array(visual)
    triggers = r"\b(why|how|answer|disagree|condemn|what about|can i|do you|would you|are you|you don't|wrong|evidence|admit|isn't|didn't|really|exactly|let me|but|no|hold on|you said|you just|actually|never|agree|yes or no|not true)\b"

    def hits(s):
        return len(re.findall(triggers, s.lower()))

    def repeated(s):
        x = cleaned(s).split()
        return sum(
            1
            for j in range(1, len(x))
            if x[j] == x[j - 1] or (j > 2 and x[j - 3 : j - 1] == x[j - 1 : j + 1])
        )

    def direct(s):
        return bool(
            re.search(
                r"\b(you said|you just|why|what about|how do|do you|can you|why not|why did|you don't|you can't|you wouldn't|answer|you think|you say|you have|wrong|truth|i disagree|you claim|you believe|you know that|what do|where did|when did|how many|what are)\b",
                s.lower(),
            )
        )

    hooks = []
    for i in starts:
        a = start(i)
        for j in itertools.islice(ends, bisect.bisect_right(ends, i), None):
            b = end(j)
            if b - a > 9.96:
                break
            if b - a < 5.03 or j - i < 7:
                continue
            s = txt(i, j)
            k = classify(s)
            first = txt(i, min(j, i + 10))
            punch = {
                "counter": 0.93,
                "clash": 0.98,
                "question": 0.86,
                "claim": 0.69,
                "number": 0.61,
                "story": 0.28,
            }[k]
            strength = (
                0.38 * punch
                + 0.24 * clip((hits(first) + int("?" in first)) / 2)
                + 0.14 * clip(len(terms(s)) / 5)
                + 0.14 * energy(a, b)
                + 0.10 * clip(1 - abs(b - a - 7) / 4)
            )
            clarity = clip((np.mean([x[3] for x in w[i:j]]) - 0.63) / 0.30)
            if k == "claim" and ("?" in s or hits(s) > 1):
                strength += 0.105
            if k == "claim" and len(terms(s)) >= 4 and clarity > 0.68:
                strength += 0.08
            strength = (
                0.68 * strength + 0.15 * clarity + 0.10 * direct(first) + 0.07 * int(11 <= j - i <= 29)
            )
            strength -= min(0.25, 0.065 * repeated(s)) + 0.08 * int(not w[i][2][:1].isupper())
            if gap(i) > 0.12:
                strength += 0.025
            if w[i][3] < 0.45 or len(terms(s)) < 2:
                strength -= 0.15
            if len(s.split()) > 34:
                strength -= 0.13
            if re.match(r"^(thank you|okay|yeah|well|um|sorry|i mean|right)[,. ]", s.lower()):
                strength -= 0.09
            hooks.append((i, j, a, b, k, clip(strength), s, terms(s)))
    token_index = collections.defaultdict(list)
    for q, r in enumerate(w):
        for term in terms(r[2]):
            token_index[term].append(q)

    def common(keywords, i, u, v, j):
        n = 0
        for key in keywords:
            a = token_index[key]
            if bisect.bisect_left(a, u) > bisect.bisect_left(a, i) or bisect.bisect_left(
                a, j
            ) > bisect.bisect_left(a, v):
                n += 1
        return n

    known = sum(profile["replay"].get(k, 0) for k in ("yes", "no")) if "replay" in profile else 0
    replay_fee = 1.65 if known < 10 else 5.0 - 3.5 * profile["replay"].get("yes", 0) / known
    hidx = [h[0] for h in hooks]
    options = []
    tested = 0
    fitmap = {(k, e): fit(profile, k, e) for k in OPEN for e in END}
    for counter, i in enumerate(starts):
        if counter % 200 == 0:
            print("Boundary", counter, len(starts), flush=True)
        a = start(i)
        near = hooks[bisect.bisect_left(hidx, i) : bisect.bisect_right(hidx, i + 440)]
        near = [h for h in near if h[0] == i or 12 <= h[2] - a <= 71]
        if not near:
            continue
        for j in itertools.islice(ends, bisect.bisect_right(ends, i), None):
            b = end(j)
            if b - a < 51.2:
                continue
            if b - a > 88.92:
                break
            if j - i < 85:
                continue
            body = txt(i, j)
            if len(terms(body)) < 13 or max(gap(q) for q in range(i + 1, j)) > 4.5:
                continue
            prev = bisect.bisect_left(bounds, j)
            ei = bounds[prev - 1] if prev else i
            if end(j) - start(ei) > 10:
                ei = max(i, j - 24)
            last = txt(ei, j)
            tail = txt(max(i, j - 18), j)
            if cleaned(last) in (
                "okay",
                "right",
                "yes",
                "no",
                "yeah",
                "thank you",
                "sure",
                "i mean",
                "exactly",
            ):
                continue
            kind = classify(last, True)
            # Use the last complete exchange, never end mid-word for a cliffhanger.
            opposition = re.search(
                r"\b(you (just|literally|keep|used to|should|said|say)|i disagree|not true|that's not|opposite|inconsistent|no,|actually|incorrect|doesn't|can't|wrong)\b",
                last.lower(),
            )
            if kind == "claim" and opposition:
                kind = "counter"
            if re.search(
                r"^((but|and) )?you (and i|know that|know the|have two|would agree)|^we agree",
                last.lower(),
            ):
                kind = "claim"
            # An unresolved exchange is a brisk reply followed immediately by another turn.
            backforth = (
                gap(j) < 0.12
                and 3 <= len(last.split()) <= 14
                and hits(tail) >= 2
                and (tail.count("?") >= 1 or tail.count(".") >= 3)
                and (
                    j < lens
                    and cleaned(w[j][2])
                    in {"no", "but", "what", "that", "so", "how", "well", "you", "hold", "why", "i"}
                )
            )
            if backforth and kind not in ("question", "number"):
                kind = "clash"
            if len(terms(last)) < 1 or len(last.split()) < 3:
                continue
            if re.search(
                r"\b(let me (come|go) back|time's nearly up|can i please ask|move on|let me try to)\b",
                last.lower(),
            ):
                continue
            vis = visual[int(2 * a) : int(2 * b)]
            if not len(vis):
                continue
            present, duo, motion, cuts, size = vis.mean(0)
            conf = float(np.mean([r[3] for r in w[i:j]]))
            # An open question, an explicit rebuttal or a stand-alone conclusion.
            resolution = (
                0.98
                if last.endswith("?") and direct(last)
                else 0.81
                if last.endswith("?") or kind == "counter"
                else 0.65
                if kind == "number"
                else 0.43
            )
            if kind == "clash":
                resolution = 0.8
            full = 0.08 if last[:1].isupper() else 0.0
            endrate = clip(
                0.08
                + 0.31 * resolution
                + 0.16 * clip(len(terms(last)) / 5)
                + 0.16 * clip(gap(j) / 0.37)
                + 0.1 * energy(max(a, b - 4), b)
                + full
                + 0.11 * int(4 <= len(last.split()) <= 20)
                - 0.07 * repeated(last)
            )
            if re.search(
                r"\b(and|the|for|but|of|to|your|a|they|if|that|or|with|in|by|because)[.?!]$",
                last.lower(),
            ):
                continue
            if np.mean([z[3] for z in w[ei:j]]) < 0.71:
                endrate *= 0.74
            if re.search(r"^(well|okay|i mean|hold on|yeah|right|so|let me|thank you)\b", last.lower()):
                endrate *= 0.75
            density = 70 / (b - a)
            kwords = re.findall(r"[a-z']+", body.lower())
            fresh = len(set(kwords)) / max(1, len(kwords))
            bodyrate = clip(
                0.16
                + 0.16 * clip(hits(body) * density / 24)
                + 0.16 * clip(body.count("?") * density / 8)
                + 0.18 * clip(cuts * 7)
                + 0.18 * clip(len(terms(body)) * density / 53)
                + 0.16 * clip((fresh - 0.32) / 0.25)
                - 0.011 * min(10, repeated(body))
            )
            react = clip(0.6 * motion + 0.24 * clip(duo * 2) + 0.16 * present)
            comments = clip(
                0.12
                + 0.29 * clip(body.count("?") * density / 9)
                + 0.22 * clip(hits(body) * density / 25)
                + 0.20 * clip(len(re.findall(r"\b(you|your)\b", body.lower())) * density / 20)
                + 0.17 * int(direct(tail))
            )
            tech = clip(0.38 * conf + 0.22 * size + 0.22 * present + 0.18 * clip(energy(a, b) * 1.8))

            candidates = []
            for u, v, x, y, k, hstr, opening, keywords in near:
                cold = u != i
                dur = grid(b - a + (y - x if cold else 0))
                if not 61.08 <= dur <= 88.92 or y > b - (3 if cold else 0):
                    continue
                if cold and not keywords:
                    continue
                relevance = (
                    1
                    if not cold
                    else clip(common(keywords, i, u, v, j) / max(1, min(3, len(keywords))))
                )
                if cold and (relevance < 0.48 or hstr < 0.76):
                    continue
                link = clip(
                    0.45
                    + 0.34 * relevance
                    + 0.13 * int(punct(w[i - 1][2]) if i else True)
                    + 0.08 * int(not cold)
                )
                match = fitmap[k, kind]
                factors = [hstr, match, bodyrate, endrate, react, comments, link, tech]
                pts = [
                    round(float(n * z), 1) if z is not None else None for n, z in zip(MAXIMA, factors)
                ]
                raw = sum(z for z in pts if z is not None)
                maximum = 100 if match is not None else 85
                final = round(raw * 100 / maximum)
                utility = (
                    raw * 100 / maximum
                    + 0.6 * (65 <= dur <= 80)
                    - replay_fee * cold
                    - 0.9 * int(x - a > 55)
                )
                tested += 1
                candidates.append(
                    (
                        utility,
                        dict(
                            start=a,
                            end=b,
                            seconds=dur,
                            hook=[x, y] if cold else [a, y],
                            cold=cold,
                            hook_type=k,
                            end_type=kind,
                            closing=[start(ei), b],
                            opening=opening,
                            ending=last,
                            parts=([[x, y]] if cold else []) + [[a, b]],
                            score=final,
                            grade=grade(final),
                            points=pts,
                            confidence=round(conf, 3),
                            duo=round(float(duo), 3),
                            text=body,
                        ),
                    )
                )
            if candidates:
                options.append(max(candidates, key=lambda c: c[0]))
    print("Hooks", len(hooks), "combinations", tested, "windows", len(options), flush=True)
    if not options:
        return []
    # Weighted interval scheduling with a cardinality constraint.
    options.sort(key=lambda c: c[1]["end"])
    ends = [r["end"] for _, r in options]
    n = len(ends)
    pred = [bisect.bisect_right(ends, r["start"]) for _, r in options]
    dp = np.full((count + 1, n + 1), -np.inf)
    dp[0] = 0
    take = np.zeros_like(dp, bool)
    for k in range(1, count + 1):
        for q, (value, r) in enumerate(options, 1):
            val = dp[k - 1, pred[q - 1]] + value
            take[k, q] = val > dp[k, q - 1]
            dp[k, q] = max(val, dp[k, q - 1])
    q = n
    k = max(i for i in range(count + 1) if np.isfinite(dp[i, q]))
    best = []
    while k:
        if take[k, q]:
            best.append(options[q - 1][1])
            q = pred[q - 1]
            k -= 1
        else:
            q -= 1
    best.sort(key=lambda v: (-v["score"], -v["points"][0]))
    for i, r in enumerate(best, 1):
        r["rank"] = i
        r["tested"] = tested
        r["id"] = (
            f"{round(r['start'] * 25)}-{round(r['end'] * 25)}-{round(r['hook'][0] * 25)}-{round(r['hook'][1] * 25)}"
        )
    return best
