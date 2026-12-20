"""Windows entry point for V4. Keep V3 projects and their history intact."""

import hashlib
import json
import os
import queue
import sys
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog as fd
from tkinter import messagebox as mb
from tkinter import ttk

import run
import sources
import spotify
from niche import DEFAULT_PROFILE
from publish import HERE, preview, report
from render_v4 import choose, load_ranking, render_batch, render_folder


def process(raw, refs, hist, n, minimum, choice, side, ranking, ranks, strict, cpu, fast, progress):
    if ranking:
        if choice not in (2, 3):
            raise ValueError("Chọn dựng dọc HD hoặc 4K để dùng lại bảng điểm.")
        dest = Path(ranking).resolve().parent
        src = sources.for_ranking(raw, dest)
        data = load_ranking(src, ranking)
    else:
        if choice == 4 and not raw.startswith(("https://", "spotify:")):
            raise ValueError("Chế độ chỉ tải cần link Spotify hoặc YouTube.")
        dest = HERE / datetime.now().strftime("Batch-%Y%m%d-%H%M%S-%f")
        dest.mkdir()
        src, meta = sources.resolve(raw, dest, progress)
        if choice == 4:
            os.startfile(dest)
            if meta.get("provider") == "spotify":
                return f"Đã tải {meta['height']}p · {len(meta['subtitles'])} bản phụ đề · {dest.name}"
            return f"Đã tải video · {dest.name}"
        with src.open("rb") as stream:
            key = hashlib.file_digest(stream, "sha256").hexdigest()
        args = [str(src), str(dest), "--count", str(n), "--cache", str(HERE / "cache" / key), "--plan"]
        args.extend(["--refs", refs] if refs else ["--no-refs"])
        if hist:
            args.extend(["--metrics", hist])
        progress("Đang phân tích lời thoại, góc quay và xếp hạng")
        if fast:
            args.append("--fast-srt")
        page = run.run(run.parser().parse_args(args), progress)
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
        report(dest, rows, data["niche"], data["title"], data["source"], data["timing"])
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

    def field(labeltext, kind, show=False):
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
        if show:
            ttk.Button(line, text="Chọn tập", command=lambda: find_episodes(False)).pack(side="left")
        return v

    label("DEBATE    /    V4", 20, "#79e4cb")
    label("Xếp hạng clip 61–89 giây  ·  Hook 5–10 giây  ·  Nguồn tiếng Anh", 10)
    video = field(
        "Video gốc, YouTube hoặc Spotify · dán link kênh rồi bấm Chọn tập",
        "*.mp4 *.mkv *.mov *.webm",
        True,
    )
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
            "Chỉ tải video gốc · kèm SRT nếu có trên Spotify",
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
    fast = tk.BooleanVar(value=False)
    strict = tk.BooleanVar(value=False)
    cpu = tk.BooleanVar(value=False)
    for option, title in [
        (fast, "Nhanh · chỉ dùng SRT tiếng Anh, ước lượng mốc từng từ"),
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
        if previous.get() and mode.current() not in (2, 3):
            mode.current(2)

    previous.trace_add("write", on_existing)
    progress = tk.StringVar(value="Mặc định ẩn vòng tròn khi quay đơn. Giữ đúng thời điểm gốc.")
    msgs = queue.Queue()

    def show_picker(items, resume):
        popup = tk.Toplevel(win)
        popup.title("Chọn tập Spotify")
        popup.transient(win)
        popup.grab_set()
        ttk.Label(
            popup, text="Các tập trên trang công khai của kênh. V4 sẽ kiểm tra video sau khi chọn."
        ).pack(padx=15, pady=10)
        box = tk.Listbox(
            popup,
            width=84,
            height=min(15, len(items)),
            font=("Segoe UI", 10),
            activestyle="none",
            exportselection=False,
        )
        for i, (title, _) in enumerate(items, 1):
            box.insert("end", f"{i:02}   {title}")
        box.pack(fill="both", expand=True, padx=14)
        box.selection_set(0)

        def accept(event=None):
            if not box.curselection():
                return
            label, link = items[box.curselection()[0]]
            video.set(link)
            progress.set(label)
            popup.destroy()
            if resume:
                start()

        box.bind("<Double-Button-1>", accept)
        box.bind("<Return>", accept)
        popup.bind("<Escape>", lambda e: popup.destroy())
        ttk.Button(popup, text="Chọn và chạy" if resume else "Dùng tập này", command=accept).pack(
            pady=12
        )
        box.focus_set()

    def find_episodes(resume):
        if str(btn["state"]) == "disabled":
            return
        value = video.get().strip().strip('"')
        btn.config(state="disabled")
        progress.set("Đang đọc danh sách tập công khai trên Spotify")

        def worker():
            try:
                msgs.put(("episodes", (spotify.episodes(value), resume)))
            except Exception as e:
                msgs.put((False, str(e)))

        threading.Thread(target=worker, daemon=True).start()
        win.after(160, poll)

    def poll():
        if msgs.empty():
            win.after(400, poll)
            return
        ok, s = msgs.get()
        if ok == "episodes":
            btn.config(state="normal")
            progress.set("Chọn một tập Spotify")
            show_picker(*s)
            return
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
                fast.get(),
            )
            if spotify.is_spotify(params[0]) and spotify.parse_link(params[0])[0] == "show":
                return find_episodes(True)
            if not 1 <= params[3] <= 30 or not 0 <= params[4] <= 100:
                raise ValueError()
        except ValueError as exc:
            return mb.showerror("V4", str(exc) or "Số clip 1–30, điểm 0–100.")
        except tk.TclError:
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
