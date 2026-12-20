"""Разрешения, захват экрана (сборка команды), финализация записей, запись только видео, конвертер с разрешением."""
import os
import subprocess
from common import *  # noqa
from av_core import (CONTAINER_CODECS, NATIVE_RES, RESOLUTIONS, capture_cmd, capture_out_args, convert_file,
                     finalize_video_only, mux_recording)

make_sources()
for src_size in ("1366x768", "1919x1079"):
    for name, wh in RESOLUTIONS.items():
        if wh and wh[0] > 4096:
            continue
        cfg = dict(res=name, fps=30, crf=23, vpreset="ultrafast")
        o = p("c.mkv")
        try:
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"testsrc=size={src_size}:rate=30:duration=1",
                            *capture_out_args(cfg, o)], check=True, capture_output=True)
            m = probe(o)
            w, h = wh if wh else (int(src_size.split("x")[0]) // 2 * 2, int(src_size.split("x")[1]) // 2 * 2)
            ok(f"размер {src_size} -> {name}", (m["width"], m["height"]) == (w, h), f"{m['width']}x{m['height']}")
        except subprocess.CalledProcessError as e:
            ok(f"размер {src_size} -> {name}", False, e.stderr.decode()[-150:])
cfg = dict(res="7680×4320 (8K UHD)", fps=30, crf=30, vpreset="ultrafast")
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=1920x1080:rate=5:duration=0.4",
                *capture_out_args(cfg, p("big.mkv"))], check=True, capture_output=True)
ok("8K", (probe(p("big.mkv"))["width"], probe(p("big.mkv"))["height"]) == (7680, 4320))

base = dict(res=NATIVE_RES, fps=60, crf=0, vpreset="ultrafast", cursor=True)
c = capture_cmd("ffmpeg", "o.mkv", base, dict(mode="area", x=-1920, y=100, w=1001, h=701))
ok("область: размер чётный, смещение отрицательное", c[c.index("-video_size") + 1] == "1000x700" and c[c.index("-offset_x") + 1] == "-1920")
ok("захват: прогресс для счётчика кадров", "-progress" in c and "pipe:1" in c)
c = capture_cmd("ffmpeg", "o.mkv", dict(base, cursor=False), dict(mode="window", title="Мое окно"))
ok("окно по названию, курсор выключен", c[c.index("-i") + 1] == "title=Мое окно" and c[c.index("-draw_mouse") + 1] == "0")
raises("слишком маленькая область", ValueError, lambda: capture_cmd("ffmpeg", "o.mkv", base, dict(mode="area", x=0, y=0, w=4, h=4)))
raises("окно без названия", ValueError, lambda: capture_cmd("ffmpeg", "o.mkv", base, dict(mode="window", title="")))

sh("-f", "lavfi", "-i", "sine=frequency=440:duration=2:sample_rate=48000", "-ac", "2", "-c:a", "pcm_s24le", p("a.wav"))
def mkvid():
    sh("-f", "lavfi", "-i", "testsrc=size=640x360:rate=30:duration=2", "-c:v", "libx264", "-preset", "ultrafast",
       "-crf", "0", "-pix_fmt", "yuv444p", "-g", "30", p("v.mkv"))
for cont, codecs in CONTAINER_CODECS.items():
    for codec in codecs:
        for off in (0, 250, -250):
            mkvid()
            cfg = dict(container=cont, vcodec=codec, crf=0, fmt="flac", abr="256k", av_offset_ms=off)
            try:
                o = mux_recording("ffmpeg", p("v.mkv"), p("a.wav"), p(f"m_{cont}_{codec}_{off}"), cfg, 24)
                m = probe(o)
                ok(f"склейка {cont}/{codec} сдвиг {off} мс", m["has_video"] and m["has_audio"] and not os.path.exists(p("v.mkv")))
            except Exception as e:
                ok(f"склейка {cont}/{codec} сдвиг {off}", False, str(e))
            sh("-f", "lavfi", "-i", "sine=frequency=440:duration=2:sample_rate=48000", "-ac", "2", "-c:a", "pcm_s24le", p("a.wav"))
        mkvid()
        try:
            o = finalize_video_only("ffmpeg", p("v.mkv"), p(f"vo_{cont}_{codec}"), dict(container=cont, vcodec=codec, crf=0))
            m = probe(o)
            ok(f"только видео {cont}/{codec}", m["has_video"] and not m["has_audio"])
        except Exception as e:
            ok(f"только видео {cont}/{codec}", False, str(e))
sh("-f", "lavfi", "-i", "testsrc=size=1280x720:rate=30:duration=1", "-f", "lavfi", "-i", "sine=duration=1", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", p("src.mp4"))
for name in ("1920×1080 (Full HD)", "854×480 (480p)", NATIVE_RES):
    for cont, codec in (("mp4", "h264"), ("mkv", "h265"), ("webm", "vp9")):
        cfg = dict(container=cont, vcodec=codec, crf=28, fmt="aac", abr="192k", bits=16, res=name)
        try:
            m = probe(convert_file("ffmpeg", p("src.mp4"), p("o"), "video", cfg, preset="ultrafast"))
            wh = RESOLUTIONS[name] or (1280, 720)
            ok(f"конвертер {cont}/{codec} {name}", (m["width"], m["height"]) == wh)
        except Exception as e:
            ok(f"конвертер {cont}/{codec} {name}", False, str(e))
finish()
