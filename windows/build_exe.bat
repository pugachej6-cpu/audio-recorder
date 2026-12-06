@echo off
cd /d "%~dp0"
echo === Building AudioVideoRecorder.exe ===
set PY=py -3
%PY% --version >nul 2>nul || set PY=python
%PY% --version >nul 2>nul
if errorlevel 1 (
  echo Python not found. Installing via winget...
  winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
  echo.
  echo Python installed. CLOSE this window and run build_exe.bat again.
  pause
  exit /b
)
%PY% -m pip install --upgrade pip pyaudiowpatch pyinstaller || goto :err
%PY% -m PyInstaller --noconsole --onefile --name AudioVideoRecorder --icon app.ico --add-data "panacea_logo.png;." --add-data "app_icon.png;." --add-data "build_number.txt;." --collect-all pyaudiowpatch recorder_gui.py || goto :err
echo Downloading ffmpeg (needed for FLAC/MP3/video)...
powershell -NoProfile -Command "$ProgressPreference='SilentlyContinue'; Invoke-WebRequest https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip -OutFile ffmpeg.zip; Expand-Archive ffmpeg.zip -DestinationPath ffmpeg_tmp -Force; $b=(Get-ChildItem ffmpeg_tmp -Recurse -Filter ffmpeg.exe | Select-Object -First 1).DirectoryName; Copy-Item ($b + '\ffmpeg.exe') dist\ffmpeg.exe; Copy-Item ($b + '\ffplay.exe') dist\ffplay.exe; Remove-Item ffmpeg.zip,ffmpeg_tmp -Recurse -Force"
echo.
echo DONE. Your program is in the "dist" folder:
echo    dist\AudioVideoRecorder.exe  (+ ffmpeg.exe and ffplay.exe next to it)
echo Copy that folder anywhere you like.
explorer dist
pause
exit /b
:err
echo Build failed. See messages above.
pause
