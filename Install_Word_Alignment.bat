@echo off
setlocal
cd /d "%~dp0" || exit /b 1
call Find_Python.bat
if errorlevel 1 (
 echo Run Setup_Windows.bat first.
 pause
 exit /b 1
)
"%DN_PY%" -m pip install faster-whisper
if errorlevel 1 exit /b 1
"%DN_PY%" -c "import win_runtime, faster_whisper;print('faster-whisper installed. No service call made.')"
if /i not "%~1"=="--quiet" pause
