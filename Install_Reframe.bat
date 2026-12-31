@echo off
setlocal
cd /d "%~dp0" || exit /b 1
call Find_Python.bat || exit /b 1
"%DN_PY%" -m pip install --target "runtime-local\reframe" "mediapipe>=0.10" "opencv-python-headless>=4.8" || exit /b 1
"%DN_PY%" download_landmarker.py || exit /b 1
"%DN_PY%" -c "import win_runtime, reframe, cv2, mediapipe as mp; print(mp.tasks.vision.FaceLandmarker, cv2.FaceDetectorYN)"
exit /b %errorlevel%
