@echo off
set "VERSION=0.2"
title ZV-E10 II desqueeze-af apply - kit %VERSION%
rem ZV-E10 II (firmware 1.02): De-Squeeze AF & Tracking box bounds fix (A50, desqueeze_af_zve10m2_v1).
rem OFFLINE-EMULATED ONLY - not yet tested on physical ZV-E10M2 (1.02), volatile RAM only.
cd /d "%~dp0"
echo ==== ZV-E10 II desqueeze-af apply, kit %VERSION%: zve10m2_apply.py desqueeze-af; check c9b06323 A50 e722aaf5 ====
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing: run setup.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B "tools\camera_tests\CT6_memory_read_check\zve10m2_apply.py" desqueeze-af %*
echo.
echo (ZV-E10 II desqueeze-af apply, kit %VERSION%, finished)
pause
