@echo off
set "VERSION=0.2"
title ZV-E10 II cardspeed - kit %VERSION%
rem ZV-E10 II (firmware 1.02): Full card-speed check off in libmpr.so (F37, cardspeed_off_zve10m2_v1). OFFLINE-EMULATED ONLY - not yet tested on physical ZV-E10M2 (1.02).
rem WRITES into the camera's memory (not firmware, not settings). A cold boot (battery out for 10 seconds) returns it to stock.
cd /d "%~dp0"
echo ==== ZV-E10 II cardspeed, kit %VERSION%: zve10m2_apply.py cardspeed; check c9b06323 F37 6ef296c8 ====
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing: run setup.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B "tools\camera_tests\CT6_memory_read_check\zve10m2_apply.py" cardspeed %*
echo.
echo (ZV-E10 II cardspeed, kit %VERSION%, finished)
pause
