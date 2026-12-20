"""Журнал ошибок, обновление (проверка версии, скачивание, контрольная сумма, откат) и ярлык."""
import hashlib
import http.server
import json
import os
import sys
import threading
import zipfile
from common import *  # noqa
import applog
import shortcut
import updater as u

# ---------------- журнал
lp = p("logs/app.log")
applog.init(lp)
applog.info("первая строка"); applog.error("ошибка № 1")
try:
    raise ValueError("проверка исключения")
except ValueError as e:
    applog.exception("сбой", e)
t = applog.tail(50)
ok("журнал: сообщения записаны", "первая строка" in t and "ERROR ошибка № 1" in t and "ValueError: проверка исключения" in t)
for i in range(30):
    applog.info(f"строка {i}")
ok("журнал: tail(5) отдаёт 5 строк", len(applog.tail(5).strip().splitlines()) == 5)
r = applog.report(57, 10)
ok("журнал: отчёт содержит сборку, систему и журнал", "сборка 57" in r and "Python" in r and "--- журнал ---" in r)
applog.install_hooks()
try:
    raise RuntimeError("необработанная")
except RuntimeError:
    sys.excepthook(*sys.exc_info())
ok("журнал: необработанная ошибка попадает в файл", "необработанная" in applog.tail(50))
av_core.LOG = applog.error
raises("ошибка ffmpeg попадает в журнал", RuntimeError, lambda: av_core.run_ffmpeg([FF, "-y", "-i", p("нет.mp4"), p("x.mp4")]))
ok("журнал: команда и последние строки ffmpeg", "ffmpeg завершился с кодом" in applog.tail(80))
big = p("logs/big.log"); applog.init(big)
for i in range(6000):
    applog.info("x" * 200)
ok("журнал: ротация, размер ограничен", os.path.getsize(big) < 700 * 1024 and os.path.exists(big + ".1"))
ok("журнал: пустой/несуществующий", applog.tail(5, p("logs/нет.log")) == "")

# ---------------- обновление
z = p("srv.zip")
with zipfile.ZipFile(z, "w") as f:
    f.writestr("AudioVideoRecorder.exe", b"MZ" + b"x" * 5000); f.writestr("ffmpeg.exe", b"MZ" + b"y" * 3000)
size = os.path.getsize(z); sha = hashlib.sha256(open(z, "rb").read()).hexdigest()
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        if self.path.startswith("/repos/"):
            asset = {"name": u.ASSET, "browser_download_url": f"http://127.0.0.1:{PORT}/dl", "size": size, "digest": "sha256:" + SHA[0]}
            body = json.dumps({"body": "build 57\n\nДобавили микрофон\nИ паузу", "assets": [asset]}).encode()
        else:
            body = open(z, "rb").read()
        self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
SHA = [sha]
srv = http.server.HTTPServer(("127.0.0.1", 0), H); PORT = srv.server_port
threading.Thread(target=srv.serve_forever, daemon=True).start()
ok("parse_build", u.parse_build("build 57") == 57 and u.parse_build("Build   8\nfoo") == 8 and u.parse_build("") is None and u.parse_build(None) is None)
ok("parse_notes", u.parse_notes("build 57\n\nДобавили микрофон\nИ паузу") == "Добавили микрофон\nИ паузу" and u.parse_notes("build 5") == "")
r = u.fetch_latest(api=f"http://127.0.0.1:{PORT}")
ok("версия, сумма и «что нового»", r["build"] == 57 and r["sha256"] == sha and "микрофон" in r["notes"], str(r)[:120])
raises("нет связи -> понятная ошибка", RuntimeError, lambda: u.fetch_latest(api="http://127.0.0.1:1"))
seen = []
d = u.download(r["url"], p("dl.zip"), lambda a, b: seen.append((a, b)), sha256=r["sha256"])
ok("скачивание с проверкой суммы и прогрессом", os.path.getsize(d) == size and seen[-1] == (size, size))
SHA[0] = "0" * 64
r2 = u.fetch_latest(api=f"http://127.0.0.1:{PORT}")
raises("неверная сумма -> обновление отменено", RuntimeError, lambda: u.download(r2["url"], p("dl2.zip"), sha256=r2["sha256"]))
ok("повреждённый файл удалён", not os.path.exists(p("dl2.zip")))
srv.shutdown()

app = p("app"); bk = p("backup"); os.makedirs(app)
for n in ("AudioVideoRecorder.exe", "ffmpeg.exe", "мой_файл.txt"):
    open(os.path.join(app, n), "w").write("старый")
bat = u.prepare_update(d, app, work_dir=p("work"), bdir=bk, old_build=41)
txt = open(bat, encoding="utf-8").read()
ok("update.bat: распаковано", all(os.path.exists(os.path.join(p("work"), "new", n)) for n in ("AudioVideoRecorder.exe", "ffmpeg.exe")))
ok("update.bat: сначала сохраняет старые файлы, потом копирует новые и запускает", txt.index("xcopy /y /i /q") < txt.index(":retry") < txt.index("start \"\""))
ok("update.bat: сохраняются только файлы из архива (чужие файлы не трогаются)", "мой_файл" not in txt and "ffmpeg.exe" in txt)
ok("номер прежней сборки запомнен", u.backup_build(bk) == 41)
ok("копии прежней версии ещё нет", not u.has_backup(bk))
os.makedirs(bk); open(os.path.join(bk, u.EXE), "w").write("копия")
ok("копия есть", u.has_backup(bk))
rb = open(u.prepare_rollback(app, bk, p("work2")), encoding="utf-8").read()
ok("откат: копирует из резервной папки и запускает программу", bk in rb and "xcopy /y /e /q /i" in rb and "start \"\"" in rb)
os.remove(os.path.join(bk, u.EXE))
raises("откат без копии", RuntimeError, lambda: u.prepare_rollback(app, bk, p("work3")))
bad = p("bad.zip"); zipfile.ZipFile(bad, "w").writestr("readme.txt", "x")
raises("архив без exe отклонён", RuntimeError, lambda: u.prepare_update(bad, app, work_dir=p("w4"), bdir=bk))
ok("номер сборки", u.current_build([p("нет"), T]) == 0)

# ---------------- ярлык
ok("кавычки в пути", shortcut._q("C:\\O'Brien\\a.exe") == "'C:\\O''Brien\\a.exe'")
sc = shortcut.build_script(r"C:\Users\Сергей\AudioVideoRecorder.exe")
ok("ярлык: рабочий стол берётся у Windows, значок из exe, кириллица", "GetFolderPath('Desktop')" in sc and ",0'" in sc and "Сергей" in sc and "UTF8" in sc and '"' not in sc)
ok("ярлык: меню Пуск", "GetFolderPath('Programs')" in shortcut.build_script(r"C:\a.exe", "Programs"))
raises("ярлык: нет exe", RuntimeError, lambda: shortcut.create(r"C:\нет\такого.exe"))
finish()
