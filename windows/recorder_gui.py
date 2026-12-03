"""System Audio Recorder (Windows): запись звука/экрана в любые форматы + конвертер любых аудио/видео файлов."""
import datetime
import os
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
import wave
from tkinter import filedialog, messagebox, ttk

import pyaudiowpatch as pyaudio

from av_core import (AUDIO_EXT, AUDIO_FORMATS, CONTAINER_CODECS, NOWIN, PRESETS, VIDEO_CONTAINERS,
                     VIDEO_EXT, convert_file, encode_audio_file, mux_recording)

PA = {16: pyaudio.paInt16, 24: pyaudio.paInt24, 32: pyaudio.paInt32}


def app_dir():
    return os.path.dirname(sys.executable if getattr(sys, "frozen", False) else os.path.abspath(__file__))


def find_ffmpeg():
    local = os.path.join(app_dir(), "ffmpeg.exe")
    return local if os.path.isfile(local) else shutil.which("ffmpeg")


def find_loopback(p):
    wasapi = p.get_host_api_info_by_type(pyaudio.paWASAPI)
    sp = p.get_device_info_by_index(wasapi["defaultOutputDevice"])
    if sp.get("isLoopbackDevice"):
        return sp
    for d in p.get_loopback_device_info_generator():
        if sp["name"] in d["name"]:
            return d
    raise RuntimeError("Не найдено устройство вывода звука для записи")


# ------------------------------------------------------------------ запись
class Recorder:
    def start(self, out_dir, cfg, ffmpeg):
        os.makedirs(out_dir, exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        self.base = os.path.join(out_dir, f"rec_{stamp}")
        self.wav, self.vid = self.base + ".wav", self.base + "_video.mkv"
        self.cfg, self.ffmpeg = cfg, ffmpeg
        self.p = pyaudio.PyAudio()
        dev = find_loopback(self.p)
        rate, ch = int(dev["defaultSampleRate"]), dev["maxInputChannels"]
        self.info = f"{dev['name']} | {rate} Гц"
        self.wf = self.stream = self.ff = None
        last = None
        for b in [x for x in (32, 24, 16) if x <= cfg["bits"]]:
            wf = wave.open(self.wav, "wb")
            wf.setnchannels(ch); wf.setsampwidth(b // 8); wf.setframerate(rate)

            def cb(data, n, t, s, wf=wf):
                wf.writeframes(data)
                return (data, pyaudio.paContinue)
            try:
                self.stream = self.p.open(format=PA[b], channels=ch, rate=rate, frames_per_buffer=1024,
                                          input=True, input_device_index=dev["index"], stream_callback=cb)
                self.wf, self.bits = wf, b
                break
            except Exception as e:
                last = e; wf.close()
        if not self.stream:
            raise RuntimeError(f"Не удалось открыть звук: {last}")
        if cfg["video"]:
            pix = "yuv444p" if cfg["crf"] == 0 else "yuv420p"
            self.ff = subprocess.Popen(
                [ffmpeg, "-y", "-f", "gdigrab", "-framerate", str(cfg["fps"]), "-i", "desktop",
                 "-c:v", "libx264", "-preset", cfg["vpreset"], "-crf", str(cfg["crf"]), "-pix_fmt", pix, self.vid],
                stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NOWIN)

    def stop(self):
        self.stream.stop_stream(); self.stream.close(); self.wf.close(); self.p.terminate()
        if self.ff:
            try:
                self.ff.communicate(input=b"q", timeout=30)
            except Exception:
                self.ff.kill()
        if not self.ffmpeg:
            return self.wav
        try:
            if self.cfg["video"]:
                return mux_recording(self.ffmpeg, self.vid, self.wav, self.base, self.cfg, self.bits)
            return encode_audio_file(self.ffmpeg, self.wav, self.base, self.cfg, self.bits)
        except Exception as e:
            raise RuntimeError(f"{e}. Исходные файлы сохранены: {self.base}*")


# ------------------------------------------------------------------ панель настроек
class Panel:
    def __init__(self, parent, show_fps, show_rate):
        self.frame = ttk.Frame(parent)
        self.v = {k: tk.StringVar() for k in ("preset", "bits", "fmt", "abr", "container", "vcodec", "crf", "fps", "rate")}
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
            self._row(b, 1, 1, "FPS", self.v["fps"], ["15", "24", "30", "60"])
        self.apply_preset()

    def _row(self, parent, r, c, label, var, vals):
        ttk.Label(parent, text=label).grid(row=r, column=c * 2, sticky="w", padx=4, pady=2)
        cb = ttk.Combobox(parent, textvariable=var, values=vals, width=11)
        cb.grid(row=r, column=c * 2 + 1, padx=4)
        return cb

    def on_container(self, *_):
        codecs = CONTAINER_CODECS[self.v["container"].get()]
        self.codec_cb.config(values=codecs)
        if self.v["vcodec"].get() not in codecs:
            self.v["vcodec"].set(codecs[0])

    def apply_preset(self, *_):
        c = PRESETS[self.v["preset"].get()]
        for k in ("bits", "fmt", "abr", "crf", "fps", "container", "vcodec"):
            self.v[k].set(c[k])
        self.vpreset = c["vpreset"]
        self.on_container()

    def get(self):
        v = {k: x.get() for k, x in self.v.items()}
        rate = None if v["rate"] in ("", "оригинал") else int(v["rate"])
        if v["fmt"] not in AUDIO_FORMATS:
            raise ValueError("Выберите формат звука из списка")
        return dict(bits=int(v["bits"]), fmt=v["fmt"], abr=v["abr"], container=v["container"],
                    vcodec=v["vcodec"], crf=int(v["crf"]), fps=int(v["fps"] or 30),
                    vpreset=self.vpreset, rate=rate)


# ------------------------------------------------------------------ приложение
class App:
    def __init__(self, root):
        self.root, self.rec, self.t0, self.files = root, None, 0, []
        self.ffmpeg = find_ffmpeg()
        root.title("System Audio Recorder"); root.resizable(False, False)
        nb = ttk.Notebook(root); nb.pack(padx=8, pady=8)
        self.build_record_tab(nb)
        self.build_convert_tab(nb)

    # ---- вкладка записи
    def build_record_tab(self, nb):
        f = ttk.Frame(nb, padding=12); nb.add(f, text="  Запись  ")
        self.folder = tk.StringVar(value=os.path.join(os.path.expanduser("~"), "Music", "Records"))
        ttk.Label(f, text="Папка:").grid(row=0, column=0, sticky="w")
        ttk.Entry(f, textvariable=self.folder, width=44).grid(row=0, column=1, padx=6)
        ttk.Button(f, text="Обзор…", command=lambda: self.folder.set(
            filedialog.askdirectory() or self.folder.get())).grid(row=0, column=2)
        self.rpanel = Panel(f, show_fps=True, show_rate=False)
        self.rpanel.frame.grid(row=1, column=0, columnspan=3, sticky="ew", pady=4)
        self.video = tk.BooleanVar(value=False)
        ttk.Checkbutton(f, text="Записывать ещё и экран (видео)", variable=self.video).grid(
            row=2, column=0, columnspan=3, sticky="w")
        self.btn = ttk.Button(f, text="● Начать запись", command=self.toggle)
        self.btn.grid(row=3, column=0, columnspan=3, sticky="ew", pady=8, ipady=6)
        self.status = ttk.Label(f, text="Готов", wraplength=520)
        self.status.grid(row=4, column=0, columnspan=3, sticky="w")
        if not self.ffmpeg:
            self.status.config(text="ffmpeg.exe не найден: доступна только запись в WAV без видео")

    def toggle(self):
        self.begin() if self.rec is None else self.end()

    def begin(self):
        try:
            cfg = self.rpanel.get()
            cfg["video"] = self.video.get()
            if not self.ffmpeg and (cfg["video"] or cfg["fmt"] != "wav"):
                messagebox.showwarning("ffmpeg", "Без ffmpeg.exe возможна только запись WAV без видео.")
                cfg["fmt"], cfg["video"] = "wav", False
                self.rpanel.v["fmt"].set("wav"); self.video.set(False)
            r = Recorder(); r.start(self.folder.get(), cfg, self.ffmpeg)
        except Exception as e:
            messagebox.showerror("Ошибка", str(e)); return
        self.rec, self.t0 = r, time.time()
        self.btn.config(text="■ Остановить и сохранить"); self.tick()

    def tick(self):
        if self.rec:
            s = int(time.time() - self.t0)
            self.status.config(text=f"Запись {s // 60:02d}:{s % 60:02d} | {self.rec.info} | {self.rec.bits} бит")
            self.root.after(500, self.tick)

    def end(self):
        r, self.rec = self.rec, None
        self.btn.config(state="disabled"); self.status.config(text="Сохранение… (может занять время)")

        def work():
            try:
                res = f"Сохранено: {r.stop()}"
            except Exception as e:
                res = f"Ошибка: {e}"
            self.root.after(0, lambda: (self.btn.config(text="● Начать запись", state="normal"),
                                        self.status.config(text=res)))
        threading.Thread(target=work, daemon=True).start()

    # ---- вкладка конвертера
    def build_convert_tab(self, nb):
        f = ttk.Frame(nb, padding=12); nb.add(f, text="  Конвертер файлов  ")
        ttk.Label(f, text="Любые аудио и видео файлы (всё, что понимает ffmpeg):").grid(row=0, column=0, columnspan=3, sticky="w")
        lf = ttk.Frame(f); lf.grid(row=1, column=0, columnspan=3, sticky="ew", pady=4)
        self.lb = tk.Listbox(lf, height=5, width=70, selectmode="extended")
        sb = ttk.Scrollbar(lf, command=self.lb.yview); self.lb.config(yscrollcommand=sb.set)
        self.lb.pack(side="left"); sb.pack(side="left", fill="y")
        bf = ttk.Frame(f); bf.grid(row=2, column=0, columnspan=3, sticky="w")
        ttk.Button(bf, text="Добавить файлы…", command=self.add_files).pack(side="left", padx=2)
        ttk.Button(bf, text="Убрать выбранные", command=self.remove_files).pack(side="left", padx=2)
        ttk.Button(bf, text="Очистить", command=self.clear_files).pack(side="left", padx=2)

        self.out = tk.StringVar(value=os.path.join(os.path.expanduser("~"), "Music", "Converted"))
        ttk.Label(f, text="Сохранять в:").grid(row=3, column=0, sticky="w", pady=6)
        ttk.Entry(f, textvariable=self.out, width=44).grid(row=3, column=1, padx=6)
        ttk.Button(f, text="Обзор…", command=lambda: self.out.set(
            filedialog.askdirectory() or self.out.get())).grid(row=3, column=2)

        self.mode = tk.StringVar(value="audio")
        mf = ttk.Frame(f); mf.grid(row=4, column=0, columnspan=3, sticky="w")
        ttk.Radiobutton(mf, text="Только звук (в т.ч. вытащить из видео)", variable=self.mode, value="audio").pack(side="left")
        ttk.Radiobutton(mf, text="Видео (конвертировать)", variable=self.mode, value="video").pack(side="left", padx=12)

        self.cpanel = Panel(f, show_fps=False, show_rate=True)
        self.cpanel.frame.grid(row=5, column=0, columnspan=3, sticky="ew", pady=4)
        self.cbtn = ttk.Button(f, text="Конвертировать", command=self.convert)
        self.cbtn.grid(row=6, column=0, columnspan=3, sticky="ew", pady=6, ipady=4)
        self.cstatus = ttk.Label(f, text="", wraplength=520); self.cstatus.grid(row=7, column=0, columnspan=3, sticky="w")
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
        files, mode, outdir, rate = list(self.files), self.mode.get(), self.out.get(), cfg["rate"]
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
