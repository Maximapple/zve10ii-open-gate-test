@echo off
set "VERSION=0.2"
rem ZV-E10 II (firmware 1.02): apply pal25_hevc_422_zve10m2_v1 (PAL 25p XAVC S 4K 4:2:2 10-bit HEVC VPC 2->7). OFFLINE-EMULATED ONLY — not yet tested on physical hardware.
rem WRITES into the camera's memory (not firmware, not settings). A cold boot (battery out for 10 seconds) returns it to stock.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing: run setup.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B "tools\camera_tests\CT6_memory_read_check\zve10m2_apply.py" pal25-hevc422 %*
echo.
pause
