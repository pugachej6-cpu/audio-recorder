"""Редактор: чтение файла, кадр предпросмотра, обрезка/вырезание, любой порядок, разные исходники, режим без перекодирования."""
from common import *  # noqa
from av_core import (AUDIO_FORMATS, CONTAINER_CODECS, NATIVE_RES, clip_ops_cut_middle, clip_ops_trim_end,
                     clip_ops_trim_start, export_clips, fmt_time, grab_frame_png, keyframe_times, make_clip, parse_time,
                     probe_media)

make_sources()
sh("-f", "lavfi", "-i", "testsrc=size=640x360:rate=30:duration=10", "-f", "lavfi", "-i", "sine=duration=10:sample_rate=48000",
   "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", p("L.mp4"))          # длинный интервал ключевых кадров
ok("parse_time", parse_time("90") == 90 and parse_time("1:30") == 90 and abs(parse_time("01:02:03,5") - 3723.5) < 1e-9)
ok("fmt_time", fmt_time(3723.5) == "01:02:03.500")
for bad in ("", "abc", "1:2:3:4", "-5"):
    raises(f"время {bad!r} отклонено", ValueError, lambda b=bad: parse_time(b))
pa, pb, pc = (probe(p(n)) for n in ("A.mp4", "B.mkv", "C.mp3"))
ok("probe A", abs(pa["duration"] - 10) < 0.3 and pa["has_video"] and pa["has_audio"] and (pa["width"], pa["height"]) == (640, 360) and round(pa["fps"]) == 30)
ok("probe B без звука", pb["has_video"] and not pb["has_audio"] and round(pb["fps"]) == 25)
ok("probe C mp3", not pc["has_video"] and pc["has_audio"] and pc["rate"] == 44100)
raises("probe: нет файла", RuntimeError, lambda: probe_media(FF, p("нет.mp4")))
open(p("junk.mp4"), "wb").write("не видео".encode("utf-8") * 50)
raises("probe: мусор", RuntimeError, lambda: probe_media(FF, p("junk.mp4")))
png = grab_frame_png(FF, p("A.mp4"), 5.0, 320)
ok("кадр предпросмотра", png is not None and png[:4] == b"\x89PNG")
ok("у аудио кадра нет", grab_frame_png(FF, p("C.mp3"), 1.0) is None)
ok("обрезать начало", [(c["start"], round(c["end"])) for c in clip_ops_trim_start(pa, 3)] == [(3, 10)])
ok("обрезать конец", [(c["start"], c["end"]) for c in clip_ops_trim_end(pa, 4)] == [(0, 4)])
ok("вырезать середину", [(c["start"], round(c["end"])) for c in clip_ops_cut_middle(pa, 3, 6)] == [(0, 3), (6, 10)])
ok("вырезать от начала", len(clip_ops_cut_middle(pa, 0, 4)) == 1)

out = p("o")
vcfg = dict(container="mp4", vcodec="h264", crf=23, vpreset="ultrafast", fmt="aac", abr="192k", bits=16, res=NATIVE_RES)
def run(name, clips, cfg=vcfg, mode="encode", audio_only=False, dur=None, tol=0.4, video=None, audio=None):
    try:
        o = export_clips(FF, clips, out, cfg, mode=mode, audio_only=audio_only, name=name.replace(" ", "_").replace("/", "_").replace(":", ""))
        m = probe(o)
        good = (dur is None or abs(m["duration"] - dur) <= tol) and (video is None or m["has_video"] == video) and (audio is None or m["has_audio"] == audio)
        ok(name, good, f"длительность {m['duration']:.2f} (ожидали {dur})")
        return o
    except Exception as e:
        ok(name, False, str(e))
c1, c2, c3 = make_clip(pa["path"], 0, 2), make_clip(pa["path"], 5, 8), make_clip(pa["path"], 8, 10)
run("точно: обрезать начало", clip_ops_trim_start(pa, 3), dur=7, video=True, audio=True)
run("точно: вырезать середину", clip_ops_cut_middle(pa, 3, 6), dur=7)
run("точно: порядок 3-1-2", [c3, c1, c2], dur=7)
run("точно: порядок 2-3-1 и копия", [c2, c3, c1, c1], dur=9)
o = run("точно: A + B без звука (тишина)", [make_clip(pa["path"], 0, 3), make_clip(pb["path"], 0, 2)], dur=5, video=True, audio=True)
if o: ok("  размер по первому видео", (probe(o)["width"], probe(o)["height"]) == (640, 360))
o = run("точно: B + A -> 1280x720", [make_clip(pb["path"], 1, 3), make_clip(pa["path"], 2, 5)], dur=5)
if o: ok("  размер 1280x720", (probe(o)["width"], probe(o)["height"]) == (1280, 720))
for cont, codecs in CONTAINER_CODECS.items():
    for codec in codecs:
        run(f"точно: {cont}/{codec}", [make_clip(pa["path"], 0, 1), make_clip(pa["path"], 4, 5)],
            cfg=dict(vcfg, container=cont, vcodec=codec, fmt="flac"), dur=2, tol=0.6)
acfg = dict(fmt="flac", abr="320k", bits=24, container="mkv", vcodec="h264", crf=23, res=NATIVE_RES)
run("только звук из видео", [make_clip(pa["path"], 1, 4), make_clip(pa["path"], 6, 8)], cfg=acfg, audio_only=True, dur=5, video=False, audio=True)
run("только звук: mp3 + видео", [make_clip(pc["path"], 0, 2), make_clip(pa["path"], 0, 2)], cfg=acfg, audio_only=True, dur=4)
for fmt in AUDIO_FORMATS:
    run(f"только звук: формат {fmt}", [make_clip(pc["path"], 0, 2), make_clip(pc["path"], 4, 6)], cfg=dict(acfg, fmt=fmt), audio_only=True, dur=4, tol=0.6)
raises("видео без звука -> «только звук» отклонено", ValueError, lambda: export_clips(FF, [make_clip(pb["path"], 0, 2)], out, acfg, audio_only=True))
raises("смесь видео и аудио отклонена", ValueError, lambda: export_clips(FF, [make_clip(pa["path"], 0, 2), make_clip(pc["path"], 0, 2)], out, vcfg))
raises("пустой список", ValueError, lambda: export_clips(FF, [], out, vcfg))
raises("нулевая длина", ValueError, lambda: export_clips(FF, [make_clip(pa["path"], 5, 5)], out, vcfg))
run("быстро: 2.4–8 (начало к ключевому кадру 3)", [make_clip(pa["path"], 2.4, 8)], mode="copy", dur=5.0, tol=0.5)
run("быстро: порядок 3-1-2", [c3, c1, c2], mode="copy", dur=7, tol=0.5)
run("быстро: mp3", [make_clip(pc["path"], 0, 2), make_clip(pc["path"], 4, 6)], mode="copy", dur=4, tol=0.6)
run("быстро: только звук из видео с длинным GOP", [make_clip(L := p("L.mp4"), 1, 4)], mode="copy", audio_only=True, cfg=dict(acfg, fmt="aac"), dur=3, tol=0.4)
raises("быстро: кусок без ключевого кадра -> понятная ошибка", ValueError, lambda: export_clips(FF, [make_clip(p("L.mp4"), 2, 8)], out, vcfg, mode="copy"))
kf = keyframe_times(FF, p("A.mp4"))
ok("ключевые кадры раз в секунду", len(kf) == 10 and kf[1] == 1.0)
finish()
