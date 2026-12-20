"""Журнал программы: файл app.log в %APPDATA%\\AudioVideoRecorder. Его можно скопировать кнопкой в «Настройках»."""
import logging
import os
import platform
import sys
import threading
import traceback
from logging.handlers import RotatingFileHandler

_logger = None
_path = None


def log_dir():
    return os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "AudioVideoRecorder")


def log_path():
    return os.path.join(log_dir(), "app.log")


def init(path=None):
    """Включает запись в файл (до ~1 МБ: текущий и один старый). Возвращает путь к журналу."""
    global _logger, _path
    _path = path or log_path()
    os.makedirs(os.path.dirname(_path), exist_ok=True)
    lg = logging.getLogger("avr")
    lg.setLevel(logging.INFO)
    for h in list(lg.handlers):
        lg.removeHandler(h)
        h.close()
    h = RotatingFileHandler(_path, maxBytes=512 * 1024, backupCount=1, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S"))
    lg.addHandler(h)
    lg.propagate = False
    _logger = lg
    return _path


def info(msg):
    if _logger:
        _logger.info(str(msg))


def error(msg):
    if _logger:
        _logger.error(str(msg))


def exception(msg, exc=None):
    if _logger:
        text = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__)) if exc else traceback.format_exc()
        _logger.error(f"{msg}\n{text}")


def tail(n=300, path=None):
    """Последние n строк журнала."""
    p = path or _path or log_path()
    try:
        with open(p, encoding="utf-8", errors="replace") as f:
            return "".join(f.readlines()[-n:])
    except OSError:
        return ""


def system_info(build=0):
    return (f"Audio Video Recorder, сборка {build}\n{platform.platform()}\nPython {platform.python_version()}"
            f"{' (собранная программа)' if getattr(sys, 'frozen', False) else ''}\n")


def report(build=0, n=300):
    """Текст для вставки в сообщение: сведения о системе и конец журнала."""
    return system_info(build) + "\n--- журнал ---\n" + (tail(n) or "(журнал пуст)")


def install_hooks(tk_root=None):
    """Любая необработанная ошибка (в окне, в потоках) попадает в журнал."""
    def hook(etype, value, tb):
        if _logger:
            _logger.error("Необработанная ошибка\n" + "".join(traceback.format_exception(etype, value, tb)))
        try:
            sys.__excepthook__(etype, value, tb)      # и в консоль, если она есть
        except Exception:
            pass
    sys.excepthook = hook
    threading.excepthook = lambda a: hook(a.exc_type, a.exc_value, a.exc_traceback)
    if tk_root is not None:
        tk_root.report_callback_exception = lambda et, ev, tb: hook(et, ev, tb)
