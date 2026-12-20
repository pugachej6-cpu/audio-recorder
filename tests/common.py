"""Общее для тестов: путь к модулям, счётчик результатов, временная папка, проверки через ffmpeg."""
import atexit
import os
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "windows"))
import av_core  # noqa: E402

FF = "ffmpeg"
T = tempfile.mkdtemp(prefix="avr_test_")
atexit.register(lambda: shutil.rmtree(T, ignore_errors=True))
_fails = []
_count = [0]


def ok(name, cond, extra=""):
    _count[0] += 1
    print(("OK   " if cond else "FAIL ") + name, extra if not cond or extra else "")
    if not cond:
        _fails.append(name)


def raises(name, exc, fn):
    try:
        fn()
        ok(name, False, "ожидалась ошибка")
    except exc:
        ok(name, True)
    except Exception as e:
        ok(name, False, f"другая ошибка: {e!r}")


def finish():
    print(f"\nПроверок: {_count[0]}, ошибок: {len(_fails)}")
    for f in _fails:
        print("  ПРОВАЛ:", f)
    sys.exit(1 if _fails else 0)


def sh(*args):
    subprocess.run([FF, "-y", "-loglevel", "error", *args], check=True)


def p(name):
    return os.path.join(T, name)


def probe(path):
    return av_core.probe_media(FF, path)


def mean_volume(path):
    r = subprocess.run([FF, "-hide_banner", "-i", path, "-af", "volumedetect", "-f", "null", "-"],
                       capture_output=True, text=True)
    m = re.search(r"mean_volume:\s*(-?[\d.]+) dB", r.stderr)
    return float(m.group(1)) if m else -99.0


def make_sources():
    """Набор исходников: A (видео+звук, ключевой кадр раз в секунду), B (видео без звука), C (mp3), WAV 24 бит."""
    sh("-f", "lavfi", "-i", "testsrc=size=640x360:rate=30:duration=10", "-f", "lavfi", "-i",
       "sine=frequency=440:duration=10:sample_rate=48000", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-g", "30",
       "-c:a", "aac", p("A.mp4"))
    sh("-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=25:duration=6", "-c:v", "libx264", "-pix_fmt", "yuv420p", p("B.mkv"))
    sh("-f", "lavfi", "-i", "sine=frequency=880:duration=8:sample_rate=44100", "-c:a", "libmp3lame", p("C.mp3"))
    sh("-f", "lavfi", "-i", "sine=frequency=440:duration=3:sample_rate=48000", "-ac", "2", "-c:a", "pcm_s24le", p("S.wav"))
