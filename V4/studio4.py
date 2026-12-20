"""Windows entry point for V4. Keep V3 projects and their history intact."""

import hashlib
import json
import os
import queue
import subprocess as sp
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog as fd
from tkinter import messagebox as mb
from tkinter import ttk
from urllib.parse import urlsplit

import run
from niche import DEFAULT_PROFILE
from publish import HERE, preview, report
from render_v4 import choose, load_ranking, render_batch, render_folder


def obtain(url, dest):
    u = urlsplit(url)
    if u.scheme != "https" or u.hostname not in {
        "youtube.com",
        "www.youtube.com",
        "m.youtube.com",
        "youtu.be",
    }:
        raise ValueError("Chọn tệp video hoặc URL YouTube HTTPS.")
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
            str(dest / "input.%(ext)s"),
            "--",
            url,
        ],
        check=True,
    )
    return next(path for path in dest.glob("input.*") if path.suffix in (".mp4", ".mkv", ".webm"))


def process(raw, refs, hist, n, minimum, choice, side, ranking, ranks, strict, cpu, progress):
    src = Path(raw).resolve()
    if ranking:
        if choice < 2:
            raise ValueError("Chọn dựng dọc HD hoặc 4K để dùng lại bảng điểm.")
        if not src.is_file():
            raise ValueError("Chọn lại đúng tệp video gốc của bảng điểm.")
        dest = Path(ranking).resolve().parent
        data = load_ranking(src, ranking)
    else:
        dest = HERE / time.strftime("Batch-%Y%m%d-%H%M%S")
        dest.mkdir()
        if raw.startswith("https://"):
            progress("Đang tải video YouTube")
            src = obtain(raw, dest)
        if not src.is_file():
            raise FileNotFoundError(raw)
        with src.open("rb") as stream:
            key = hashlib.file_digest(stream, "sha256").hexdigest()
        args = [str(src), str(dest), "--count", str(n), "--cache", str(HERE / "cache" / key), "--plan"]
        args.extend(["--refs", refs] if refs else ["--no-refs"])
        if hist:
            args.extend(["--metrics", hist])
        progress("Đang phân tích lời thoại, góc quay và xếp hạng")
        page = run.run(run.parser().parse_args(args))
        data = json.loads((dest / "ranking.json").read_text(encoding="utf8"))
        if choice == 1:
            os.startfile(page)
            return f"{len(data['rows'])} ứng viên"
    rows = data["rows"]
    try:
        selected = choose(rows, ranks, minimum)
    except ValueError:
        if not ranking:
            os.startfile(page)
        raise
    if not ranking:
        for r in selected:
            progress(f"Bản xem #{r['rank']:02d}")
            preview(src, dest, r, cpu=cpu)
        report(dest, rows, data["niche"], data["title"], data["source"])
        os.startfile(page)
    if choice < 2:
        return f"{len(rows)} ứng viên · {len(selected)} bản xem"
    folder = render_folder(dest, choice == 3)
    completed, failed = render_batch(
        src, folder, selected, side, choice == 3, strict, cpu, progress=progress
    )
    os.startfile(folder / "Xem-doc.html")
    if not completed:
        raise ValueError(next(iter(failed.values())))
    return f"{len(completed)} bản dọc · {len(failed)} bỏ qua · {folder.name}"


def gui():
    win = tk.Tk()
    win.title("Debate V4")
    win.configure(bg="#141921")
    panel = tk.Frame(win, bg="#141921", padx=22, pady=12)
    panel.pack(fill="both", expand=True)

    def label(s, size=11, c="#e8eaf0"):
        tk.Label(panel, text=s, fg=c, bg="#141921", font=("Segoe UI", size), anchor="w").pack(
            fill="x", pady=2
        )

    def field(labeltext, kind):
        label(labeltext)
        line = tk.Frame(panel, bg="#141921")
        line.pack(fill="x")
        v = tk.StringVar()
        ttk.Entry(line, textvariable=v, width=66, font=("Segoe UI", 10)).pack(
            side="left", expand=True, fill="x"
        )

        def choose():
            s = fd.askopenfilename(filetypes=[("Chọn tệp", kind), ("Tất cả", "*.*")])
            if s:
                v.set(s)

        ttk.Button(line, text="Chọn tệp", command=choose).pack(side="left", padx=5)
        return v

    label("DEBATE    /    V4", 20, "#79e4cb")
    label("Xếp hạng clip 61–89 giây  ·  Hook 5–10 giây  ·  Nguồn tiếng Anh", 10)
    video = field("Video gốc hoặc URL YouTube", "*.mp4 *.mkv *.mov *.webm")
    if len(sys.argv) > 1:
        video.set(sys.argv[1])
    previous = field("Dựng lại từ ranking.json · bỏ trống để phân tích mới", "*.json")
    ref = field("YouTube + TikTok · CSV hoặc JSON có nhãn · bỏ trống để chấm thử", "*.csv *.json")
    local = HERE / "vidIQ-50.csv"
    ref.set(str(local if local.exists() else DEFAULT_PROFILE))
    history = field("Số liệu sau 7 ngày (CSV, nếu có)", "*.csv")
    label("Số clip tối đa / Điểm tối thiểu để xuất MP4")
    line = tk.Frame(panel, bg="#141921")
    line.pack(anchor="w")
    count = tk.IntVar(value=28)
    threshold = tk.IntVar(value=0)
    for v, m in [(count, 30), (threshold, 100)]:
        ttk.Spinbox(line, width=10, from_=int(m == 30), to=m, textvariable=v).pack(side="left", padx=4)
    label("Hạng cần xuất · ví dụ 1,2,6 · bỏ trống để lấy tất cả hạng đủ điểm")
    ranks = tk.StringVar()
    ttk.Entry(panel, textvariable=ranks).pack(fill="x")
    label("Xuất video")
    mode = ttk.Combobox(
        panel,
        state="readonly",
        values=[
            "Bản xem 720p · giữ góc máy nguồn",
            "Chỉ lập bảng điểm",
            "Dọc Full HD · Peggy",
            "Dọc 4K · Peggy + SPAN nếu có DirectML",
        ],
    )
    mode.current(0)
    mode.pack(fill="x")
    side = ttk.Combobox(
        panel,
        state="readonly",
        values=["Vòng tròn khóa mặt bên trái lúc lấy mẫu", "Vòng tròn khóa mặt bên phải lúc lấy mẫu"],
    )
    side.current(0)
    side.pack(fill="x", pady=7)
    strict = tk.BooleanVar(value=False)
    cpu = tk.BooleanVar(value=False)
    for option, title in [
        (strict, "Bỏ cả clip nếu thiếu cặp mặt"),
        (cpu, "Chỉ dùng CPU · tắt SPAN và NVENC"),
    ]:
        tk.Checkbutton(
            panel,
            text=title,
            variable=option,
            bg="#141921",
            fg="white",
            selectcolor="#233440",
            activebackground="#141921",
            activeforeground="white",
        ).pack(anchor="w")

    def on_existing(*_):
        if previous.get() and mode.current() < 2:
            mode.current(2)

    previous.trace_add("write", on_existing)
    progress = tk.StringVar(value="Mặc định ẩn vòng tròn khi quay đơn. Giữ đúng thời điểm gốc.")
    msgs = queue.Queue()

    def poll():
        if msgs.empty():
            win.after(400, poll)
            return
        ok, s = msgs.get()
        if ok is None:
            progress.set(s)
            win.after(120, poll)
            return
        btn.config(state="normal")
        progress.set(s if ok else "Chưa hoàn tất")
        if not ok:
            mb.showerror("Debate V4", s)

    def start():
        if not video.get().strip():
            return mb.showerror("V4", "Chọn video nguồn trước.")
        try:
            params = (
                video.get().strip().strip('"'),
                ref.get(),
                history.get(),
                count.get(),
                threshold.get(),
                mode.current(),
                side.current(),
                previous.get().strip().strip('"'),
                ranks.get(),
                strict.get(),
                cpu.get(),
            )
            if not 1 <= params[3] <= 30 or not 0 <= params[4] <= 100:
                raise ValueError()
        except (ValueError, tk.TclError):
            return mb.showerror("V4", "Số clip 1–30, điểm 0–100.")
        btn.config(state="disabled")
        progress.set("Đang xử lý…")

        def worker():
            try:

                def update(text):
                    print(text, flush=True)
                    msgs.put((None, text))

                msgs.put((True, process(*params, progress=update)))
            except Exception as e:
                import traceback

                traceback.print_exc()
                msgs.put((False, str(e)))

        threading.Thread(target=worker).start()
        win.after(400, poll)

    btn = tk.Button(
        panel, text="Chạy V4", font=("Segoe UI", 12, "bold"), bg="#79e4cb", fg="#0c2224", command=start
    )
    btn.pack(fill="x", pady=10)
    tk.Label(
        panel, textvariable=progress, bg="#141921", fg="#c9d2e2", wraplength=540, justify="left"
    ).pack(anchor="w")
    win.mainloop()


if __name__ == "__main__":
    gui()
