"""Ярлык программы на рабочем столе Windows (через встроенный PowerShell, без доп. библиотек)."""
import os
import subprocess

NAME = "Audio Video Recorder"


def _q(s):
    """Строка для PowerShell в одинарных кавычках (внутренние кавычки удваиваются)."""
    return "'" + str(s).replace("'", "''") + "'"


def build_script(target, kind="Desktop", name=NAME):
    """kind: 'Desktop' (рабочий стол) или 'Programs' (меню Пуск). Путь к рабочему столу берётся у Windows,
    поэтому работает и с перенаправленным в OneDrive рабочим столом."""
    target = os.path.abspath(target)
    return (
        "[Console]::OutputEncoding=[System.Text.Encoding]::UTF8;"
        "$ErrorActionPreference='Stop';"
        f"$dir=[Environment]::GetFolderPath({_q(kind)});"
        f"$lnk=Join-Path $dir {_q(name + '.lnk')};"
        "$s=(New-Object -ComObject WScript.Shell).CreateShortcut($lnk);"
        f"$s.TargetPath={_q(target)};"
        f"$s.WorkingDirectory={_q(os.path.dirname(target))};"
        f"$s.IconLocation={_q(target + ',0')};"
        f"$s.Description={_q(name)};"
        "$s.Save();"
        "Write-Output $lnk"
    )


def create(target, kind="Desktop"):
    """Создаёт ярлык на exe. Возвращает путь к .lnk или бросает RuntimeError с понятным текстом."""
    if not os.path.isfile(target):
        raise RuntimeError("не найден файл программы")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                            "-Command", build_script(target, kind)],
                           capture_output=True, timeout=40, creationflags=flags)
    except Exception as e:
        raise RuntimeError(f"не удалось запустить PowerShell: {e}")
    out = r.stdout.decode("utf-8", "replace").strip()
    if r.returncode != 0 or not out:
        err = (r.stderr or b"").decode("utf-8", "replace").strip().splitlines()
        raise RuntimeError(err[-1] if err else "Windows не создал ярлык")
    return out.splitlines()[-1]
