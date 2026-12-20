"""Обновление программы из релиза на GitHub: проверить, скачать, заменить файлы и перезапустить."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

REPO = "pugachej6-cpu/audio-recorder"
ASSET = "AudioVideoRecorder_Windows.zip"
EXE = "AudioVideoRecorder.exe"
UA = {"User-Agent": "AudioVideoRecorder", "Accept": "application/vnd.github+json"}


def parse_notes(body):
    """«Что нового»: всё описание релиза после строки «build N»."""
    lines = (body or "").strip().splitlines()
    return "\n".join(lines[1:]).strip() if lines else ""


def backup_dir():
    return os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "AudioVideoRecorder", "backup")


def has_backup(bdir=None):
    return os.path.isfile(os.path.join(bdir or backup_dir(), EXE))


def backup_build(bdir=None):
    """Номер сборки, сохранённой для отката (0 - неизвестно)."""
    try:
        with open(os.path.normpath(bdir or backup_dir()) + "_build.txt", encoding="utf-8") as f:
            return int(f.read().strip() or 0)
    except Exception:
        return 0


def parse_build(body):
    m = re.search(r"build\s+(\d+)", body or "", re.I)
    return int(m.group(1)) if m else None


def current_build(base_dirs):
    """Номер собранной версии (файл build_number.txt кладёт сборка на GitHub). 0 - запуск из исходников."""
    for d in base_dirs:
        try:
            with open(os.path.join(d, "build_number.txt"), encoding="utf-8") as f:
                return int(f.read().strip() or 0)
        except Exception:
            continue
    return 0


def fetch_latest(repo=REPO, opener=urllib.request.urlopen, api="https://api.github.com"):
    req = urllib.request.Request(f"{api}/repos/{repo}/releases/tags/latest", headers=UA)
    try:
        with opener(req, timeout=20) as r:
            j = json.loads(r.read().decode("utf-8"))
    except Exception as e:
        raise RuntimeError(f"не удалось связаться с GitHub: {e}")
    build = parse_build(j.get("body"))
    if build is None:
        raise RuntimeError("в релизе не указан номер сборки")
    for a in j.get("assets", []):
        if a.get("name") == ASSET:
            digest = a.get("digest") or ""
            sha = digest.split(":", 1)[1].lower() if digest.lower().startswith("sha256:") else ""
            return dict(build=build, url=a["browser_download_url"], size=int(a.get("size", 0)), sha256=sha,
                        notes=parse_notes(j.get("body")))
    raise RuntimeError(f"в релизе нет файла {ASSET}")


def download(url, dest, progress=None, opener=urllib.request.urlopen, sha256=""):
    """Скачивает файл. Если известна контрольная сумма SHA-256, проверяет её (повреждённый файл удаляется)."""
    req = urllib.request.Request(url, headers={"User-Agent": UA["User-Agent"]})
    h = hashlib.sha256()
    with opener(req, timeout=60) as r, open(dest, "wb") as out:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = r.read(65536)
            if not chunk:
                break
            out.write(chunk)
            h.update(chunk)
            done += len(chunk)
            if progress:
                progress(done, total)
    if total and done != total:
        os.remove(dest)
        raise RuntimeError("файл скачан не полностью, повторите")
    if sha256 and h.hexdigest().lower() != sha256.lower():
        os.remove(dest)
        raise RuntimeError("контрольная сумма файла не совпала: файл повреждён или подменён, обновление отменено")
    return dest


def prepare_update(zip_path, app_dir, work_dir=None, bdir=None, old_build=0):
    """Распаковывает архив и пишет update.bat. Он ждёт закрытия программы, сохраняет текущие файлы для отката,
    копирует новые и запускает программу снова."""
    work = work_dir or tempfile.mkdtemp(prefix="avr_update_")
    src = os.path.join(work, "new")
    bk = bdir or backup_dir()
    with zipfile.ZipFile(zip_path) as z:
        names = [n for n in z.namelist() if not n.endswith("/")]
        if EXE not in [os.path.basename(n) for n in names]:
            raise RuntimeError(f"в архиве нет {EXE}")
        z.extractall(src)
    bat = os.path.join(work, "update.bat")
    q = lambda p: os.path.normpath(p)
    saves = []
    for n in names:
        rel = os.path.normpath(n)
        sub = os.path.dirname(rel)
        dst = q(os.path.join(bk, sub)) if sub else q(bk)
        saves.append(f'if exist "{q(os.path.join(app_dir, rel))}" xcopy /y /i /q "{q(os.path.join(app_dir, rel))}" "{dst}\\" >nul 2>&1')
    os.makedirs(os.path.dirname(q(bk)), exist_ok=True)
    try:
        with open(q(bk) + "_build.txt", "w", encoding="utf-8") as f:
            f.write(str(int(old_build)))
    except Exception:
        pass
    save_lines = "\n".join(saves)
    with open(bat, "w", encoding="utf-8") as f:
        f.write(f'''@echo off
chcp 65001 >nul
set /a n=0
timeout /t 2 /nobreak >nul
{save_lines}
:retry
xcopy /y /e /q /i "{q(src)}\\*" "{q(app_dir)}\\" >nul 2>&1
if errorlevel 1 (
  set /a n+=1
  if %n% GEQ 20 goto fail
  timeout /t 1 /nobreak >nul
  goto retry
)
start "" "{q(os.path.join(app_dir, EXE))}"
rd /s /q "{q(work)}" >nul 2>&1
exit /b 0
:fail
echo Не удалось обновить файлы. Закройте программу и запустите обновление ещё раз.
pause
''')
    return bat


def launch(bat):
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen(["cmd", "/c", bat], creationflags=flags, close_fds=True)


def prepare_rollback(app_dir, bdir=None, work_dir=None):
    """update.bat для возврата к прежней версии из сохранённой копии."""
    bk = bdir or backup_dir()
    if not has_backup(bk):
        raise RuntimeError("сохранённой прежней версии нет")
    work = work_dir or tempfile.mkdtemp(prefix="avr_rollback_")
    os.makedirs(work, exist_ok=True)
    bat = os.path.join(work, "rollback.bat")
    q = lambda p: os.path.normpath(p)
    with open(bat, "w", encoding="utf-8") as f:
        f.write(f'''@echo off
chcp 65001 >nul
set /a n=0
timeout /t 2 /nobreak >nul
:retry
xcopy /y /e /q /i "{q(bk)}\\*" "{q(app_dir)}\\" >nul 2>&1
if errorlevel 1 (
  set /a n+=1
  if %n% GEQ 20 goto fail
  timeout /t 1 /nobreak >nul
  goto retry
)
start "" "{q(os.path.join(app_dir, EXE))}"
rd /s /q "{q(work)}" >nul 2>&1
exit /b 0
:fail
echo Не удалось вернуть прежнюю версию. Закройте программу и повторите.
pause
''')
    return bat
