@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "PYTHONUTF8=1"
call Find_Python.bat
if defined DN_PY goto validate
set "ENV_PATH=%LOCALAPPDATA%\DigitalNet\262"
if not exist "%ENV_PATH%\Scripts\python.exe" (
  py -3.11 -m venv "%ENV_PATH%"
  if errorlevel 1 goto failed
)
set "DN_PY=%ENV_PATH%\Scripts\python.exe"
"%DN_PY%" -c "import sys; assert sys.version_info[:2]==(3,11)" || goto failed
"%DN_PY%" -m pip install -r requirements.txt || goto failed
:validate
if not exist "runtime-local\msvcp140.dll" (
  "%DN_PY%" prepare_runtime.py
  if errorlevel 1 goto failed
)
where ffmpeg >nul 2>nul || goto failed
where ffprobe >nul 2>nul || goto failed
echo Python environment "%DN_PY%"
"%DN_PY%" -m pip check || goto failed
"%DN_PY%" -c "import win_runtime, torch, torchvision, open_clip, kokoro, soundfile, numpy, PIL, faster_whisper;print('AI imports OK')" || goto failed
echo Ready. Run Launch_DigitalNet.bat. Edge users can run Install_Edge_Voice.bat separately.
if /i not "%~1"=="--quiet" pause
exit /b 0
:failed
echo Check Python 3.11, FFmpeg and FFprobe on PATH, current Microsoft VC++ x64 runtime, and the error above.
if /i not "%~1"=="--quiet" pause
exit /b 1


