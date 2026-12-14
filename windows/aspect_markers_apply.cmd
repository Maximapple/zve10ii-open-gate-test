@echo off
title ZV-E10 II Aspect Markers Apply
rem Sony ZV-E10 II (firmware 1.02): unlock 16:9 Aspect Marker (val=8, 16/16 options; Variable Shutter already stock).
rem OFFLINE-EMULATED ONLY - not yet tested on physical hardware.
cd /d "%~dp0"
echo ==== ZV-E10 II Aspect Markers Apply (16 options, RAM-only) ====
echo OFFLINE-EMULATED ONLY - not yet tested on physical hardware.
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing: run setup.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B "tools\camera_tests\CT6_memory_read_check\zve10m2_apply.py" aspect-markers %*
echo.
pause
