"""Ядро: форматы, разрешения, аргументы ffmpeg, захват экрана, конвертер. Без GUI и звуковых библиотек."""
import os
import shutil
import subprocess

# ---------- Форматы ----------
AUDIO_FORMATS = {  # имя -> расширение
    "wav": ".wav", "flac": ".flac", "mp3": ".mp3", "aac": ".m4a", "alac": ".m4a",
    "opus": ".opus", "ogg": ".ogg", "wma": ".wma", "aiff": ".aiff", "ac3": ".ac3", "mp2": ".mp2",
}
LIMITED_RATE = {"mp3", "ac3", "mp2", "opus", "wma", "aac"}  # не умеют 96/192 кГц

VIDEO_CONTAINERS = ["mkv", "mp4", "mov", "avi", "webm", "ts"]
CONTAINER_CODECS = {
    "mkv": ["h264", "h265", "vp9"],
    "mp4": ["h264", "h265", "vp9"],
    "mov": ["h264", "h265"],
    "avi": ["h264"],
    "webm": ["vp9"],
    "ts": ["h264", "h265"],
}
CONTAINER_AUDIO = {"mp4": "aac", "mov": "aac", "avi": "mp3", "webm": "opus", "ts": "aac"}

AUDIO_EXT = ("mp3 wav flac aac m4a ogg oga opus wma aiff aif ape alac amr ac3 eac3 dts mka mp2 wv "
             "weba caf au tta mpc spx m4b").split()
VIDEO_EXT = ("mp4 mkv avi mov wmv flv webm mpg mpeg m4v 3gp 3g2 ts mts m2ts vob ogv asf rm rmvb "
             "divx mxf f4v").split()

# Стандартные разрешения (вписываются с сохранением пропорций, свободное место — чёрные поля)
RESOLUTIONS = {
    "Исходное (как на экране)": None,
    "7680×4320 (8K UHD)": (7680, 4320),
    "5120×2880 (5K)": (5120, 2880),
    "4096×2160 (4K DCI)": (4096, 2160),
    "3840×2160 (4K UHD)": (3840, 2160),
    "3440×1440 (UWQHD 21:9)": (3440, 1440),
    "2560×1600 (WQXGA 16:10)": (2560, 1600),
    "2560×1440 (QHD / 2K)": (2560, 1440),
    "2560×1080 (UWFHD 21:9)": (2560, 1080),
    "1920×1200 (WUXGA 16:10)": (1920, 1200),
    "1920×1080 (Full HD)": (1920, 1080),
    "1680×1050 (WSXGA+ 16:10)": (1680, 1050),
    "1600×900 (HD+)": (1600, 900),
    "1440×900 (WXGA+ 16:10)": (1440, 900),
    "1366×768 (WXGA)": (1366, 768),
    "1280×1024 (SXGA 5:4)": (1280, 1024),
    "1280×800 (WXGA 16:10)": (1280, 800),
    "1280×720 (HD 720p)": (1280, 720),
    "1024×768 (XGA 4:3)": (1024, 768),
    "1024×576": (1024, 576),
    "854×480 (480p)": (854, 480),
    "800×600 (SVGA 4:3)": (800, 600),
    "640×360 (360p)": (640, 360),
    "426×240 (240p)": (426, 240),
}
NATIVE_RES = "Исходное (как на экране)"

PRESETS = {
    "Низкое":       dict(bits=16, fmt="mp3",  abr="128k", crf=28, fps=24, vpreset="veryfast",  container="mp4", vcodec="h264", res=NATIVE_RES),
    "Среднее":      dict(bits=16, fmt="aac",  abr="192k", crf=23, fps=30, vpreset="veryfast",  container="mp4", vcodec="h264", res=NATIVE_RES),
    "Высокое":      dict(bits=24, fmt="flac", abr="320k", crf=16, fps=30, vpreset="fast",      container="mkv", vcodec="h264", res=NATIVE_RES),
    "Максимальное": dict(bits=32, fmt="flac", abr="320k", crf=0,  fps=60, vpreset="ultrafast", container="mkv", vcodec="h264", res=NATIVE_RES),
}
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
LOG = None  # сюда программа ставит функцию журнала: LOG("текст")


def _log(msg):
    if LOG:
        try:
            LOG(msg)
        except Exception:
            pass


# ---------- Аудио ----------
def audio_args(fmt, abr, bits, rate=None):
    a = []
    if rate and (fmt not in LIMITED_RATE or rate in (32000, 44100, 48000)):
        a += ["-ar", str(rate)]
    if fmt == "wav":
        a += ["-c:a", f"pcm_s{bits}le"]
    elif fmt == "aiff":
        a += ["-c:a", f"pcm_s{bits}be"]
    elif fmt == "flac":
        a += ["-c:a", "flac", "-compression_level", "12", "-sample_fmt", "s16" if bits == 16 else "s32"]
    elif fmt == "alac":
        a += ["-c:a", "alac", "-sample_fmt", "s16p" if bits == 16 else "s32p"]
    elif fmt == "mp3":
        a += ["-c:a", "libmp3lame", "-b:a", abr]
    elif fmt == "aac":
        a += ["-c:a", "aac", "-b:a", abr]
    elif fmt == "opus":
        a += ["-c:a", "libopus", "-b:a", abr]
    elif fmt == "ogg":  # Vorbis надёжнее в режиме качества, чем с фиксированным битрейтом
        q = {"96k": "2", "128k": "4", "192k": "6", "256k": "8", "320k": "10"}.get(abr, "8")
        a += ["-c:a", "libvorbis", "-q:a", q]
    elif fmt == "wma":
        a += ["-c:a", "wmav2", "-b:a", abr]
    elif fmt == "ac3":
        a += ["-c:a", "ac3", "-b:a", abr]
    elif fmt == "mp2":
        a += ["-c:a", "mp2", "-b:a", abr]
    else:
        raise ValueError(f"Неизвестный формат звука: {fmt}")
    return a


def video_audio_fmt(container, user_fmt):
    forced = CONTAINER_AUDIO.get(container)
    if forced:
        return forced
    return "flac" if user_fmt == "wma" else user_fmt  # mkv


# ---------- Видео ----------
def scale_filter(res):
    """Фильтр масштаба. Всегда даёт чётные размеры (нужны для yuv420p)."""
    wh = RESOLUTIONS.get(res) if res else None
    if not wh:
        return "scale=trunc(iw/2)*2:trunc(ih/2)*2,setsar=1"
    w, h = wh
    return (f"scale={w}:{h}:force_original_aspect_ratio=decrease:flags=lanczos,"
            f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1")


def video_args(codec, crf, preset, container):
    if codec == "h265":
        v = ["-c:v", "libx265", "-preset", preset, "-crf", str(crf), "-pix_fmt", "yuv420p"]
        if crf == 0:
            v += ["-x265-params", "lossless=1"]
        if container in ("mp4", "mov"):
            v += ["-tag:v", "hvc1"]
    elif codec == "vp9":
        v = ["-c:v", "libvpx-vp9", "-crf", str(min(crf, 63)), "-b:v", "0", "-pix_fmt", "yuv420p",
             "-row-mt", "1", "-deadline", "good", "-cpu-used", "2"]
        if crf == 0:
            v += ["-lossless", "1"]
    else:
        v = ["-c:v", "libx264", "-preset", preset, "-crf", str(crf),
             "-pix_fmt", "yuv444p" if crf == 0 else "yuv420p"]
    return v


def fix_codec(container, codec):
    allowed = CONTAINER_CODECS[container]
    return codec if codec in allowed else allowed[0]


def final_video_args(cfg):
    """Как довести временное видео (x264, mkv) до выбранного контейнера/кодека."""
    container = cfg["container"]
    codec = fix_codec(container, cfg["vcodec"])
    if codec == "h264":
        return ["-c:v", "copy"] + (["-bsf:v", "h264_mp4toannexb"] if container == "avi" else [])
    return video_args(codec, cfg["crf"], "fast", container)


# ---------- Захват экрана ----------
ENCODERS = {"x264": "Процессор (x264)", "nvenc": "Видеокарта NVIDIA (NVENC)",
            "qsv": "Видеокарта Intel (Quick Sync)", "amf": "Видеокарта AMD (AMF)"}


def hw_args(kind, crf):
    """Аппаратное кодирование H.264 для захвата экрана: качество задаётся постоянным квантованием."""
    q = str(min(51, max(1, int(crf))))
    if kind == "nvenc":
        return ["-c:v", "h264_nvenc", "-preset", "p4", "-rc", "constqp", "-qp", q, "-pix_fmt", "yuv420p"]
    if kind == "qsv":
        return ["-c:v", "h264_qsv", "-preset", "veryfast", "-global_quality", q, "-pix_fmt", "nv12"]
    if kind == "amf":
        return ["-c:v", "h264_amf", "-quality", "balanced", "-rc", "cqp", "-qp_i", q, "-qp_p", q, "-qp_b", q,
                "-pix_fmt", "yuv420p"]
    raise ValueError(f"неизвестный кодировщик: {kind}")


def detect_hw(ff):
    """Какие кодировщики реально работают на этом компьютере (пробное кодирование нескольких кадров)."""
    found = {"x264": True}
    for kind, enc in (("nvenc", "h264_nvenc"), ("qsv", "h264_qsv"), ("amf", "h264_amf")):
        try:
            r = subprocess.run([ff, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                                "color=c=black:s=256x256:r=10:d=0.4", "-frames:v", "3", "-c:v", enc, "-f", "null", "-"],
                               capture_output=True, timeout=20, creationflags=NOWIN)
            found[kind] = r.returncode == 0
        except Exception:
            found[kind] = False
    return found


def capture_out_args(cfg, out):
    """Всё, что идёт после входа: масштаб + кодирование (процессор x264 или видеокарта)."""
    enc = cfg.get("encoder", "x264")
    gop = ["-g", str(max(1, int(cfg["fps"])))]
    if enc != "x264":
        return ["-vf", scale_filter(cfg.get("res")), *hw_args(enc, cfg["crf"]), *gop, out]
    pix = "yuv444p" if cfg["crf"] == 0 else "yuv420p"
    return ["-vf", scale_filter(cfg.get("res")), "-c:v", "libx264", "-preset", cfg["vpreset"],
            "-crf", str(cfg["crf"]), *gop, "-pix_fmt", pix, out]


class ProgressTracker:
    """Разбирает вывод ffmpeg -progress: сколько кадров записано и сколько пропущено."""

    def __init__(self):
        self.frames = self.drop = self.dup = 0
        self.speed = ""

    def feed(self, line):
        if "=" not in line:
            return
        k, v = line.strip().split("=", 1)
        if k in ("frame", "drop_frames", "dup_frames"):
            try:
                n = int(v)
            except ValueError:
                return
            if k == "frame":
                self.frames = n
            elif k == "drop_frames":
                self.drop = n
            else:
                self.dup = n
        elif k == "speed":
            self.speed = v

    def summary(self):
        s = f"кадров {self.frames}"
        if self.drop:
            s += f", пропущено {self.drop}"
        if self.speed and self.speed != "N/A":
            s += f", скорость {self.speed}"
        return s


def capture_cmd(ff, out, cfg, region):
    """region: {'mode': 'desktop'|'primary'|'area'|'window', 'x','y','w','h','title'}"""
    cmd = [ff, "-y", "-progress", "pipe:1", "-nostats", "-f", "gdigrab", "-framerate", str(cfg["fps"]),
           "-draw_mouse", "1" if cfg.get("cursor", True) else "0"]
    mode = region.get("mode", "desktop")
    if mode in ("primary", "area"):
        x, y, w, h = (int(region[k]) for k in ("x", "y", "w", "h"))
        w -= w % 2
        h -= h % 2
        if w < 16 or h < 16:
            raise ValueError("Область записи слишком мала (минимум 16×16)")
        cmd += ["-offset_x", str(x), "-offset_y", str(y), "-video_size", f"{w}x{h}"]
    if mode == "window":
        if not region.get("title"):
            raise ValueError("Выберите окно для записи")
        src = "title=" + region["title"]
    else:
        src = "desktop"
    return cmd + ["-i", src] + capture_out_args(cfg, out)


# ---------- Запуск ffmpeg ----------
def unique_path(path):
    if not os.path.exists(path):
        return path
    base, ext = os.path.splitext(path)
    i = 1
    while os.path.exists(f"{base}_{i}{ext}"):
        i += 1
    return f"{base}_{i}{ext}"


def run_ffmpeg(cmd):
    r = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
                       errors="replace", creationflags=NOWIN)
    if r.returncode != 0:
        err = r.stderr or ""
        lines = [l for l in err.strip().splitlines() if l.strip()]
        _log(f"ffmpeg завершился с кодом {r.returncode}: {' '.join(str(c) for c in cmd[:14])} ...\n" + "\n".join(lines[-15:]))
        if "matches no streams" in err:
            raise RuntimeError("в файле нет нужной дорожки (например, нет видео или нет звука)")
        if "No such file" in err or ("Invalid data found" in err and "Error opening input" in err):
            raise RuntimeError("файл не удалось открыть или он повреждён")
        raise RuntimeError(lines[-1] if lines else f"ffmpeg завершился с кодом {r.returncode}")


def convert_file(ff, src, outdir, mode, cfg, rate=None, preset="medium"):
    """mode: 'audio' (извлечь/конвертировать звук) или 'video'. Любой файл, который понимает ffmpeg."""
    os.makedirs(outdir, exist_ok=True)
    stem = os.path.splitext(os.path.basename(src))[0]
    if mode == "audio":
        ext = AUDIO_FORMATS[cfg["fmt"]]
        mid = ["-vn", "-sn", "-map", "0:a:0", *audio_args(cfg["fmt"], cfg["abr"], cfg["bits"], rate)]
    else:
        container = cfg["container"]
        codec = fix_codec(container, cfg["vcodec"])
        afmt = video_audio_fmt(container, cfg["fmt"])
        ext = "." + container
        mid = ["-map", "0:v:0", "-map", "0:a:0?", "-sn", "-vf", scale_filter(cfg.get("res")),
               *video_args(codec, cfg["crf"], preset, container),
               *audio_args(afmt, cfg["abr"], cfg["bits"], rate)]
    out = unique_path(os.path.join(outdir, stem + ext))
    if os.path.abspath(out) == os.path.abspath(src):
        out = unique_path(os.path.join(outdir, stem + "_converted" + ext))
    try:
        run_ffmpeg([ff, "-y", "-i", src, *mid, out])
    except Exception:
        if os.path.exists(out):
            os.remove(out)
        raise
    return out


# ---------- Финализация записей ----------
def encode_audio_file(ff, wav, base, cfg, bits):
    """Готовый WAV -> выбранный формат."""
    if cfg["fmt"] == "wav":
        return wav
    out = base + AUDIO_FORMATS[cfg["fmt"]]
    run_ffmpeg([ff, "-y", "-i", wav, *audio_args(cfg["fmt"], cfg["abr"], bits), out])
    os.remove(wav)
    return out


def mux_recording(ff, vid, wav, base, cfg, bits):
    """Временное видео (x264) + WAV -> итоговый контейнер/кодек. cfg['av_offset_ms'] подстраивает синхронизацию."""
    container = cfg["container"]
    afmt = video_audio_fmt(container, cfg["fmt"])
    out = base + "." + container
    off = float(cfg.get("av_offset_ms", 0) or 0) / 1000.0
    if off >= 0:      # задержать звук
        inputs = ["-i", vid, "-itsoffset", f"{off:.3f}", "-i", wav]
    else:             # задержать видео
        inputs = ["-itsoffset", f"{-off:.3f}", "-i", vid, "-i", wav]
    run_ffmpeg([ff, "-y", *inputs, "-map", "0:v:0", "-map", "1:a:0", *final_video_args(cfg),
                *audio_args(afmt, cfg["abr"], bits), out])
    os.remove(vid)
    os.remove(wav)
    return out


def finalize_video_only(ff, vid, base, cfg):
    """Запись только экрана (без звука): временное видео -> итоговый контейнер/кодек."""
    container = cfg["container"]
    out = base + "." + container
    if container == "mkv" and fix_codec(container, cfg["vcodec"]) == "h264":
        os.replace(vid, out)
        return out
    run_ffmpeg([ff, "-y", "-i", vid, "-map", "0:v:0", *final_video_args(cfg), "-an", out])
    os.remove(vid)
    return out


# =====================================================================
#                      РЕДАКТОР: нарезка и склейка
# =====================================================================
import datetime
import re
import shutil
import tempfile


def fmt_time(sec):
    sec = max(0.0, float(sec))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h):02d}:{int(m):02d}:{s:06.3f}"


def parse_time(text):
    """'90', '1:30', '01:02:03.5', '1:02:03,25' -> секунды (float)."""
    t = str(text).strip().replace(",", ".")
    if not t:
        raise ValueError("Пустое время")
    parts = t.split(":")
    if len(parts) > 3:
        raise ValueError(f"Неверное время: {text}")
    try:
        nums = [float(p) for p in parts]
    except ValueError:
        raise ValueError(f"Неверное время: {text}")
    if any(n < 0 for n in nums):
        raise ValueError(f"Неверное время: {text}")
    sec = 0.0
    for n in nums:
        sec = sec * 60 + n
    return sec


def probe_media(ff, path):
    """Длительность, наличие видео/звука, размер, fps, частота звука. Без ffprobe: разбираем вывод ffmpeg -i."""
    r = subprocess.run([ff, "-hide_banner", "-i", path], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                       text=True, errors="replace", creationflags=NOWIN)
    err = r.stderr or ""
    if "Invalid data found" in err or "No such file" in err or "Duration" not in err:
        raise RuntimeError("не удалось прочитать файл (неизвестный формат или файл повреждён)")
    info = dict(path=path, duration=0.0, has_video=False, has_audio=False, width=0, height=0, fps=30.0, rate=48000)
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", err)
    if m:
        info["duration"] = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    for line in err.splitlines():
        if re.search(r"Stream #\d+:\d+.*: Video:", line) and "attached pic" not in line and not info["has_video"]:
            info["has_video"] = True
            d = re.search(r",\s*(\d{2,5})x(\d{2,5})", line)
            if d:
                info["width"], info["height"] = int(d.group(1)), int(d.group(2))
            f = re.search(r"([\d.]+)\s*fps", line)
            if f:
                info["fps"] = float(f.group(1))
        elif re.search(r"Stream #\d+:\d+.*: Audio:", line) and not info["has_audio"]:
            info["has_audio"] = True
            hz = re.search(r"(\d+)\s*Hz", line)
            if hz:
                info["rate"] = int(hz.group(1))
    if not info["has_video"] and not info["has_audio"]:
        raise RuntimeError("в файле нет ни видео, ни звука")
    return info


def grab_frame_png(ff, path, t, width=480):
    """Кадр в позиции t (секунды) как PNG-байты для предпросмотра. None, если кадра нет."""
    r = subprocess.run([ff, "-hide_banner", "-loglevel", "error", "-ss", f"{max(0.0, t):.3f}", "-i", path,
                        "-frames:v", "1", "-vf", f"scale={width}:-2", "-f", "image2pipe", "-vcodec", "png", "-"],
                       stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=NOWIN)
    return r.stdout if r.returncode == 0 and r.stdout[:4] == b"\x89PNG" else None


def keyframe_times(ff, path):
    """Времена ключевых кадров видео (сек). Читает только I-кадры, поэтому быстро."""
    r = subprocess.run([ff, "-hide_banner", "-skip_frame", "nokey", "-i", path, "-an", "-vf", "showinfo",
                        "-f", "null", "-"], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
                       errors="replace", creationflags=NOWIN)
    return sorted({float(x) for x in re.findall(r"pts_time:\s*([0-9.]+)", r.stderr or "")})


def make_clip(path, start, end):
    return dict(path=path, start=float(start), end=float(end))


def clip_ops_trim_start(info, pos):
    """Обрезать начало: оставить от pos до конца."""
    return [make_clip(info["path"], pos, info["duration"])]


def clip_ops_trim_end(info, pos):
    """Обрезать конец: оставить от начала до pos."""
    return [make_clip(info["path"], 0, pos)]


def clip_ops_cut_middle(info, a, b):
    """Вырезать середину [a, b]: остаются два куска — до a и после b."""
    out = []
    if a > 0.001:
        out.append(make_clip(info["path"], 0, a))
    if info["duration"] - b > 0.001:
        out.append(make_clip(info["path"], b, info["duration"]))
    return out


def validate_clips(clips):
    if not clips:
        raise ValueError("Список фрагментов пуст")
    for i, c in enumerate(clips, 1):
        if c["end"] - c["start"] < 0.04:
            raise ValueError(f"Фрагмент №{i}: конец должен быть позже начала")


def _fit_filter(w, h):
    return (f"scale={w}:{h}:force_original_aspect_ratio=decrease:flags=lanczos,"
            f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1")


def _edit_audio_rate(fmt, rate):
    if fmt in LIMITED_RATE:
        return rate if rate in (32000, 44100, 48000) else 48000
    return rate


def export_clips(ff, clips, outdir, cfg, mode="encode", audio_only=False, probes=None, name=None, progress=None):
    """Собирает выбранные фрагменты в одном порядке в один файл.
    mode='encode' - точная нарезка с перекодированием (любой формат/разрешение, разные исходники);
    mode='copy'   - без перекодирования (быстро, без потери качества; границы по ключевым кадрам,
                    исходники должны быть одного типа).
    """
    validate_clips(clips)
    os.makedirs(outdir, exist_ok=True)
    probes = dict(probes or {})
    for c in clips:
        if c["path"] not in probes:
            probes[c["path"]] = probe_media(ff, c["path"])
    pr = [probes[c["path"]] for c in clips]
    any_video = any(p["has_video"] for p in pr) and not audio_only
    if any_video and not all(p["has_video"] for p in pr):
        raise ValueError("В списке есть и видео, и чисто аудио файлы. Уберите аудио файлы или включите «Только звук».")
    if any_video is False and not any(p["has_audio"] for p in pr):
        raise ValueError("В выбранных фрагментах нет звука.")
    stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    base = name or f"edit_{stamp}"

    # ---------- без перекодирования
    if mode == "copy":
        ext = os.path.splitext(clips[0]["path"])[1] or (".mkv" if any_video else ".mka")
        if audio_only and any_video is False and pr[0]["has_video"]:
            ext = AUDIO_FORMATS.get(cfg["fmt"], ".mka") if cfg["fmt"] in ("flac", "wav", "mp3", "ogg", "opus", "aac") else ".mka"
        out = unique_path(os.path.join(outdir, base + ext))
        tmp = tempfile.mkdtemp(prefix="cuts_")
        try:
            parts = []
            kf_cache = {}
            for i, c in enumerate(clips):
                part = os.path.join(tmp, f"p{i:04d}{ext}")
                start = c["start"]
                if any_video:   # без перекодирования видео режется только по ключевым кадрам
                    if c["path"] not in kf_cache:
                        kf_cache[c["path"]] = keyframe_times(ff, c["path"])
                    kfs = kf_cache[c["path"]]
                    nxt = next((k for k in kfs if k >= start - 0.01), None) if kfs else None
                    if kfs and (nxt is None or nxt >= c["end"] - 0.1):
                        raise ValueError(f"Фрагмент №{i + 1} короче интервала между ключевыми кадрами. "
                                         "Выберите режим с перекодированием (точная нарезка).")
                    if nxt is not None:
                        start = nxt + 0.002   # попадаем ровно на ключевой кадр, без захвата предыдущего
                dur = c["end"] - start
                if any_video:     # видео: быстрый поиск по входу (начало уже на ключевом кадре)
                    cmd = [ff, "-y", "-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", c["path"],
                           "-c", "copy", "-avoid_negative_ts", "make_zero", part]
                else:             # только звук: точная нарезка по выходу (звук режется без привязки к ключевым кадрам видео)
                    cmd = [ff, "-y", "-i", c["path"], "-vn", "-ss", f"{start:.3f}", "-t", f"{dur:.3f}",
                           "-c", "copy", "-avoid_negative_ts", "make_zero", part]
                run_ffmpeg(cmd)
                parts.append(part)
                if progress:
                    progress(i + 1, len(clips) + 1)
            lst = os.path.join(tmp, "list.txt")
            with open(lst, "w", encoding="utf-8") as f:
                for p in parts:
                    f.write("file '" + p.replace("\\", "/").replace("'", r"'\''") + "'\n")
            try:
                run_ffmpeg([ff, "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", out])
            except RuntimeError as e:
                if os.path.exists(out):
                    os.remove(out)
                raise RuntimeError(f"{e}. Для разных форматов исходников выберите режим с перекодированием.")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        return out

    # ---------- с перекодированием (filter_complex concat)
    inputs, chains, labels = [], [], []
    if any_video:
        res = RESOLUTIONS.get(cfg.get("res"))
        first = next(p for p in pr if p["has_video"])
        W, H = res if res else (max(2, first["width"] // 2 * 2), max(2, first["height"] // 2 * 2))
        fps = int(round(first["fps"])) if first["fps"] else 30
        fps = min(max(fps, 1), 120)
        container = cfg["container"]
        codec = fix_codec(container, cfg["vcodec"])
        afmt = video_audio_fmt(container, cfg["fmt"])
        arate = 48000
    else:
        container = None
        afmt = cfg["fmt"]
        arate = _edit_audio_rate(afmt, pr[0]["rate"] or 48000)
    for i, (c, p) in enumerate(zip(clips, pr)):
        dur = c["end"] - c["start"]
        inputs += ["-ss", f"{c['start']:.3f}", "-t", f"{dur:.3f}", "-i", c["path"]]
        if any_video:
            chains.append(f"[{i}:v:0]{_fit_filter(W, H)},fps={fps},setpts=PTS-STARTPTS[v{i}]")
        if p["has_audio"]:
            chains.append(f"[{i}:a:0]aresample={arate},aformat=channel_layouts=stereo,asetpts=PTS-STARTPTS[a{i}]")
        else:   # у фрагмента нет звука — подставляем тишину нужной длины
            chains.append(f"anullsrc=r={arate}:cl=stereo,atrim=duration={dur:.3f},asetpts=PTS-STARTPTS[a{i}]")
        labels.append((f"[v{i}]" if any_video else "") + f"[a{i}]")
    n = len(clips)
    concat = "".join(labels) + f"concat=n={n}:v={1 if any_video else 0}:a=1" + ("[outv][outa]" if any_video else "[outa]")
    fc = ";".join(chains + [concat])
    if any_video:
        ext = "." + container
        out = unique_path(os.path.join(outdir, base + ext))
        cmd = [ff, "-y", *inputs, "-filter_complex", fc, "-map", "[outv]", "-map", "[outa]",
               *video_args(codec, cfg["crf"], cfg.get("vpreset", "medium"), container),
               *audio_args(afmt, cfg["abr"], cfg["bits"])]
    else:
        ext = AUDIO_FORMATS[afmt]
        out = unique_path(os.path.join(outdir, base + ext))
        cmd = [ff, "-y", *inputs, "-filter_complex", fc, "-map", "[outa]",
               *audio_args(afmt, cfg["abr"], cfg["bits"])]
    try:
        run_ffmpeg(cmd + [out])
    except Exception:
        if os.path.exists(out):
            os.remove(out)
        raise
    if progress:
        progress(1, 1)
    return out



# =====================================================================
#        ЗАПИСЬ: микрофон, пауза (сегменты), разбиение на части, диск
# =====================================================================
def fmt_size(n):
    for unit in ("Б", "КБ", "МБ", "ГБ", "ТБ"):
        if n < 1024 or unit == "ТБ":
            return f"{n:.0f} {unit}" if unit == "Б" else f"{n:.1f} {unit}"
        n /= 1024


def free_bytes(path):
    p = path
    while p and not os.path.exists(p):
        parent = os.path.dirname(p)
        if parent == p:
            break
        p = parent
    return shutil.disk_usage(p or ".").free


def mix_audio(ff, sys_wav, mic_wav, out_wav, sys_gain=1.0, mic_gain=1.0, bits=24, rate=48000):
    """Смешивает звук системы и микрофон (разная частота и каналы приводятся к общей), громкость каждого отдельно."""
    fc = (f"[0:a]aformat=channel_layouts=stereo,aresample={int(rate)},volume={sys_gain:.3f}[a0];"
          f"[1:a]aformat=channel_layouts=stereo,aresample={int(rate)},volume={mic_gain:.3f}[a1];"
          "[a0][a1]amix=inputs=2:duration=longest:normalize=0[m]")
    run_ffmpeg([ff, "-y", "-i", sys_wav, "-i", mic_wav, "-filter_complex", fc, "-map", "[m]",
                "-c:a", f"pcm_s{bits}le", out_wav])
    return out_wav


def concat_files(ff, files, out):
    """Склеивает куски одинакового формата без перекодирования."""
    if len(files) == 1:
        os.replace(files[0], out)
        return out
    lst = out + ".list.txt"
    with open(lst, "w", encoding="utf-8") as f:
        for p in files:
            f.write("file '" + os.path.abspath(p).replace("\\", "/").replace("'", "'\\''") + "'\n")
    try:
        run_ffmpeg([ff, "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", out])
    finally:
        if os.path.exists(lst):
            os.remove(lst)
    for p in files:
        if os.path.exists(p):
            os.remove(p)
    return out


def finalize_part(ff, segs, base, cfg, bits, mic_cfg=None, rate=48000):
    """Одна часть записи = один или несколько сегментов (паузы). segs: [{'wav','mic','vid'}].
    Склеивает сегменты, смешивает микрофон со звуком системы и сохраняет в выбранный формат. Возвращает путь."""
    wavs = [g["wav"] for g in segs if g.get("wav") and os.path.exists(g["wav"])]
    vids = [g["vid"] for g in segs if g.get("vid") and os.path.exists(g["vid"])]
    mics = [g["mic"] for g in segs if g.get("mic") and os.path.exists(g["mic"])]
    audio = None
    if wavs:
        audio = concat_files(ff, wavs, base + "_sys.wav")
    if mics and mic_cfg:
        mic = concat_files(ff, mics, base + "_mic.wav")
        if audio:
            mixed = mix_audio(ff, audio, mic, base + "_mix.wav", mic_cfg.get("sys_gain", 1.0),
                              mic_cfg.get("mic_gain", 1.0), max(16, bits), rate)
            os.remove(audio)
            os.remove(mic)
            audio = mixed
        else:
            audio = mic       # записывался только микрофон
    video = concat_files(ff, vids, base + "_video.mkv") if vids else None
    cfg2 = dict(cfg)
    if audio and video:
        return mux_recording(ff, video, audio, base, cfg2, bits)
    if video:
        return finalize_video_only(ff, video, base, cfg2)
    if audio:
        return encode_audio_file(ff, audio, base, cfg2, bits)
    raise RuntimeError("нет записанных данных")
