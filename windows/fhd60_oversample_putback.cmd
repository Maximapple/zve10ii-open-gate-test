@echo off
set "VERSION=0.2"
title ZV-E10 II 6K-oversampled 1080p 50p/60p putback - kit %VERSION%
rem ZV-E10 II (firmware 1.02): put back 6K-oversampled 1080p 50p/60p (FHD42: restore stock 0x0B20 readout).
rem WRITES into coprocessor RAM only (not firmware, not settings). A cold boot (battery out for 10 seconds) returns it to stock.
cd /d "%~dp0"
echo ==== ZV-E10 II 6K-oversampled 1080p 50p/60p putback, kit %VERSION%: zve10m2_apply.py fhd60-oversample-putback ====
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing: run setup.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B "tools\camera_tests\CT6_memory_read_check\zve10m2_apply.py" fhd60-oversample-putback %*
echo.
echo (ZV-E10 II 6K-oversampled 1080p 50p/60p putback, kit %VERSION%, finished)
pause
