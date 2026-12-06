"""Обновление программы из релиза на GitHub: проверить, скачать, заменить файлы и перезапустить."""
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
            return dict(build=build, url=a["browser_download_url"], size=int(a.get("size", 0)))
    raise RuntimeError(f"в релизе нет файла {ASSET}")


def download(url, dest, progress=None, opener=urllib.request.urlopen):
    req = urllib.request.Request(url, headers={"User-Agent": UA["User-Agent"]})
    with opener(req, timeout=60) as r, open(dest, "wb") as out:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = r.read(65536)
            if not chunk:
                break
            out.write(chunk)
            done += len(chunk)
            if progress:
                progress(done, total)
    if total and done != total:
        raise RuntimeError("файл скачан не полностью, повторите")
    return dest


def prepare_update(zip_path, app_dir, work_dir=None):
    """Распаковывает архив и пишет update.bat. Он ждёт закрытия программы, копирует файлы и запускает её снова."""
    work = work_dir or tempfile.mkdtemp(prefix="avr_update_")
    src = os.path.join(work, "new")
    with zipfile.ZipFile(zip_path) as z:
        if EXE not in [os.path.basename(n) for n in z.namelist()]:
            raise RuntimeError(f"в архиве нет {EXE}")
        z.extractall(src)
    bat = os.path.join(work, "update.bat")
    q = lambda p: os.path.normpath(p)
    with open(bat, "w", encoding="utf-8") as f:
        f.write(f'''@echo off
chcp 65001 >nul
set /a n=0
timeout /t 2 /nobreak >nul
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
