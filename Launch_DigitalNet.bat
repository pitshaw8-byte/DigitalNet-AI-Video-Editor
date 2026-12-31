@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "PYTHONUTF8=1"
set "URL=http://127.0.0.1:57581/"
if "%~1"=="" goto check_editor
if /i not "%~1"=="--check" goto launch
:check_editor
curl.exe --noproxy "*" -fsS --max-time 4 "%URL%" 2>nul | findstr /C:"DigitalNet AI Video Editor" >nul
if not errorlevel 1 (
  if /i not "%~1"=="--check" start "" "%URL%"
  exit /b 0
)
if /i "%~1"=="--check" exit /b 1
:launch
call Find_Python.bat
if errorlevel 1 (
  echo Run Setup_Windows.bat in this folder first.
  pause
  exit /b 1
)
"%DN_PY%" app.py --port 57581 %*
if errorlevel 1 (
  pause
  exit /b 1
)
