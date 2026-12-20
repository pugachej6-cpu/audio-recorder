"""Запись: смешивание микрофона со звуком системы, пауза (сегменты), части, видеокарты, счётчик кадров, диск."""
import os
import subprocess
import threading
from common import *  # noqa
from av_core import (NATIVE_RES, ProgressTracker, capture_cmd, capture_out_args, concat_files, detect_hw, finalize_part,
                     fmt_size, free_bytes, hw_args, mix_audio)

cfg = dict(container="mkv", vcodec="h264", crf=23, fmt="flac", abr="192k", bits=24, res=NATIVE_RES, vpreset="ultrafast", fps=30, av_offset_ms=0)

def wav(name, freq, dur, rate=48000, ch=2):
    sh("-f", "lavfi", "-i", f"sine=frequency={freq}:duration={dur}:sample_rate={rate}", "-ac", str(ch), "-c:a", "pcm_s16le", p(name))
    return p(name)
def vid(name, dur):
    sh("-f", "lavfi", "-i", f"testsrc=size=320x180:rate=30:duration={dur}", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "20", "-pix_fmt", "yuv420p", "-g", "30", p(name))
    return p(name)

# --- микрофон + звук системы
s, m = wav("s.wav", 440, 3), wav("m.wav", 880, 3, 44100, 1)
mix_audio(FF, s, m, p("mix.wav"), 1.0, 1.0, 24, 48000)
mx = probe(p("mix.wav"))
ok("смешивание: длительность и частота", abs(mx["duration"] - 3) < 0.2 and mx["rate"] == 48000)
mix_audio(FF, s, m, p("only_sys.wav"), 1.0, 0.0, 24, 48000)
mix_audio(FF, s, m, p("mic_half.wav"), 1.0, 0.5, 24, 48000)
v_sys, v_mix, v_half = mean_volume(p("only_sys.wav")), mean_volume(p("mix.wav")), mean_volume(p("mic_half.wav"))
ok("микрофон добавляет громкость (громкость микрофона 100% > 0%)", v_mix > v_sys + 1, f"{v_sys} -> {v_mix}")
ok("громкость микрофона 50% тише, чем 100%", v_half < v_mix - 0.3, f"{v_half} < {v_mix}")
mix_audio(FF, s, wav("m_short.wav", 880, 1.5, 44100, 1), p("mix_short.wav"), 1.0, 1.0, 24, 48000)
ok("микрофон короче звука: берётся самое длинное", abs(probe(p("mix_short.wav"))["duration"] - 3) < 0.2)

# --- склейка сегментов (пауза)
segs = [wav("p1.wav", 440, 1.0), wav("p2.wav", 440, 2.0), wav("p3.wav", 440, 1.5)]
concat_files(FF, segs, p("cat.wav"))
ok("склейка wav: 4.5 с", abs(probe(p("cat.wav"))["duration"] - 4.5) < 0.2 and not os.path.exists(segs[0]))
vs = [vid("v1.mkv", 1), vid("v2.mkv", 2)]
concat_files(FF, vs, p("cat.mkv"))
ok("склейка видео: 3 с", abs(probe(p("cat.mkv"))["duration"] - 3) < 0.3)
raises("склейка: нечего клеить", Exception, lambda: concat_files(FF, [p("нет1.wav"), p("нет2.wav")], p("x.wav")))

# --- часть записи: экран + звук + микрофон, два сегмента (с паузой)
def segs_av(tag):
    return [dict(wav=wav(f"{tag}s1.wav", 440, 1.0), mic=wav(f"{tag}m1.wav", 880, 1.0, 44100, 1), vid=vid(f"{tag}v1.mkv", 1)),
            dict(wav=wav(f"{tag}s2.wav", 440, 1.5), mic=wav(f"{tag}m2.wav", 880, 1.5, 44100, 1), vid=vid(f"{tag}v2.mkv", 1.5))]
o = finalize_part(FF, segs_av("a"), p("part_av"), cfg, 24, dict(sys_gain=1.0, mic_gain=1.0), 48000)
r = probe(o)
ok("часть: экран + звук + микрофон, 2 сегмента", r["has_video"] and r["has_audio"] and abs(r["duration"] - 2.5) < 0.5, f"{r['duration']:.2f} с")
o = finalize_part(FF, segs_av("b"), p("part_av2"), cfg, 24, None, 48000)
ok("часть без микрофона (микрофон отключён)", probe(o)["has_audio"])
segs = [dict(wav=None, mic=wav("c1.wav", 880, 2.0, 44100, 1), vid=None)]
o = finalize_part(FF, segs, p("part_mic"), dict(cfg, fmt="mp3"), 16, dict(sys_gain=1.0, mic_gain=1.0), 48000)
ok("часть: только микрофон -> mp3", o.endswith(".mp3") and abs(probe(o)["duration"] - 2) < 0.3)
o = finalize_part(FF, [dict(wav=wav("d1.wav", 440, 2.0), mic=None, vid=None)], p("part_audio"), dict(cfg, fmt="wav"), 24, None, 48000)
ok("часть: только звук -> wav", o.endswith(".wav") and probe(o)["has_audio"])
o = finalize_part(FF, [dict(wav=None, mic=None, vid=vid("e1.mkv", 1))], p("part_video"), dict(cfg, container="mp4"), 24, None, 48000)
ok("часть: только видео -> mp4", o.endswith(".mp4") and probe(o)["has_video"] and not probe(o)["has_audio"])
raises("часть: нет данных", RuntimeError, lambda: finalize_part(FF, [dict(wav=None, mic=None, vid=None)], p("none"), cfg, 24))
# разбиение: две части финализируются в два отдельных файла
o1 = finalize_part(FF, segs_av("x"), p("split_1"), cfg, 24, None, 48000)
o2 = finalize_part(FF, segs_av("y"), p("split_2"), cfg, 24, None, 48000)
ok("разбиение: два отдельных файла", o1 != o2 and os.path.exists(o1) and os.path.exists(o2))

# --- видеокарты
for kind in ("nvenc", "qsv", "amf"):
    a = hw_args(kind, 23)
    ok(f"аргументы {kind}", a[0] == "-c:v" and a[1].startswith("h264_") and "-pix_fmt" in a)
ok("crf 0 -> qp не ниже 1 (без отказа кодировщика)", "1" in hw_args("nvenc", 0) and "0" not in hw_args("nvenc", 0)[hw_args("nvenc", 0).index("-qp") + 1])
raises("неизвестный кодировщик", ValueError, lambda: hw_args("xxx", 20))
hw = detect_hw(FF)
ok("detect_hw возвращает словарь без сбоев", hw.get("x264") is True and all(isinstance(hw[k], bool) for k in ("nvenc", "qsv", "amf")), str(hw))
c = capture_out_args(dict(cfg, encoder="nvenc", fps=60), "o.mkv")
ok("захват через видеокарту: h264_nvenc и ключевой кадр раз в секунду", "h264_nvenc" in c and c[c.index("-g") + 1] == "60")
c = capture_out_args(dict(cfg, fps=30), "o.mkv")
ok("захват через процессор по умолчанию: libx264", "libx264" in c)

# --- счётчик пропущенных кадров (настоящий вывод ffmpeg -progress)
pr = subprocess.run([FF, "-y", "-loglevel", "error", "-progress", "pipe:1", "-nostats", "-f", "lavfi", "-i", "testsrc=size=160x90:rate=30:duration=1", "-f", "null", "-"],
                    capture_output=True, text=True)
t = ProgressTracker()
for line in pr.stdout.splitlines():
    t.feed(line)
ok("прогресс ffmpeg: кадры посчитаны", t.frames >= 25, t.summary())
t2 = ProgressTracker()
for line in ("frame=120", "drop_frames=7", "dup_frames=2", "speed=0.93x", "мусор", "frame=abc"):
    t2.feed(line)
ok("прогресс: пропущенные кадры в сводке", t2.frames == 120 and t2.drop == 7 and "пропущено 7" in t2.summary())

# --- диск
ok("fmt_size", fmt_size(512) == "512 Б" and fmt_size(1536) == "1.5 КБ" and fmt_size(5 * 1024 ** 3) == "5.0 ГБ")
ok("free_bytes для несуществующей папки", free_bytes(os.path.join(T, "нет", "такой", "папки")) > 0)
finish()
