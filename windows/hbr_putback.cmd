@echo off
set "VERSION=0.2"
title ZV-E10 II hbr-putback - kit %VERSION%
rem ZV-E10 II (firmware 1.02): put back higher bitrates (hbr_zve10m2_v1, step B20) to stock.
rem WRITES into the camera's memory (not firmware, not settings). A cold boot (battery out for 10 seconds) returns it to stock.
cd /d "%~dp0"
echo ==== ZV-E10 II hbr-putback, kit %VERSION%: zve10m2_apply.py hbr-putback; B20 7aca360b ====
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing: run setup.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B "tools\camera_tests\CT6_memory_read_check\zve10m2_apply.py" hbr-putback %*
echo.
echo (ZV-E10 II hbr-putback, kit %VERSION%, finished)
pause
