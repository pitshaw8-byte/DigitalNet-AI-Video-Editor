@echo off
set "DN_PY="
for %%P in ("%~dp0.venv\Scripts\python.exe" "%LOCALAPPDATA%\DigitalNet\262\Scripts\python.exe" "%DIGITALNET_PYTHON%" "%LOCALAPPDATA%\DigitalNet\261\Scripts\python.exe" "%~dp0..\v26-Fixed\DigitalNet_AI_Video_Editor_v2_6\.venv\Scripts\python.exe" "%~dp0..\DigitalNet_AI_Video_Editor_v2_6\.venv\Scripts\python.exe") do (
  if not defined DN_PY if not "%%~P"=="" if exist "%%~fP" (
    "%%~fP" -c "import sys,importlib.util as u;sys.exit(0 if sys.version_info[:2]==(3,11) and all(u.find_spec(x) for x in ['PIL','numpy','torch','torchvision','open_clip','soundfile','kokoro','faster_whisper']) else 1)" >nul 2>&1
    if not errorlevel 1 set "DN_PY=%%~fP"
  )
)
if not defined DN_PY exit /b 1
exit /b 0
