"""Audio Video Recorder (Windows): запись звука и экрана в любые форматы + конвертер любых аудио/видео файлов."""
import base64
import ctypes
from ctypes import wintypes
import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import wave
from tkinter import filedialog, messagebox, ttk

# Координаты экрана должны быть в реальных пикселях (иначе при масштабе 125-200% область «съезжает»)
if sys.platform == "win32":
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass

import pyaudiowpatch as pyaudio  # noqa: E402

from av_core import (AUDIO_EXT, AUDIO_FORMATS, CONTAINER_CODECS, NATIVE_RES, NOWIN, PRESETS,  # noqa: E402
                     RESOLUTIONS, VIDEO_CONTAINERS, VIDEO_EXT, capture_cmd, clip_ops_cut_middle,
                     clip_ops_trim_end, clip_ops_trim_start, convert_file, encode_audio_file, export_clips,
                     finalize_video_only, fmt_time, grab_frame_png, make_clip, mux_recording, parse_time,
                     probe_media, validate_clips, ENCODERS, ProgressTracker, detect_hw, finalize_part,
                     free_bytes, fmt_size)
import applog  # noqa: E402
import av_core  # noqa: E402
import header_art  # noqa: E402
import shortcut  # noqa: E402
import updater  # noqa: E402
from ui_style import LINE, Banner, Btn, Header, ScrollFrame, TabBar, ToggleBar, apply_style  # noqa: E402

SPLITS = {"Не разбивать": None, "Каждые 5 минут": ("time", 300), "Каждые 10 минут": ("time", 600),
          "Каждые 30 минут": ("time", 1800), "Каждый час": ("time", 3600), "Каждый 1 ГБ": ("size", 1 << 30),
          "Каждые 2 ГБ": ("size", 2 << 30), "Каждые 4 ГБ (для FAT32)": ("size", 4 << 30)}
COUNTDOWNS = {"Без отсчёта": 0, "3 секунды": 3, "5 секунд": 5, "10 секунд": 10}
PA = {16: pyaudio.paInt16, 24: pyaudio.paInt24, 32: pyaudio.paInt32}
SPEEDS = ["ultrafast", "superfast", "veryfast", "faster", "fast", "medium", "slow"]


def app_dir():
    return os.path.dirname(sys.executable if getattr(sys, "frozen", False) else os.path.abspath(__file__))


def find_ffmpeg():
    local = os.path.join(app_dir(), "ffmpeg.exe")
    return local if os.path.isfile(local) else shutil.which("ffmpeg")


def resource_path(name):
    base = getattr(sys, "_MEIPASS", None) or app_dir()
    return os.path.join(base, name)


def find_tool(name):
    """ffplay.exe / ffmpeg.exe: рядом с программой или в PATH."""
    local = os.path.join(app_dir(), name + ".exe")
    return local if os.path.isfile(local) else shutil.which(name)


MEDIA_TYPES = [("Аудио и видео", tuple(f"*.{e}" for e in AUDIO_EXT + VIDEO_EXT)), ("Все файлы", "*.*")]


def list_mics():
    """Микрофоны (WASAPI): [(номер устройства, название)], основной - первым."""
    p = pyaudio.PyAudio()
    out = []
    try:
        wi = p.get_host_api_info_by_type(pyaudio.paWASAPI)["index"]
        try:
            default = p.get_default_input_device_info()["index"]
        except Exception:
            default = -1
        for i in range(p.get_device_count()):
            d = p.get_device_info_by_index(i)
            if d["hostApi"] == wi and d["maxInputChannels"] > 0 and not d.get("isLoopbackDevice"):
                out.append((i, d["name"]))
        out.sort(key=lambda t: t[0] != default)
    finally:
        p.terminate()
    return out


class Hotkeys(threading.Thread):
    """Глобальные горячие клавиши Windows (работают, даже когда окно программы свёрнуто)."""

    def __init__(self, handlers):          # handlers: [(модификаторы, код клавиши, функция)]
        super().__init__(daemon=True)
        self.handlers, self.tid = handlers, None

    def run(self):
        u, k = ctypes.windll.user32, ctypes.windll.kernel32
        self.tid = k.GetCurrentThreadId()
        ids = {}
        for i, (mod, vk, fn) in enumerate(self.handlers, 1):
            if u.RegisterHotKey(None, i, mod, vk):
                ids[i] = fn
        msg = wintypes.MSG()
        while u.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
            if msg.message == 0x0312 and msg.wParam in ids:
                try:
                    ids[msg.wParam]()
                except Exception:
                    pass
        for i in ids:
            u.UnregisterHotKey(None, i)

    def stop(self):
        if self.tid:
            ctypes.windll.user32.PostThreadMessageW(self.tid, 0x0012, 0, 0)


def find_loopback(p):
    wasapi = p.get_host_api_info_by_type(pyaudio.paWASAPI)
    sp = p.get_device_info_by_index(wasapi["defaultOutputDevice"])
    if sp.get("isLoopbackDevice"):
        return sp
    for d in p.get_loopback_device_info_generator():
        if sp["name"] in d["name"]:
            return d
    raise RuntimeError("Не найдено устройство вывода звука для записи")


# ------------------------------------------------------------------ экран (Windows API)
def primary_size():
    u = ctypes.windll.user32
    return u.GetSystemMetrics(0), u.GetSystemMetrics(1)


def virtual_screen():
    u = ctypes.windll.user32
    return u.GetSystemMetrics(76), u.GetSystemMetrics(77), u.GetSystemMetrics(78), u.GetSystemMetrics(79)


def list_windows():
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    titles = []
    proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            n = user32.GetWindowTextLengthW(hwnd)
            if n > 0:
                buf = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(hwnd, buf, n + 1)
                titles.append(buf.value)
        return True
    user32.EnumWindows(proc(cb), 0)
    return sorted(set(titles))


def select_region(root):
    """Полупрозрачный оверлей на весь виртуальный экран: выделите область мышью. Esc - отмена."""
    vx, vy, vw, vh = virtual_screen()
    root.withdraw(); root.update()
    top = tk.Toplevel(root)
    top.overrideredirect(True); top.attributes("-topmost", True); top.attributes("-alpha", 0.3)
    top.geometry(f"{vw}x{vh}+{vx}+{vy}"); top.configure(bg="black")
    c = tk.Canvas(top, cursor="cross", bg="black", highlightthickness=0); c.pack(fill="both", expand=True)
    c.create_text(vw // 2 if vx >= 0 else -vx + 400, 40, fill="white", font=("Segoe UI", 16),
                  text="Выделите область мышью. Esc - отмена")
    st = {"res": None}

    def press(e):
        st["x0"], st["y0"] = e.x, e.y
        st["r"] = c.create_rectangle(e.x, e.y, e.x, e.y, outline="red", width=3)

    def drag(e):
        if "r" in st:
            c.coords(st["r"], st["x0"], st["y0"], e.x, e.y)

    def release(e):
        if "x0" in st:
            x0, y0 = st["x0"], st["y0"]
            w, h = abs(e.x - x0), abs(e.y - y0)
            if w >= 16 and h >= 16:
                st["res"] = (min(x0, e.x) + vx, min(y0, e.y) + vy, w, h)
        top.destroy()

    c.bind("<ButtonPress-1>", press); c.bind("<B1-Motion>", drag); c.bind("<ButtonRelease-1>", release)
    top.bind("<Escape>", lambda e: top.destroy())
    top.focus_force()
    root.wait_window(top)
    root.deiconify()
    return st["res"]


# ------------------------------------------------------------------ запись
class Recorder:
    """Запись частями. Часть = один или несколько сегментов (между паузами). Сегмент = звук программ + микрофон + экран."""

    def start(self, out_dir, cfg, ffmpeg, region):
        os.makedirs(out_dir, exist_ok=True)
        self.out_dir, self.cfg, self.ffmpeg, self.region = out_dir, cfg, ffmpeg, region
        self.stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        mode = cfg["mode"]
        self.has_audio, self.has_video = mode in ("audio", "av"), mode in ("av", "video")
        self.mic_on = bool(cfg.get("mic")) and self.has_audio and bool(ffmpeg)
        self.bits, self.info, self.rate = 0, "", 48000
        self.parts, self.paused, self.busy, self.error = [[]], False, False, ""
        self.seg, self._n, self.active_before, self.part_active, self.seg_t0 = None, 0, 0.0, 0.0, 0.0
        self.tot_frames = self.tot_drop = 0
        self.cur_stats = ProgressTracker()
        self.p = self.dev = None
        if self.has_audio:
            self.p = pyaudio.PyAudio()
            self.dev = find_loopback(self.p)
            self.rate, self.ch = int(self.dev["defaultSampleRate"]), self.dev["maxInputChannels"]
            self.info = f"{self.dev['name']} | {self.rate} Гц"
        if self.has_video:
            self.info = "экран" + (" + " + self.info if self.info else "")
        if self.mic_on:
            self.info += " + микрофон"
        try:
            self._begin_segment()
        except Exception:
            if self.p:
                self.p.terminate()
            raise

    # ---------- сегменты
    def _begin_segment(self):
        n = self._n
        self._n += 1
        base = os.path.join(self.out_dir, f"rec_{self.stamp}_s{n:02d}")
        seg = dict(wav=None, mic=None, vid=None, ff=None, reader=None, streams=[], wfs=[], stats=ProgressTracker())
        try:
            if self.has_video:
                seg["vid"] = base + "_video.mkv"
                env = dict(os.environ, __COMPAT_LAYER="HIGHDPIAWARE")
                seg["ff"] = subprocess.Popen(capture_cmd(self.ffmpeg, seg["vid"], self.cfg, self.region),
                                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                             creationflags=NOWIN, env=env, text=True, encoding="utf-8", errors="replace")

                def read(proc=seg["ff"], st=seg["stats"]):
                    for line in proc.stdout:
                        st.feed(line)
                seg["reader"] = threading.Thread(target=read, daemon=True)
                seg["reader"].start()
                t0 = time.time()               # файл появляется при первом кадре: звук и видео стартуют синхронно
                while not os.path.exists(seg["vid"]) and time.time() - t0 < 6:
                    if seg["ff"].poll() is not None:
                        raise RuntimeError("Не удалось начать запись экрана (проверьте область/окно и кодировщик)")
                    time.sleep(0.05)
            if self.has_audio:
                seg["wav"] = base + ".wav"
                self._open_loopback(seg)
                if self.mic_on:
                    seg["mic"] = base + "_mic.wav"
                    self._open_mic(seg)
        except Exception:
            self._abort(seg)
            raise
        self.seg, self.cur_stats, self.seg_t0 = seg, seg["stats"], time.time()

    def _abort(self, seg):
        for st in seg["streams"]:
            try:
                st.stop_stream(); st.close()
            except Exception:
                pass
        for wf in seg["wfs"]:
            try:
                wf.close()
            except Exception:
                pass
        if seg["ff"]:
            try:
                seg["ff"].kill()
            except Exception:
                pass

    def _open_loopback(self, seg):
        ch, last = self.ch, None
        for b in ([self.bits] if self.bits else [x for x in (32, 24, 16) if x <= self.cfg["bits"]]):
            wf = wave.open(seg["wav"], "wb")
            wf.setnchannels(ch); wf.setsampwidth(b // 8); wf.setframerate(self.rate)

            def cb(data, n, t, s, wf=wf):
                wf.writeframes(data)
                return (data, pyaudio.paContinue)
            try:
                st = self.p.open(format=PA[b], channels=ch, rate=self.rate, frames_per_buffer=1024, input=True,
                                 input_device_index=self.dev["index"], stream_callback=cb)
                seg["streams"].append(st); seg["wfs"].append(wf); self.bits = b
                return
            except Exception as e:
                last = e; wf.close()
        raise RuntimeError(f"Не удалось открыть звук: {last}")

    def _open_mic(self, seg):
        idx = self.cfg.get("mic_index")
        try:
            d = self.p.get_device_info_by_index(idx) if idx is not None else self.p.get_default_input_device_info()
            rate, ch = int(d["defaultSampleRate"]), max(1, min(2, int(d["maxInputChannels"])))
            wf = wave.open(seg["mic"], "wb")
            wf.setnchannels(ch); wf.setsampwidth(2); wf.setframerate(rate)

            def cb(data, n, t, s, wf=wf):
                wf.writeframes(data)
                return (data, pyaudio.paContinue)
            st = self.p.open(format=pyaudio.paInt16, channels=ch, rate=rate, frames_per_buffer=1024, input=True,
                             input_device_index=d["index"], stream_callback=cb)
            seg["streams"].append(st); seg["wfs"].append(wf)
        except Exception as e:
            raise RuntimeError(f"Не удалось открыть микрофон: {e}")

    def _end_segment(self):
        seg, self.seg = self.seg, None
        if not seg:
            return
        dt = time.time() - self.seg_t0
        self.active_before += dt
        self.part_active += dt
        for st in seg["streams"]:
            try:
                st.stop_stream(); st.close()
            except Exception:
                pass
        for wf in seg["wfs"]:
            try:
                wf.close()
            except Exception:
                pass
        if seg["ff"]:
            try:
                seg["ff"].stdin.write("q"); seg["ff"].stdin.flush(); seg["ff"].stdin.close()
                seg["ff"].wait(timeout=30)
            except Exception:
                seg["ff"].kill()
            if seg["reader"]:
                seg["reader"].join(timeout=5)
        self.tot_frames += seg["stats"].frames
        self.tot_drop += seg["stats"].drop
        self.parts[-1].append(dict(wav=seg["wav"], mic=seg["mic"], vid=seg["vid"]))

    # ---------- управление (фоновые операции: ждать остановки ffmpeg придётся до секунды-двух)
    def _op(self, fn):
        if self.busy:
            return False
        self.busy = True

        def run():
            try:
                fn()
            except Exception as e:
                self.error = str(e)
                applog.exception("Сбой при управлении записью", e)
            finally:
                self.busy = False
        threading.Thread(target=run, daemon=True).start()
        return True

    def pause(self):
        def go():
            self._end_segment(); self.paused = True
        return self._op(go) if not self.paused else False

    def resume(self):
        def go():
            self._begin_segment(); self.paused = False
        return self._op(go) if self.paused else False

    def rotate(self):
        """Автоматическое разбиение: закрыть текущую часть и сразу начать следующую."""
        def go():
            self._end_segment(); self.parts.append([]); self.part_active = 0.0; self._begin_segment()
        return self._op(go) if not self.paused else False

    # ---------- сведения для окна
    def elapsed(self):
        return self.active_before + (time.time() - self.seg_t0 if self.seg else 0)

    def part_seconds(self):
        return self.part_active + (time.time() - self.seg_t0 if self.seg else 0)

    def part_size(self):
        files = [f for g in self.parts[-1] for f in (g["wav"], g["mic"], g["vid"])]
        if self.seg:
            files += [self.seg["wav"], self.seg["mic"], self.seg["vid"]]
        return sum(os.path.getsize(f) for f in files if f and os.path.exists(f))

    def stats_text(self):
        t = ProgressTracker()
        t.frames, t.drop, t.speed = self.tot_frames + self.cur_stats.frames, self.tot_drop + self.cur_stats.drop, self.cur_stats.speed
        return t.summary()

    # ---------- завершение
    def stop(self):
        while self.busy:
            time.sleep(0.1)
        if self.seg:
            self._end_segment()
        if self.p:
            self.p.terminate()
        self.paused = False
        if not self.ffmpeg:                                   # без ffmpeg доступен только один WAV
            segs = [g for part in self.parts for g in part if g.get("wav")]
            if not segs:
                raise RuntimeError("нет записанных данных")
            out = os.path.join(self.out_dir, f"rec_{self.stamp}.wav")
            os.replace(segs[0]["wav"], out)
            return [out]
        outs, parts = [], [x for x in self.parts if x]
        mic_cfg = dict(sys_gain=self.cfg.get("sys_gain", 100) / 100.0, mic_gain=self.cfg.get("mic_gain", 100) / 100.0) if self.mic_on else None
        for i, segs in enumerate(parts, 1):
            base = os.path.join(self.out_dir, f"rec_{self.stamp}" + (f"_part{i}" if len(parts) > 1 else ""))
            try:
                outs.append(finalize_part(self.ffmpeg, segs, base, self.cfg, self.bits or 16, mic_cfg, self.rate))
            except Exception as e:
                applog.exception("Не удалось сохранить запись", e)
                raise RuntimeError(f"{e}. Исходные файлы остались в папке {self.out_dir} (rec_{self.stamp}_s*)")
        if not outs:
            raise RuntimeError("нет записанных данных")
        return outs


# ------------------------------------------------------------------ панель настроек
class Panel:
    def __init__(self, parent, show_fps, show_rate, show_speed):
        self.frame = ttk.Frame(parent)
        keys = ("preset", "bits", "fmt", "abr", "container", "vcodec", "crf", "fps", "rate", "res", "vpreset")
        self.v = {k: tk.StringVar() for k in keys}
        self.v["preset"].set("Максимальное"); self.v["rate"].set("оригинал")
        f = self.frame
        ttk.Label(f, text="Качество:").grid(row=0, column=0, sticky="w")
        cb = ttk.Combobox(f, textvariable=self.v["preset"], values=list(PRESETS), state="readonly", width=20)
        cb.grid(row=0, column=1, sticky="w", padx=6, pady=4)
        cb.bind("<<ComboboxSelected>>", self.apply_preset)

        a = ttk.LabelFrame(f, text="Звук", padding=8); a.grid(row=1, column=0, columnspan=2, sticky="ew", pady=3)
        self._row(a, 0, 0, "Формат", self.v["fmt"], list(AUDIO_FORMATS))
        self._row(a, 0, 1, "Бит", self.v["bits"], ["16", "24", "32"])
        self._row(a, 1, 0, "Битрейт", self.v["abr"], ["96k", "128k", "192k", "256k", "320k"])
        if show_rate:
            self._row(a, 1, 1, "Частота, Гц", self.v["rate"], ["оригинал", "44100", "48000", "96000", "192000"])

        b = ttk.LabelFrame(f, text="Видео", padding=8); b.grid(row=2, column=0, columnspan=2, sticky="ew", pady=3)
        cont = self._row(b, 0, 0, "Контейнер", self.v["container"], VIDEO_CONTAINERS)
        self.codec_cb = self._row(b, 0, 1, "Кодек", self.v["vcodec"], ["h264", "h265", "vp9"])
        cont.bind("<<ComboboxSelected>>", self.on_container)
        self._row(b, 1, 0, "CRF (0 = без потерь)", self.v["crf"], ["0", "12", "16", "18", "23", "28", "35"])
        if show_fps:
            self._row(b, 1, 1, "FPS", self.v["fps"], ["15", "24", "25", "30", "50", "60", "120"])
        res = self._row(b, 2, 0, "Разрешение", self.v["res"], list(RESOLUTIONS), width=26)
        res.grid(columnspan=3, sticky="w")
        if show_speed:
            self._row(b, 3, 0, "Скорость x264", self.v["vpreset"], SPEEDS)
        self.apply_preset()

    def _row(self, parent, r, c, label, var, vals, width=11):
        ttk.Label(parent, text=label).grid(row=r, column=c * 2, sticky="w", padx=4, pady=2)
        cb = ttk.Combobox(parent, textvariable=var, values=vals, width=width)
        cb.grid(row=r, column=c * 2 + 1, padx=4)
        return cb

    def on_container(self, *_):
        codecs = CONTAINER_CODECS[self.v["container"].get()]
        self.codec_cb.config(values=codecs)
        if self.v["vcodec"].get() not in codecs:
            self.v["vcodec"].set(codecs[0])

    def apply_preset(self, *_):
        c = PRESETS[self.v["preset"].get()]
        for k in ("bits", "fmt", "abr", "crf", "fps", "container", "vcodec", "res", "vpreset"):
            self.v[k].set(c[k])
        self.on_container()

    def get(self):
        v = {k: x.get() for k, x in self.v.items()}
        rate = None if v["rate"] in ("", "оригинал") else int(v["rate"])
        if v["fmt"] not in AUDIO_FORMATS:
            raise ValueError("Выберите формат звука из списка")
        if v["res"] not in RESOLUTIONS:
            raise ValueError("Выберите разрешение из списка")
        return dict(bits=int(v["bits"]), fmt=v["fmt"], abr=v["abr"], container=v["container"],
                    vcodec=v["vcodec"], crf=int(v["crf"]), fps=int(v["fps"] or 30),
                    vpreset=v["vpreset"] or "veryfast", res=v["res"], rate=rate)



# ------------------------------------------------------------------ редактор
class Editor:
    """Нарезка: выбираете куски (начало, середина, конец), ставите их в любом порядке и сохраняете."""

    def __init__(self, app, parent):
        self.app, self.root, self.ff = app, app.root, app.ffmpeg
        self.info, self.clips, self.probes = None, [], {}
        self.photo, self.token, self.after_id, self.last_out = None, 0, None, None
        self.blank = tk.PhotoImage(width=1, height=1)
        self.sf = ScrollFrame(parent)
        f = self.frame = ttk.Frame(self.sf.inner, padding=8); f.pack(fill="both", expand=True)
        left = ttk.Frame(f); left.grid(row=0, column=0, sticky="n")
        right = ttk.Frame(f); right.grid(row=0, column=1, sticky="n", padx=(14, 0))

        # --- слева: файл, кадр, ползунок
        top = ttk.Frame(left); top.pack(fill="x")
        Btn(top, text="Открыть файл…", command=self.open_file).pack(side="left")
        self.fname = ttk.Label(top, text="  файл не выбран"); self.fname.pack(side="left")
        self.preview = tk.Label(left, image=self.blank, text="Откройте видео или аудио файл", compound="center",
                                width=400, height=225, bg="#202020", fg="#cccccc")
        self.preview.pack(pady=4)
        self.pos = tk.DoubleVar(value=0)
        self.scale = ttk.Scale(left, from_=0, to=1, variable=self.pos, command=self.on_scale, length=400)
        self.scale.pack(fill="x")
        self.scale.bind("<ButtonRelease-1>", lambda e: self.show_frame())
        self.tlabel = ttk.Label(left, text="00:00:00.000 / 00:00:00.000"); self.tlabel.pack()
        st = ttk.Frame(left); st.pack()
        for txt, d in (("−5 с", -5), ("−1 с", -1), ("−0.1 с", -0.1), ("+0.1 с", 0.1), ("+1 с", 1), ("+5 с", 5)):
            Btn(st, text=txt, width=6, command=lambda d=d: self.step(d)).pack(side="left", padx=1)

        # --- начало / конец
        r = ttk.Frame(left); r.pack(fill="x", pady=6)
        self.e_start, self.e_end = tk.StringVar(value="00:00:00.000"), tk.StringVar(value="00:00:00.000")
        ttk.Label(r, text="Начало").grid(row=0, column=0)
        ttk.Entry(r, textvariable=self.e_start, width=13).grid(row=0, column=1, padx=3)
        Btn(r, text="[ здесь", width=8, command=lambda: self.e_start.set(fmt_time(self.pos.get()))).grid(row=0, column=2)
        ttk.Label(r, text="Конец").grid(row=0, column=3, padx=(10, 0))
        ttk.Entry(r, textvariable=self.e_end, width=13).grid(row=0, column=4, padx=3)
        Btn(r, text="здесь ]", width=8, command=lambda: self.e_end.set(fmt_time(self.pos.get()))).grid(row=0, column=5)

        b1 = ttk.Frame(left); b1.pack(fill="x")
        Btn(b1, text="＋ Добавить фрагмент (Начало–Конец)", command=self.add_clip).pack(side="left", padx=1)
        Btn(b1, text="▶ Просмотр", command=self.play).pack(side="left", padx=1)
        b2 = ttk.Frame(left); b2.pack(fill="x", pady=2)
        Btn(b2, text="Обрезать начало (оставить с позиции)", command=self.trim_start).pack(side="left", padx=1)
        Btn(b2, text="Обрезать конец (до позиции)", command=self.trim_end).pack(side="left", padx=1)
        Btn(left, text="✂ Вырезать середину (убрать участок Начало–Конец)", command=self.cut_middle).pack(fill="x", padx=1)

        # --- список фрагментов
        ttk.Label(left, text="Фрагменты в порядке склейки:").pack(anchor="w", pady=(8, 0))
        tf = ttk.Frame(left); tf.pack(fill="x")
        cols = ("n", "file", "start", "end", "len")
        self.tree = ttk.Treeview(tf, columns=cols, show="headings", height=5, selectmode="browse")
        for c, t, w in (("n", "№", 30), ("file", "Файл", 160), ("start", "Начало", 95), ("end", "Конец", 95), ("len", "Длина", 95)):
            self.tree.heading(c, text=t); self.tree.column(c, width=w, anchor="w")
        sb = ttk.Scrollbar(tf, command=self.tree.yview); self.tree.config(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="x", expand=True); sb.pack(side="left", fill="y")
        self.tree.bind("<<TreeviewSelect>>", self.on_select)
        b3 = ttk.Frame(left); b3.pack(fill="x", pady=2)
        for txt, cmd in (("▲ Выше", lambda: self.move(-1)), ("▼ Ниже", lambda: self.move(1)),
                         ("⧉ Дублировать", self.duplicate), ("✕ Удалить", self.delete), ("Очистить всё", self.clear)):
            Btn(b3, text=txt, command=cmd).pack(side="left", padx=1)
        b4 = ttk.Frame(left); b4.pack(fill="x")
        Btn(b4, text="Применить время Начало/Конец к выбранному", command=self.apply_times).pack(side="left", padx=1)
        self.total = ttk.Label(b4, text="  Итого: 00:00:00.000"); self.total.pack(side="left")

        # --- справа: сохранение
        ttk.Label(right, text="Сохранение результата", font=("Segoe UI", 10, "bold")).pack(anchor="w")
        self.panel = Panel(right, show_fps=False, show_rate=False, show_speed=True)
        self.panel.frame.pack(fill="x", pady=2)
        self.mmode = tk.StringVar(value="encode")
        mf = ttk.LabelFrame(right, text="Способ нарезки", padding=6); mf.pack(fill="x", pady=4)
        ToggleBar(mf, self.mmode, [("encode", "Точная нарезка (перекодирование)", "green"),
                                   ("copy", "Быстрая нарезка (без перекодирования)", "orange")], per_row=1).pack(fill="x")
        ttk.Label(mf, wraplength=330, justify="left", text=(
            "Быстрая: результат в формате исходника, куски должны быть из файлов одного типа; "
            "начало видео-куска сдвигается к следующему ключевому кадру (у записей программы — раз в секунду).")).pack(anchor="w")
        self.audio_only = tk.BooleanVar(value=False)
        ttk.Checkbutton(right, text="Сохранить только звук", variable=self.audio_only).pack(anchor="w")
        self.out = tk.StringVar(value=os.path.join(os.path.expanduser("~"), "Videos", "Edited"))
        of = ttk.Frame(right); of.pack(fill="x", pady=4)
        ttk.Entry(of, textvariable=self.out, width=34).pack(side="left")
        Btn(of, text="Обзор…", command=lambda: self.out.set(filedialog.askdirectory() or self.out.get())).pack(side="left", padx=3)
        self.ebtn = Btn(right, text="Сохранить результат", command=self.export, height=50)
        self.ebtn.pack(fill="x", ipady=6, pady=4)
        self.pb = ttk.Progressbar(right, mode="indeterminate"); self.pb.pack(fill="x")
        self.estatus = ttk.Label(right, text="", wraplength=360, justify="left"); self.estatus.pack(anchor="w", pady=4)
        self.show_btn = Btn(right, text="Показать файл в папке", command=self.show_in_folder, state="disabled")
        self.show_btn.pack(anchor="w")
        pf = ttk.Frame(right); pf.pack(fill="x", pady=(10, 0))
        Btn(pf, text="Сохранить проект…", command=self.save_project).pack(side="left", padx=1)
        Btn(pf, text="Открыть проект…", command=self.load_project).pack(side="left", padx=1)

    # ---------- загрузка файла
    def open_file(self):
        p = filedialog.askopenfilename(filetypes=MEDIA_TYPES)
        if p:
            self.load(p)

    def load(self, path):
        if not self.ff:
            messagebox.showerror("ffmpeg", "Не найден ffmpeg.exe (должен лежать рядом с программой)."); return False
        try:
            self.set_current(path)
            return True
        except Exception as e:
            messagebox.showerror("Не удалось открыть", f"{os.path.basename(path)}: {e}"); return False

    def set_current(self, path):
        info = self.probes.get(path) or probe_media(self.ff, path)
        self.probes[path] = info
        self.info = info
        d = max(info["duration"], 0.1)
        self.scale.config(to=d)
        self.pos.set(0)
        self.fname.config(text="  " + os.path.basename(path) + ("  (аудио)" if not info["has_video"] else ""))
        self.e_start.set(fmt_time(0)); self.e_end.set(fmt_time(info["duration"]))
        self.update_time_label()
        self.show_frame()

    # ---------- позиция / кадр
    def update_time_label(self):
        d = self.info["duration"] if self.info else 0
        self.tlabel.config(text=f"{fmt_time(self.pos.get())} / {fmt_time(d)}")

    def on_scale(self, _v=None):
        self.update_time_label()
        if self.after_id:
            self.root.after_cancel(self.after_id)
        self.after_id = self.root.after(250, self.show_frame)

    def step(self, delta):
        if not self.info:
            return
        self.pos.set(min(max(0.0, self.pos.get() + delta), self.info["duration"]))
        self.update_time_label(); self.show_frame()

    def show_frame(self):
        if not self.info:
            return
        if not self.info["has_video"]:
            self.preview.config(image=self.blank, text="♪  Аудио файл (кадра нет)"); return
        self.token += 1
        tok, t, path = self.token, self.pos.get(), self.info["path"]

        def work():
            png = grab_frame_png(self.ff, path, t, 400)

            def apply():
                if tok != self.token:
                    return
                if png:
                    self.photo = tk.PhotoImage(data=base64.b64encode(png).decode("ascii"))
                    self.preview.config(image=self.photo, text="")
                else:
                    self.preview.config(image=self.blank, text="нет кадра")
            self.root.after(0, apply)
        threading.Thread(target=work, daemon=True).start()

    # ---------- время начало/конец
    def get_range(self):
        if not self.info:
            raise ValueError("Сначала откройте файл")
        a, b = parse_time(self.e_start.get()), parse_time(self.e_end.get())
        d = self.info["duration"]
        b = min(b, d) if d else b
        if b - a < 0.04:
            raise ValueError("Конец должен быть позже начала")
        return a, b

    # ---------- операции с фрагментами
    def _add(self, new):
        if not new:
            messagebox.showinfo("Редактор", "Получился пустой участок."); return
        self.clips.extend(new); self.refresh(select=len(self.clips) - 1)

    def add_clip(self):
        try:
            a, b = self.get_range()
        except Exception as e:
            messagebox.showerror("Ошибка", str(e)); return
        self._add([make_clip(self.info["path"], a, b)])

    def trim_start(self):
        if not self.info:
            return
        pos = self.pos.get()
        if self.info["duration"] - pos < 0.04:
            messagebox.showinfo("Редактор", "Позиция в самом конце: нечего оставлять."); return
        self._add(clip_ops_trim_start(self.info, pos))

    def trim_end(self):
        if not self.info:
            return
        pos = self.pos.get()
        if pos < 0.04:
            messagebox.showinfo("Редактор", "Позиция в самом начале: нечего оставлять."); return
        self._add(clip_ops_trim_end(self.info, pos))

    def cut_middle(self):
        try:
            a, b = self.get_range()
        except Exception as e:
            messagebox.showerror("Ошибка", str(e)); return
        self._add(clip_ops_cut_middle(self.info, a, b))

    def sel_index(self):
        s = self.tree.selection()
        return int(s[0]) if s else None

    def refresh(self, select=None):
        self.tree.delete(*self.tree.get_children())
        tot = 0.0
        for i, c in enumerate(self.clips):
            d = c["end"] - c["start"]; tot += d
            self.tree.insert("", "end", iid=str(i), values=(i + 1, os.path.basename(c["path"]),
                                                             fmt_time(c["start"]), fmt_time(c["end"]), fmt_time(d)))
        self.total.config(text=f"  Итого: {fmt_time(tot)}")
        if select is not None and 0 <= select < len(self.clips):
            self.tree.selection_set(str(select)); self.tree.see(str(select))

    def move(self, d):
        i = self.sel_index()
        if i is None or not (0 <= i + d < len(self.clips)):
            return
        self.clips[i], self.clips[i + d] = self.clips[i + d], self.clips[i]
        self.refresh(select=i + d)

    def duplicate(self):
        i = self.sel_index()
        if i is not None:
            self.clips.insert(i + 1, dict(self.clips[i])); self.refresh(select=i + 1)

    def delete(self):
        i = self.sel_index()
        if i is not None:
            del self.clips[i]; self.refresh(select=min(i, len(self.clips) - 1))

    def clear(self):
        if self.clips and messagebox.askyesno("Редактор", "Удалить все фрагменты из списка?"):
            self.clips.clear(); self.refresh()

    def on_select(self, _e=None):
        i = self.sel_index()
        if i is None:
            return
        c = self.clips[i]
        try:
            if not self.info or self.info["path"] != c["path"]:
                self.set_current(c["path"])
        except Exception as e:
            messagebox.showerror("Ошибка", str(e)); return
        self.e_start.set(fmt_time(c["start"])); self.e_end.set(fmt_time(c["end"]))
        self.pos.set(c["start"]); self.update_time_label(); self.show_frame()

    def apply_times(self):
        i = self.sel_index()
        if i is None:
            messagebox.showinfo("Редактор", "Выберите фрагмент в списке."); return
        try:
            a, b = parse_time(self.e_start.get()), parse_time(self.e_end.get())
            if b - a < 0.04:
                raise ValueError("Конец должен быть позже начала")
        except Exception as e:
            messagebox.showerror("Ошибка", str(e)); return
        self.clips[i]["start"], self.clips[i]["end"] = a, b
        self.refresh(select=i)

    # ---------- просмотр через ffplay
    def play(self):
        ffplay = find_tool("ffplay")
        if not ffplay:
            messagebox.showinfo("Просмотр", "ffplay.exe не найден (он должен лежать рядом с программой)."); return
        try:
            i = self.sel_index()
            if i is not None:
                c = self.clips[i]; path, a, b = c["path"], c["start"], c["end"]
            else:
                a, b = self.get_range(); path = self.info["path"]
        except Exception as e:
            messagebox.showerror("Ошибка", str(e)); return
        subprocess.Popen([ffplay, "-autoexit", "-loglevel", "quiet", "-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", path],
                         creationflags=NOWIN)

    # ---------- сохранение результата
    def export(self):
        if not self.ff:
            messagebox.showerror("ffmpeg", "Не найден ffmpeg.exe (должен лежать рядом с программой)."); return
        try:
            validate_clips(self.clips)
            cfg = self.panel.get()
        except Exception as e:
            messagebox.showerror("Ошибка", str(e)); return
        clips, mode, outdir, audio = [dict(c) for c in self.clips], self.mmode.get(), self.out.get(), self.audio_only.get()
        self.ebtn.config(state="disabled"); self.show_btn.config(state="disabled")
        self.estatus.config(text="Сохранение… (может занять время)"); self.pb.start(12)

        def work():
            try:
                out = export_clips(self.ff, clips, outdir, cfg, mode=mode, audio_only=audio, probes=self.probes)
                msg = f"Готово: {out}"
            except Exception as e:
                out, msg = None, f"Ошибка: {e}"

            def done():
                self.pb.stop(); self.ebtn.config(state="normal"); self.estatus.config(text=msg)
                if out:
                    self.last_out = out; self.show_btn.config(state="normal")
            self.root.after(0, done)
        threading.Thread(target=work, daemon=True).start()

    def show_in_folder(self):
        if self.last_out and os.path.exists(self.last_out):
            try:
                subprocess.Popen(["explorer", "/select,", os.path.normpath(self.last_out)])
            except Exception:
                pass

    # ---------- проекты (чтобы вернуться и дорезать позже)
    def save_project(self):
        if not self.clips:
            messagebox.showinfo("Проект", "Список фрагментов пуст."); return
        p = filedialog.asksaveasfilename(defaultextension=".panproj", filetypes=[("Проект нарезки", "*.panproj")])
        if p:
            with open(p, "w", encoding="utf-8") as f:
                json.dump(self.clips, f, ensure_ascii=False, indent=1)

    def load_project(self):
        p = filedialog.askopenfilename(filetypes=[("Проект нарезки", "*.panproj"), ("Все файлы", "*.*")])
        if not p:
            return
        try:
            with open(p, encoding="utf-8") as f:
                data = json.load(f)
            clips, missing = [], []
            for c in data:
                if os.path.isfile(c["path"]):
                    clips.append(make_clip(c["path"], c["start"], c["end"]))
                else:
                    missing.append(os.path.basename(c["path"]))
        except Exception as e:
            messagebox.showerror("Проект", f"Не удалось открыть проект: {e}"); return
        self.clips = clips; self.refresh(select=0 if clips else None)
        if missing:
            messagebox.showwarning("Проект", "Не найдены файлы: " + ", ".join(sorted(set(missing))))

# ------------------------------------------------------------------ приложение
class App:
    def __init__(self, root):
        self.root, self.rec, self.t0, self.files, self.last_path = root, None, 0, [], None
        self.ffmpeg = find_ffmpeg()
        self.counting, self.hk, self.notice = False, None, ""
        try:
            applog.init(); applog.install_hooks(root); av_core.LOG = applog.error
            applog.info("Запуск программы")
        except Exception:
            pass
        root.title("Audio Video Recorder"); root.resizable(True, True)
        # торговая марка в левом верхнем углу
        try:   # значок окна и панели задач
            self.app_icon = tk.PhotoImage(file=resource_path("app_icon.png"))
            root.iconphoto(True, self.app_icon)
        except Exception:
            pass
        self.logo = None
        try:   # торговая марка в левом верхнем углу
            self.logo = tk.PhotoImage(file=resource_path("panacea_logo.png"))
        except Exception:
            pass
        apply_style(root)
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        w, h = min(1180, sw - 60), min(900, sh - 110)
        root.geometry(f"{w}x{h}+{(sw - w) // 2}+{max(0, (sh - h) // 2 - 20)}"); root.minsize(760, 480)
        try:     # шапка: торговая марка слева + неоновый баннер
            self.banner_img = tk.PhotoImage(data=header_art.BANNER_B64)
            self.logo_big = tk.PhotoImage(data=header_art.LOGO_B64)
            Header(root, self.banner_img, self.logo_big, bg=header_art.BG).pack(fill="x")
        except Exception as e:
            applog.exception("Не удалось показать шапку", e)
            Banner(root, "Audio Video Recorder", "Запись звука и экрана   •   Нарезка видео   •   Конвертер файлов",
                   self.logo).pack(fill="x")
        nb = self.nb = ttk.Notebook(root)
        self.build_record_tab(nb)
        self.build_screen_tab(nb)
        self.editor = Editor(self, nb); nb.add(self.editor.sf, text="Редактор")
        self.build_convert_tab(nb)
        self.build_settings_tab(nb)
        titles = ["●  Запись", "▣  Экран", "✂  Редактор нарезки", "⇄  Конвертер", "⚙  Настройки"]
        TabBar(root, nb, list(zip((nb.nametowidget(t) for t in nb.tabs()), titles))).pack(fill="x", padx=8, pady=(8, 0))
        tk.Frame(root, height=4, bg=LINE).pack(fill="x", padx=8)
        nb.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        root.after(1200, self.first_run_prompt)
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        if sys.platform == "win32":
            try:
                self.hk = Hotkeys([(0x3, 0x52, lambda: root.after(0, self.toggle)),
                                   (0x3, 0x50, lambda: root.after(0, self.toggle_pause))])   # Ctrl+Alt+R, Ctrl+Alt+P
                self.hk.start()
            except Exception as e:
                applog.exception("Горячие клавиши недоступны", e)
        self.detect_encoders()

    # ---- вкладка записи
    def build_record_tab(self, nb):
        sf = ScrollFrame(nb); nb.add(sf, text="Запись")
        f = ttk.Frame(sf.inner, padding=12); f.pack(fill="both", expand=True)
        self.folder = tk.StringVar(value=os.path.join(os.path.expanduser("~"), "Videos", "Records"))
        ttk.Label(f, text="Папка:").grid(row=0, column=0, sticky="w")
        ttk.Entry(f, textvariable=self.folder, width=44).grid(row=0, column=1, padx=6)
        Btn(f, text="Обзор…", command=lambda: self.folder.set(
            filedialog.askdirectory() or self.folder.get())).grid(row=0, column=2)

        self.mode = tk.StringVar(value="audio")
        mf = ttk.LabelFrame(f, text="Что записывать", padding=6); mf.grid(row=1, column=0, columnspan=3, sticky="ew", pady=4)
        ToggleBar(mf, self.mode, [("audio", "♫  Только звук", "blue"), ("av", "Экран + звук", "purple"),
                                  ("video", "Только экран (без звука)", "red")]).pack(fill="x")

        self.rpanel = Panel(f, show_fps=True, show_rate=False, show_speed=True)
        self.rpanel.frame.grid(row=2, column=0, columnspan=3, sticky="ew", pady=2)

        mic = ttk.LabelFrame(f, text="Микрофон", padding=8)
        mic.grid(row=3, column=0, columnspan=3, sticky="ew", pady=4)
        self.mic_on = tk.BooleanVar(value=False)
        ttk.Checkbutton(mic, text="Записывать микрофон вместе со звуком программ", variable=self.mic_on).grid(
            row=0, column=0, columnspan=3, sticky="w")
        try:
            self.mics = list_mics()
        except Exception as e:
            applog.exception("Не удалось получить список микрофонов", e); self.mics = []
        names = [n for _, n in self.mics] or ["микрофон не найден"]
        self.mic_var = tk.StringVar(value=names[0])
        ttk.Combobox(mic, textvariable=self.mic_var, values=names, state="readonly", width=48).grid(
            row=1, column=0, columnspan=3, sticky="w", pady=4)
        self.sys_gain, self.mic_gain = tk.DoubleVar(value=100), tk.DoubleVar(value=100)
        for r_, (lab, var) in enumerate((("Громкость звука программ", self.sys_gain), ("Громкость микрофона", self.mic_gain)), 2):
            ttk.Label(mic, text=lab).grid(row=r_, column=0, sticky="w")
            ttk.Scale(mic, from_=0, to=200, variable=var, length=240).grid(row=r_, column=1, padx=8, pady=2)
            val = ttk.Label(mic, text="100%", width=6); val.grid(row=r_, column=2)
            var.trace_add("write", lambda *_, v=var, l=val: l.config(text=f"{int(v.get())}%"))

        ex = ttk.LabelFrame(f, text="Дополнительно", padding=8)
        ex.grid(row=4, column=0, columnspan=3, sticky="ew", pady=4)
        self.enc_var, self.split_var, self.cd_var = tk.StringVar(value=ENCODERS["x264"]), tk.StringVar(value="Не разбивать"), tk.StringVar(value="3 секунды")
        ttk.Label(ex, text="Кодировщик видео").grid(row=0, column=0, sticky="w")
        self.enc_cb = ttk.Combobox(ex, textvariable=self.enc_var, values=[ENCODERS["x264"]], state="readonly", width=34)
        self.enc_cb.grid(row=0, column=1, padx=8, pady=2)
        ttk.Label(ex, text="Разбивать на части").grid(row=1, column=0, sticky="w")
        ttk.Combobox(ex, textvariable=self.split_var, values=list(SPLITS), state="readonly", width=34).grid(row=1, column=1, padx=8, pady=2)
        ttk.Label(ex, text="Отсчёт перед началом").grid(row=2, column=0, sticky="w")
        ttk.Combobox(ex, textvariable=self.cd_var, values=list(COUNTDOWNS), state="readonly", width=34).grid(row=2, column=1, padx=8, pady=2)
        ttk.Label(ex, wraplength=520, justify="left", text="Горячие клавиши (работают и при свёрнутом окне): "
                  "Ctrl+Alt+R — начать/остановить запись, Ctrl+Alt+P — пауза/продолжить.").grid(
            row=3, column=0, columnspan=2, sticky="w", pady=(6, 0))

        self.btn = Btn(f, text="● Начать запись", command=self.toggle, height=56)
        self.btn.grid(row=5, column=0, columnspan=2, sticky="ew", pady=8, padx=(0, 4))
        self.pbtn = Btn(f, text="⏸ Пауза", command=self.toggle_pause, height=56, state="disabled")
        self.pbtn.grid(row=5, column=2, sticky="ew", pady=8)
        self.status = ttk.Label(f, text="Готов. Область экрана — на вкладке «Экран».", wraplength=540)
        self.status.grid(row=6, column=0, columnspan=3, sticky="w")
        self.edit_btn = Btn(f, text="✂ Открыть последнюю запись в редакторе", state="disabled",
                            command=self.open_last_in_editor)
        self.edit_btn.grid(row=7, column=0, columnspan=3, sticky="w", pady=4)
        if not self.ffmpeg:
            self.status.config(text="ffmpeg.exe не найден: доступна только запись звука в WAV")
        self.mic_idx = lambda: next((i for i, n in self.mics if n == self.mic_var.get()), None)

    # ---- вкладка экрана
    def build_screen_tab(self, nb):
        sf = ScrollFrame(nb); nb.add(sf, text="Экран")
        f = ttk.Frame(sf.inner, padding=12); f.pack(fill="both", expand=True)
        self.rmode = tk.StringVar(value="Весь рабочий стол (все мониторы)")
        modes = ["Весь рабочий стол (все мониторы)", "Основной монитор", "Своя область", "Отдельное окно"]
        ttk.Label(f, text="Что снимать:").grid(row=0, column=0, sticky="w")
        ToggleBar(f, self.rmode, [(modes[0], "Весь рабочий стол", "blue"), (modes[1], "Основной монитор", "purple"),
                                  (modes[2], "Своя область", "orange"), (modes[3], "Отдельное окно", "navy")],
                  per_row=2).grid(row=0, column=1, columnspan=3, sticky="ew", padx=6, pady=4)

        a = ttk.LabelFrame(f, text="Своя область (в пикселях экрана)", padding=8)
        a.grid(row=1, column=0, columnspan=4, sticky="ew", pady=6)
        self.rx, self.ry, self.rw, self.rh = (tk.StringVar(value=v) for v in ("0", "0", "1280", "720"))
        for i, (lab, var) in enumerate((("X", self.rx), ("Y", self.ry), ("Ширина", self.rw), ("Высота", self.rh))):
            ttk.Label(a, text=lab).grid(row=0, column=i * 2, padx=4)
            ttk.Entry(a, textvariable=var, width=7).grid(row=0, column=i * 2 + 1, padx=2)
        Btn(a, text="Выделить мышью на экране…", command=self.pick_region).grid(
            row=1, column=0, columnspan=8, sticky="ew", pady=(8, 0))

        w = ttk.LabelFrame(f, text="Отдельное окно", padding=8); w.grid(row=2, column=0, columnspan=4, sticky="ew", pady=6)
        self.win = tk.StringVar()
        self.win_cb = ttk.Combobox(w, textvariable=self.win, width=42); self.win_cb.grid(row=0, column=0, padx=4)
        Btn(w, text="Обновить список", command=self.refresh_windows).grid(row=0, column=1, padx=4)

        self.cursor = tk.BooleanVar(value=True)
        ttk.Checkbutton(f, text="Записывать курсор мыши", variable=self.cursor).grid(row=3, column=0, columnspan=4, sticky="w")
        self.offset = tk.StringVar(value="0")
        o = ttk.Frame(f); o.grid(row=4, column=0, columnspan=4, sticky="w", pady=6)
        ttk.Label(o, text="Подстройка синхронизации звука, мс (+ звук позже, − раньше):").pack(side="left")
        ttk.Entry(o, textvariable=self.offset, width=7).pack(side="left", padx=6)
        ttk.Label(f, wraplength=540, justify="left", text=(
            "Разрешение, FPS, формат и качество выбираются на вкладке «Запись». Разрешение вписывается "
            "в выбранный размер с сохранением пропорций (лишнее место — чёрные поля). "
            "Для записи 4K/60 FPS без потерь нужен мощный процессор; при пропуске кадров "
            "понизьте FPS, поставьте CRF 12–16 или более быструю «Скорость x264».")).grid(
            row=5, column=0, columnspan=4, sticky="w", pady=4)
        self.refresh_windows()

    def refresh_windows(self):
        try:
            titles = list_windows()
        except Exception:
            titles = []
        self.win_cb.config(values=titles)

    def pick_region(self):
        r = select_region(self.root)
        if r:
            self.rx.set(str(r[0])); self.ry.set(str(r[1])); self.rw.set(str(r[2])); self.rh.set(str(r[3]))
            self.rmode.set("Своя область")

    def get_region(self):
        m = self.rmode.get()
        if m.startswith("Основной"):
            w, h = primary_size()
            return dict(mode="primary", x=0, y=0, w=w, h=h)
        if m == "Своя область":
            return dict(mode="area", x=int(self.rx.get()), y=int(self.ry.get()),
                        w=int(self.rw.get()), h=int(self.rh.get()))
        if m == "Отдельное окно":
            return dict(mode="window", title=self.win.get().strip())
        return dict(mode="desktop")

    # ---- запись
    def enc_key(self):
        return next((k for k, v in ENCODERS.items() if v == self.enc_var.get()), "x264")

    def detect_encoders(self):
        """Какие видеокарты умеют кодировать видео: проверяется в фоне, список в «Дополнительно» обновится сам."""
        if not self.ffmpeg:
            return

        def work():
            try:
                found = detect_hw(self.ffmpeg)
                applog.info(f"Доступные кодировщики: {found}")
                vals = [ENCODERS[k] for k in ENCODERS if found.get(k)]
                self.root.after(0, lambda: self.enc_cb.config(values=vals))
            except Exception as e:
                applog.exception("Не удалось проверить кодировщики", e)
        threading.Thread(target=work, daemon=True).start()

    def toggle(self):
        if self.counting:
            return
        self.begin() if self.rec is None else self.end()

    def toggle_pause(self):
        r = self.rec
        if not r or r.busy:
            return
        r.resume() if r.paused else r.pause()

    def begin(self):
        try:
            cfg = self.rpanel.get()
            cfg["mode"] = self.mode.get()
            cfg["cursor"] = self.cursor.get()
            cfg["av_offset_ms"] = float(self.offset.get() or 0)
            cfg["encoder"] = self.enc_key()
            cfg["mic"] = bool(self.mic_on.get()) and cfg["mode"] != "video"
            cfg["mic_index"], cfg["sys_gain"], cfg["mic_gain"] = self.mic_idx(), self.sys_gain.get(), self.mic_gain.get()
            region = self.get_region()
            if not self.ffmpeg and (cfg["mode"] != "audio" or cfg["fmt"] != "wav" or cfg["mic"]):
                messagebox.showwarning("ffmpeg", "Без ffmpeg.exe возможна только запись звука в WAV (без микрофона).")
                if cfg["mode"] != "audio":
                    return
                cfg["fmt"], cfg["mic"] = "wav", False; self.rpanel.v["fmt"].set("wav")
            if cfg["mic"] and not self.mics:
                raise ValueError("Микрофон не найден. Подключите его или отключите галочку «Записывать микрофон».")
            free = free_bytes(self.folder.get())
            if free < 1 << 30 and not messagebox.askyesno("Мало места", f"На диске свободно только {fmt_size(free)}. Всё равно начать запись?"):
                return
        except Exception as e:
            messagebox.showerror("Ошибка", str(e)); return
        self.counting = True
        self.btn.config(state="disabled")
        self.countdown(COUNTDOWNS.get(self.cd_var.get(), 0), lambda: self._begin_now(cfg, region))

    def countdown(self, n, then):
        if n <= 0:
            self.counting = False; then(); return
        w = tk.Toplevel(self.root)
        w.overrideredirect(True); w.attributes("-topmost", True)
        lab = tk.Label(w, font=("Segoe UI", 72, "bold"), fg="#FFD43B", bg="#B00014", padx=44, pady=8)
        lab.pack()
        w.geometry(f"+{self.root.winfo_screenwidth() // 2 - 90}+60")

        def step(k):
            if k <= 0:
                w.destroy(); self.counting = False; then(); return
            lab.config(text=str(k)); self.root.after(1000, lambda: step(k - 1))
        step(n)

    def _begin_now(self, cfg, region):
        try:
            r = Recorder(); r.start(self.folder.get(), cfg, self.ffmpeg, region)
            applog.info(f"Начата запись: режим {cfg['mode']}, формат {cfg['fmt']}, кодировщик {cfg['encoder']}, микрофон {cfg['mic']}")
        except Exception as e:
            applog.exception("Не удалось начать запись", e)
            self.btn.config(state="normal"); messagebox.showerror("Ошибка", str(e)); return
        self.rec, self.t0 = r, time.time()
        self.btn.config(text="■ Остановить и сохранить", color="red", state="normal")
        self.pbtn.config(state="normal"); self.tick()

    def tick(self):
        r = self.rec
        if not r:
            return
        if r.error:
            self.notice = f"Запись остановлена из-за ошибки: {r.error}"; self.end(); return
        s = int(r.elapsed())
        txt = f"{'ПАУЗА' if r.paused else 'Запись'} {s // 60:02d}:{s % 60:02d} | {r.info}" + (f" | {r.bits} бит" if r.bits else "")
        if r.has_video:
            txt += " | " + r.stats_text()
        self.status.config(text=txt)
        self.pbtn.config(text="▶ Продолжить" if r.paused else "⏸ Пауза", color="green" if r.paused else "orange",
                         state="disabled" if r.busy else "normal")
        free = free_bytes(r.out_dir)
        if free < 300 << 20:
            self.notice = f"Запись остановлена: на диске осталось мало места ({fmt_size(free)})."; self.end(); return
        rule = SPLITS.get(self.split_var.get())
        if rule and not r.paused and not r.busy:
            kind, lim = rule
            if (kind == "time" and r.part_seconds() >= lim) or (kind == "size" and r.part_size() >= lim):
                r.rotate()
        self.root.after(500, self.tick)

    def end(self):
        r, self.rec = self.rec, None
        self.btn.config(state="disabled"); self.pbtn.config(state="disabled", text="⏸ Пауза", color="orange")
        self.status.config(text="Сохранение… (может занять время)")
        notice, self.notice = self.notice, ""

        def work():
            paths = []
            try:
                paths = r.stop()
                res = "Сохранено:\n" + "\n".join(paths)
                applog.info("Запись сохранена: " + "; ".join(paths))
            except Exception as e:
                res = f"Ошибка: {e}"
            if notice:
                res = notice + "\n" + res

            def done():
                self.btn.config(text="● Начать запись", state="normal", color="green"); self.status.config(text=res)
                if paths:
                    self.last_path = paths[0]; self.edit_btn.config(state="normal")
            self.root.after(0, done)
        threading.Thread(target=work, daemon=True).start()

    def on_close(self):
        if self.rec is not None:
            if not messagebox.askyesno("Выход", "Идёт запись. Остановить, сохранить и выйти?"):
                return
            try:
                self.rec.stop()
            except Exception as e:
                applog.exception("Не удалось сохранить запись при выходе", e)
        if self.hk:
            self.hk.stop()
        self.root.destroy()

    def open_last_in_editor(self):
        if self.last_path and os.path.exists(self.last_path):
            self.nb.select(self.editor.sf); self.editor.load(self.last_path)

    # ---- вкладка настроек: обновление программы
    def build_settings_tab(self, nb):
        sf = ScrollFrame(nb); nb.add(sf, text="Настройки")
        f = ttk.Frame(sf.inner, padding=12); f.pack(fill="both", expand=True)
        self.build_no = updater.current_build([app_dir(), getattr(sys, "_MEIPASS", app_dir())])
        ttk.Label(f, text="Обновление программы", font=("Segoe UI", 13, "bold")).pack(anchor="w", pady=(0, 2))
        ttk.Label(f, text=f"Установленная версия: сборка {self.build_no}" if self.build_no else
                  "Установленная версия: запуск из исходников").pack(anchor="w", pady=(4, 8))
        ttk.Label(f, wraplength=560, justify="left", text=(
            "Кнопка проверяет, есть ли на GitHub новая версия, скачивает её, заменяет файлы программы и запускает "
            "её заново. Ваши настройки не затрагиваются.")).pack(anchor="w")
        ttk.Label(f, text="Ярлык", font=("Segoe UI", 13, "bold")).pack(anchor="w", pady=(0, 4))
        ttk.Label(f, wraplength=560, justify="left", text="Создаёт значок программы на рабочем столе. "
                  "После обновления программы ярлык остаётся рабочим.").pack(anchor="w")
        Btn(f, text="Создать ярлык на рабочем столе", command=self.make_shortcut, height=48).pack(fill="x", pady=(8, 18))
        self.ubtn = Btn(f, text="Обновить приложение", command=self.do_update, height=56)
        self.ubtn.pack(fill="x", pady=14)
        self.upb = ttk.Progressbar(f, maximum=100); self.upb.pack(fill="x")
        self.ustatus = ttk.Label(f, text="", wraplength=560, justify="left"); self.ustatus.pack(anchor="w", pady=8)
        b = updater.backup_build() if updater.has_backup() else 0
        ttk.Label(f, text=(f"Прежняя версия сохранена: сборка {b}" if b else "Прежняя версия сохраняется при обновлении")
                  if updater.has_backup() else "Прежняя версия появится после первого обновления").pack(anchor="w")
        Btn(f, text="Вернуть прежнюю версию", command=self.do_rollback, height=44).pack(fill="x", pady=(6, 18))
        ttk.Label(f, text="Журнал ошибок", font=("Segoe UI", 13, "bold")).pack(anchor="w")
        ttk.Label(f, wraplength=560, justify="left", text="Если что-то не работает: нажмите «Скопировать журнал» и вставьте текст "
                  "в сообщение — по нему сразу видно, в чём причина.").pack(anchor="w")
        Btn(f, text="Скопировать журнал", command=self.copy_log, height=44).pack(fill="x", pady=(6, 4))
        Btn(f, text="Открыть папку журнала", command=self.open_log_folder, height=44).pack(fill="x")

    def make_shortcut(self):
        if not getattr(sys, "frozen", False):
            messagebox.showinfo("Ярлык", "Ярлык создаётся из собранной программы (AudioVideoRecorder.exe), "
                                "а не при запуске из исходников."); return
        exe = sys.executable

        def work():
            try:
                path = shortcut.create(exe)
                self.root.after(0, lambda p=path: messagebox.showinfo("Ярлык", f"Ярлык создан:\n{p}"))
            except Exception as e:
                self.root.after(0, lambda m=str(e): messagebox.showerror("Ярлык", f"Не удалось создать ярлык: {m}"))
        threading.Thread(target=work, daemon=True).start()

    def first_run_prompt(self):
        """При самом первом запуске предлагаем ярлык на рабочем столе (один раз)."""
        if not getattr(sys, "frozen", False):
            return
        flag = os.path.join(os.environ.get("APPDATA", app_dir()), "AudioVideoRecorder", "first_run.flag")
        if os.path.exists(flag):
            return
        try:
            os.makedirs(os.path.dirname(flag), exist_ok=True)
            with open(flag, "w") as f:
                f.write("1")
        except Exception:
            pass
        if messagebox.askyesno("Ярлык", "Создать ярлык программы на рабочем столе?"):
            self.make_shortcut()

    def copy_log(self):
        self.root.clipboard_clear(); self.root.clipboard_append(applog.report(self.build_no)); self.root.update()
        messagebox.showinfo("Журнал", "Журнал скопирован. Вставьте его в сообщение (Ctrl+V).")

    def open_log_folder(self):
        try:
            os.makedirs(applog.log_dir(), exist_ok=True); os.startfile(applog.log_dir())
        except Exception as e:
            messagebox.showerror("Журнал", f"Не удалось открыть папку: {e}")

    def do_rollback(self):
        if not getattr(sys, "frozen", False):
            messagebox.showinfo("Откат", "Откат работает в собранной программе (AudioVideoRecorder.exe)."); return
        if self.rec is not None:
            messagebox.showinfo("Откат", "Сначала остановите запись."); return
        if not updater.has_backup():
            messagebox.showinfo("Откат", "Прежней версии пока нет: она сохраняется при первом обновлении."); return
        b = updater.backup_build()
        if messagebox.askyesno("Откат", f"Вернуть прежнюю версию{f' (сборка {b})' if b else ''}? Программа перезапустится."):
            try:
                updater.launch(updater.prepare_rollback(app_dir())); self.root.destroy()
            except Exception as e:
                messagebox.showerror("Откат", str(e))

    def _u_done(self, msg):
        self.ubtn.config(state="normal"); self.ustatus.config(text=msg)

    def do_update(self):
        if not getattr(sys, "frozen", False):
            messagebox.showinfo("Обновление", "Обновление работает в собранной программе (AudioVideoRecorder.exe), "
                                "а не при запуске из исходников."); return
        if self.rec is not None:
            messagebox.showinfo("Обновление", "Сначала остановите запись."); return
        self.ubtn.config(state="disabled"); self.upb.config(value=0); self.ustatus.config(text="Проверяю обновления…")

        def work():
            try:
                r = updater.fetch_latest()
                if r["build"] <= self.build_no:
                    msg = f"У вас последняя версия (сборка {self.build_no})."
                    self.root.after(0, lambda m=msg: self._u_done(m)); return
                self.root.after(0, lambda: self.ustatus.config(text=f"Найдена сборка {r['build']}. Скачиваю…"))
                zp = os.path.join(tempfile.gettempdir(), "AudioVideoRecorder_update.zip")
                updater.download(r["url"], zp, lambda d, t: self.root.after(0, lambda v=(d * 100 / t if t else 0): self.upb.config(value=v)),
                                 sha256=r.get("sha256", ""))
                bat = updater.prepare_update(zp, app_dir(), old_build=self.build_no)
                self.root.after(0, lambda: self._u_ready(bat, r["build"], r.get("notes", "")))
            except Exception as e:
                msg = f"Ошибка: {e}"
                self.root.after(0, lambda m=msg: self._u_done(m))
        threading.Thread(target=work, daemon=True).start()

    def _u_ready(self, bat, build, notes=""):
        self._u_done(f"Сборка {build} загружена.")
        news = f"\n\nЧто нового:\n{notes}" if notes else ""
        if messagebox.askyesno("Обновление", f"Сборка {build} загружена.{news}\n\nУстановить и перезапустить программу?"):
            updater.launch(bat)
            self.root.destroy()

    # ---- вкладка конвертера
    def build_convert_tab(self, nb):
        sf = ScrollFrame(nb); nb.add(sf, text="Конвертер файлов")
        f = ttk.Frame(sf.inner, padding=12); f.pack(fill="both", expand=True)
        ttk.Label(f, text="Любые аудио и видео файлы (всё, что понимает ffmpeg):").grid(row=0, column=0, columnspan=3, sticky="w")
        lf = ttk.Frame(f); lf.grid(row=1, column=0, columnspan=3, sticky="ew", pady=4)
        self.lb = tk.Listbox(lf, height=5, width=70, selectmode="extended")
        sb = ttk.Scrollbar(lf, command=self.lb.yview); self.lb.config(yscrollcommand=sb.set)
        self.lb.pack(side="left"); sb.pack(side="left", fill="y")
        bf = ttk.Frame(f); bf.grid(row=2, column=0, columnspan=3, sticky="w")
        Btn(bf, text="Добавить файлы…", command=self.add_files).pack(side="left", padx=2)
        Btn(bf, text="Убрать выбранные", command=self.remove_files).pack(side="left", padx=2)
        Btn(bf, text="Очистить", command=self.clear_files).pack(side="left", padx=2)

        self.out = tk.StringVar(value=os.path.join(os.path.expanduser("~"), "Videos", "Converted"))
        ttk.Label(f, text="Сохранять в:").grid(row=3, column=0, sticky="w", pady=6)
        ttk.Entry(f, textvariable=self.out, width=44).grid(row=3, column=1, padx=6)
        Btn(f, text="Обзор…", command=lambda: self.out.set(
            filedialog.askdirectory() or self.out.get())).grid(row=3, column=2)

        self.cmode = tk.StringVar(value="video")
        mf = ttk.Frame(f); mf.grid(row=4, column=0, columnspan=3, sticky="w")
        ToggleBar(mf, self.cmode, [("audio", "Только звук (вытащить из видео)", "purple"),
                                   ("video", "Видео (конвертировать)", "blue")]).pack(fill="x")

        self.cpanel = Panel(f, show_fps=False, show_rate=True, show_speed=False)
        self.cpanel.frame.grid(row=5, column=0, columnspan=3, sticky="ew", pady=4)
        self.cbtn = Btn(f, text="Конвертировать", command=self.convert, height=50)
        self.cbtn.grid(row=6, column=0, columnspan=3, sticky="ew", pady=6, ipady=4)
        self.cstatus = ttk.Label(f, text="", wraplength=540); self.cstatus.grid(row=7, column=0, columnspan=3, sticky="w")
        self.log = tk.Text(f, height=5, width=70, state="disabled"); self.log.grid(row=8, column=0, columnspan=3, pady=4)

    def add_files(self):
        pats = tuple(f"*.{e}" for e in AUDIO_EXT + VIDEO_EXT)
        for p in filedialog.askopenfilenames(filetypes=[("Аудио и видео", pats), ("Все файлы", "*.*")]):
            if p not in self.files:
                self.files.append(p); self.lb.insert("end", p)

    def remove_files(self):
        for i in reversed(self.lb.curselection()):
            self.lb.delete(i); del self.files[i]

    def clear_files(self):
        self.lb.delete(0, "end"); self.files.clear()

    def logline(self, text):
        self.log.config(state="normal"); self.log.insert("end", text + "\n"); self.log.see("end")
        self.log.config(state="disabled")

    def convert(self):
        if not self.ffmpeg:
            messagebox.showerror("ffmpeg", "Не найден ffmpeg.exe (должен лежать рядом с программой)."); return
        if not self.files:
            messagebox.showinfo("Конвертер", "Добавьте файлы."); return
        try:
            cfg = self.cpanel.get()
        except Exception as e:
            messagebox.showerror("Ошибка", str(e)); return
        files, mode, outdir, rate = list(self.files), self.cmode.get(), self.out.get(), cfg["rate"]
        self.cbtn.config(state="disabled")

        def work():
            ok = 0
            for i, src in enumerate(files, 1):
                self.root.after(0, lambda i=i, s=src: self.cstatus.config(
                    text=f"[{i}/{len(files)}] {os.path.basename(s)}…"))
                try:
                    out = convert_file(self.ffmpeg, src, outdir, mode, cfg, rate, preset="medium")
                    ok += 1; msg = f"✓ {os.path.basename(src)} → {out}"
                except Exception as e:
                    msg = f"✗ {os.path.basename(src)}: {e}"
                self.root.after(0, lambda m=msg: self.logline(m))
            self.root.after(0, lambda: (self.cbtn.config(state="normal"),
                                        self.cstatus.config(text=f"Готово: {ok} из {len(files)}. Папка: {outdir}")))
        threading.Thread(target=work, daemon=True).start()


if __name__ == "__main__":
    root = tk.Tk(); App(root); root.mainloop()
