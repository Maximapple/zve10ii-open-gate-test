@echo off
set "VERSION=0.2"
title ZV-E10 II cardspeed-putback - kit %VERSION%
rem ZV-E10 II (firmware 1.02): Put back full card-speed check (F38, cardspeed_off_zve10m2_v1) to stock.
rem WRITES into the camera's memory (not firmware, not settings). A cold boot (battery out for 10 seconds) returns it to stock.
cd /d "%~dp0"
echo ==== ZV-E10 II cardspeed-putback, kit %VERSION%: zve10m2_apply.py cardspeed-putback; F38 13f0b5a7 ====
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing: run setup.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B "tools\camera_tests\CT6_memory_read_check\zve10m2_apply.py" cardspeed-putback %*
echo.
echo (ZV-E10 II cardspeed-putback, kit %VERSION%, finished)
pause
