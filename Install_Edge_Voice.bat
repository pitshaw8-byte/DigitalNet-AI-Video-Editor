@echo off
setlocal
cd /d "%~dp0" || exit /b 1
call Find_Python.bat
if errorlevel 1 (
 echo Run Setup_Windows.bat first.
 pause
 exit /b 1
)
"%DN_PY%" -c "import edge_tts" >nul 2>nul
if errorlevel 1 "%DN_PY%" -m pip install "edge-tts>=7.2,<8"
if errorlevel 1 exit /b 1
"%DN_PY%" -c "import win_runtime, edge_tts;print('edge-tts installed. No service call made.')"
if errorlevel 1 exit /b 1
if /i not "%~1"=="--quiet" pause
