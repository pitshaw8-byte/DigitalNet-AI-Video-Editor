@echo off
setlocal
cd /d "%~dp0" || exit /b 1
call Find_Python.bat || exit /b 1
set "PYTHONUTF8=1"
"%DN_PY%" Verify_Sample.py %*
exit /b %errorlevel%
