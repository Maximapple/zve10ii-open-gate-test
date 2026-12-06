@echo off
set "VERSION=0.2"
title ZV-E10 II hdmi32 putback - kit %VERSION%
rem ZV-E10 II (firmware 1.02): Put back clean 3:2 HDMI & uncropped anamorphic HDMI de-squeeze (M45, hdmi32_zve10m2_v1).
rem OFFLINE-EMULATED ONLY - not yet tested on physical ZV-E10M2 (1.02), volatile RAM only.
cd /d "%~dp0"
echo ==== ZV-E10 II hdmi32 putback, kit %VERSION%: zve10m2_apply.py hdmi32-putback; M45 6be959e6 ====
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing: run setup.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B "tools\camera_tests\CT6_memory_read_check\zve10m2_apply.py" hdmi32-putback %*
echo.
echo (ZV-E10 II hdmi32 putback, kit %VERSION%, finished)
pause
