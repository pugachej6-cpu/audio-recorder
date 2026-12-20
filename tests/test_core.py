"""Форматы: все аудиоформаты, извлечение звука, контейнеры и кодеки видео, режим без перекодирования."""
from common import *  # noqa
from av_core import (AUDIO_FORMATS, CONTAINER_CODECS, NATIVE_RES, convert_file)

make_sources()
out = p("out")
for fmt in AUDIO_FORMATS:
    for bits in (16, 24, 32):
        if bits != 24 and fmt not in ("wav", "flac", "aiff", "alac"):
            continue
        cfg = dict(fmt=fmt, abr="320k", bits=bits)
        try:
            o = convert_file(FF, p("S.wav"), out, "audio", cfg)
            m = probe(o)
            ok(f"аудио {fmt} {bits} бит", m.get("has_audio") and not m["has_video"] and abs(m["duration"] - 3) < 0.4)
        except Exception as e:
            ok(f"аудио {fmt} {bits} бит", False, str(e))
for src in ("C.mp3", "A.mp4"):
    try:
        o = convert_file(FF, p(src), out, "audio", dict(fmt="flac", abr="320k", bits=24), rate=96000)
        ok(f"извлечь звук из {src} -> flac 96 кГц", probe(o)["rate"] == 96000)
    except Exception as e:
        ok(f"извлечь звук из {src}", False, str(e))
try:
    o = convert_file(FF, p("S.wav"), out, "audio", dict(fmt="mp3", abr="320k", bits=16), rate=96000)
    ok("mp3 молча игнорирует недопустимую частоту 96 кГц", probe(o)["rate"] <= 48000)
except Exception as e:
    ok("mp3 + 96 кГц", False, str(e))
raises("видео из аудиофайла -> понятная ошибка", Exception,
       lambda: convert_file(FF, p("C.mp3"), out, "video", dict(container="mp4", vcodec="h264", crf=23, fmt="aac", abr="192k", bits=16, res=NATIVE_RES)))
for cont, codecs in CONTAINER_CODECS.items():
    for codec in codecs:
        for crf in (23, 0):
            cfg = dict(container=cont, vcodec=codec, crf=crf, fmt="flac", abr="256k", bits=24, res=NATIVE_RES)
            try:
                o = convert_file(FF, p("A.mp4"), out, "video", cfg, preset="ultrafast")
                m = probe(o)
                ok(f"видео {cont}/{codec}/crf{crf}", m["has_video"] and m["has_audio"] and (m["width"], m["height"]) == (640, 360))
            except Exception as e:
                ok(f"видео {cont}/{codec}/crf{crf}", False, str(e))
for fmt in AUDIO_FORMATS:
    cfg = dict(container="mkv", vcodec="h264", crf=23, fmt=fmt, abr="256k", bits=24, res=NATIVE_RES)
    try:
        o = convert_file(FF, p("A.mp4"), out, "video", cfg, preset="ultrafast")
        ok(f"mkv + звук {fmt}", probe(o)["has_audio"])
    except Exception as e:
        ok(f"mkv + звук {fmt}", False, str(e))
finish()
