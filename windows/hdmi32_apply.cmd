@echo off
set "VERSION=0.2"
title ZV-E10 II hdmi32 apply - kit %VERSION%
rem ZV-E10 II (firmware 1.02): Clean 3:2 pillarboxed HDMI & uncropped anamorphic HDMI de-squeeze (M44, hdmi32_zve10m2_v1).
rem OFFLINE-EMULATED ONLY - not yet tested on physical ZV-E10M2 (1.02), volatile RAM only.
cd /d "%~dp0"
echo ==== ZV-E10 II hdmi32 apply, kit %VERSION%: zve10m2_apply.py hdmi32; check c9b06323 M44 d1cadb41 ====
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing: run setup.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B "tools\camera_tests\CT6_memory_read_check\zve10m2_apply.py" hdmi32 %*
echo.
echo (ZV-E10 II hdmi32 apply, kit %VERSION%, finished)
pause
