# Audio Video Recorder — описание проекта для Claude

Владелец: Panacea Universal. Все ответы, комментарии и сообщения коммитов пиши по-русски, простыми словами.

## Что это
Программа записи звука и экрана с редактором нарезки и конвертером файлов. Две версии:
Windows (Python + tkinter) и Android (Kotlin).

## Структура репозитория
- windows/ — Windows-программа: recorder_gui.py (окно), av_core.py (ядро на ffmpeg), ui_style.py (стиль),
  updater.py (обновление), applog.py (журнал), shortcut.py (ярлык), build_number.txt (номер сборки, его пишет GitHub Actions)
- app/ — Android-приложение (Kotlin): Core.kt, Ui.kt, RecordPage.kt, EditorPage.kt, ConverterPage.kt,
  SettingsPage.kt, Updater.kt, AppLog.kt, RecordTileService.kt, RecorderService.kt, ScreenRecorderService.kt, MainActivity.kt
- .github/workflows/build.yml — сборка: APK и ZIP с .exe публикуются в релиз с тегом latest,
  в описании релиза написано «build N»
- android_info/README.txt, windows/README.txt — инструкции для пользователя

## Проверки
- tests/ — автоматические проверки (нужен ffmpeg): `python tests/run_all.py`. GitHub Actions запускает их перед каждой
  сборкой, при ошибке релиз не публикуется. Меняешь windows/av_core.py, updater.py, applog.py, shortcut.py — добавляй или
  обновляй проверки в tests/.
- Журнал ошибок: Windows — %APPDATA%\AudioVideoRecorder\app.log, Android — filesDir/app.log. Новые сбои пиши в журнал
  (applog.error / AppLog.e), чтобы пользователь мог прислать его кнопкой «Скопировать журнал».

## Правила
- Интерфейс на русском. Стиль: яркие цветные глянцевые кнопки, жёлтая активная закладка, красный баннер
  с золотым заголовком и логотипом Panacea Universal (windows/panacea_logo.png).
- Название программы: Audio Video Recorder. Файлы релиза: AudioVideoRecorder.apk и AudioVideoRecorder_Windows.zip —
  по этим именам приложения обновляют себя кнопкой «Обновить приложение».
- Эта кнопка берёт номер версии из описания релиза в формате «build N». Не ломай этот формат.
- Не меняй app/release.keystore, пароль и alias подписи: иначе обновление Android перестанет ставиться поверх старой версии.
- Не меняй имя пакета com.example.recorder.
- Windows: ядро windows/av_core.py проверено тестами с настоящим ffmpeg. После правок логики проверяй команды ffmpeg.
- Android: код нельзя скомпилировать локально, его собирает GitHub. После правок особенно внимательно проверяй типы,
  импорты и скобки Kotlin.
- В конце каждого ответа кратко перечисли, какие файлы изменил и зачем.
