@echo off
set "VERSION=0.2"
title ZV-E10 II 6K-oversampled 1080p 50p/60p apply - kit %VERSION%
rem ZV-E10 II (firmware 1.02): OPTIONAL, OFFLINE-EMULATED ONLY - not yet tested on physical hardware.
rem Redirects 1080p 59.94p/50p from 0x0B20 (1984x1116 3x3 skip) to 0x0830 (5952x3348 uncropped 6K 1:1 readout, FHD41). Incompatible with Open Gate L5/W5.
rem WRITES into coprocessor RAM only (not firmware, not settings). A cold boot (battery out for 10 seconds) returns it to stock.
cd /d "%~dp0"
echo ==== ZV-E10 II 6K-oversampled 1080p 50p/60p apply, kit %VERSION%: zve10m2_apply.py fhd60-oversample ====
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing: run setup.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B "tools\camera_tests\CT6_memory_read_check\zve10m2_apply.py" fhd60-oversample %*
echo.
echo (ZV-E10 II 6K-oversampled 1080p 50p/60p apply, kit %VERSION%, finished)
pause
