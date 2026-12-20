"""Запускает все проверки подряд. Код выхода не ноль, если хотя бы одна не прошла (так сборка не уйдёт в релиз)."""
import os
import subprocess
import sys

here = os.path.dirname(os.path.abspath(__file__))
failed = []
for name in ("test_core", "test_resolutions", "test_edit", "test_record", "test_support"):
    print(f"\n===== {name} =====", flush=True)
    r = subprocess.run([sys.executable, os.path.join(here, name + ".py")], cwd=here)
    if r.returncode != 0:
        failed.append(name)
# все исходные файлы Windows-программы должны компилироваться
win = os.path.join(here, "..", "windows")
for f in sorted(os.listdir(win)):
    if f.endswith(".py"):
        r = subprocess.run([sys.executable, "-m", "py_compile", os.path.join(win, f)])
        print(("OK   компиляция " if r.returncode == 0 else "FAIL компиляция ") + f)
        if r.returncode != 0:
            failed.append("compile:" + f)
print("\nИТОГ:", "всё прошло" if not failed else "ПРОВАЛЕНО: " + ", ".join(failed))
sys.exit(1 if failed else 0)
