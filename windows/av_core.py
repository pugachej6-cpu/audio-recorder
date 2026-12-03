"""Ядро: форматы, аргументы ffmpeg, конвертер. Без GUI и без зависимостей от звуковых библиотек."""
import os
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

PRESETS = {
    "Низкое":       dict(bits=16, fmt="mp3",  abr="128k", crf=28, fps=24, vpreset="veryfast", container="mp4", vcodec="h264"),
    "Среднее":      dict(bits=16, fmt="aac",  abr="192k", crf=23, fps=30, vpreset="veryfast", container="mp4", vcodec="h264"),
    "Высокое":      dict(bits=24, fmt="flac", abr="320k", crf=16, fps=30, vpreset="fast",     container="mkv", vcodec="h264"),
    "Максимальное": dict(bits=32, fmt="flac", abr="320k", crf=0,  fps=60, vpreset="ultrafast", container="mkv", vcodec="h264"),
}
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


# ---------- Аргументы ffmpeg ----------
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


# ---------- Запуск ----------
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
        if "matches no streams" in err:
            raise RuntimeError("в файле нет нужной дорожки (например, нет видео или нет звука)")
        if "No such file" in err or "Invalid data found" in err and "Error opening input" in err:
            raise RuntimeError("файл не удалось открыть или он повреждён")
        lines = [l for l in err.strip().splitlines() if l.strip()]
        raise RuntimeError(lines[-1] if lines else f"ffmpeg завершился с кодом {r.returncode}")


def convert_file(ff, src, outdir, mode, cfg, rate=None, preset="medium"):
    """mode: 'audio' (извлечь/конвертировать звук) или 'video'. Работает с любым файлом, который понимает ffmpeg."""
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
        mid = ["-map", "0:v:0", "-map", "0:a:0?", "-sn",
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


def encode_audio_file(ff, wav, base, cfg, bits):
    """Готовый WAV -> выбранный формат. Возвращает путь."""
    if cfg["fmt"] == "wav":
        return wav
    out = base + AUDIO_FORMATS[cfg["fmt"]]
    run_ffmpeg([ff, "-y", "-i", wav, *audio_args(cfg["fmt"], cfg["abr"], bits), out])
    os.remove(wav)
    return out


def mux_recording(ff, vid, wav, base, cfg, bits):
    """Временное видео (x264) + WAV -> итоговый контейнер/кодек."""
    container = cfg["container"]
    codec = fix_codec(container, cfg["vcodec"])
    afmt = video_audio_fmt(container, cfg["fmt"])
    if codec == "h264":
        v = ["-c:v", "copy"] + (["-bsf:v", "h264_mp4toannexb"] if container == "avi" else [])
    else:
        v = video_args(codec, cfg["crf"], "fast", container)
    out = base + "." + container
    run_ffmpeg([ff, "-y", "-i", vid, "-i", wav, "-map", "0:v:0", "-map", "1:a:0", *v,
                *audio_args(afmt, cfg["abr"], bits), out])
    os.remove(vid)
    os.remove(wav)
    return out
