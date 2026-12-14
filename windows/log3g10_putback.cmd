@echo off
set "VERSION=0.2"
title ZV-E10 II log3g10-putback - kit %VERSION%
rem ZV-E10 II (firmware 1.02): put back stock S-Log3 gamma LUTs (LG17).
rem OFFLINE-EMULATED ONLY -- not yet tested on physical hardware. WRITES into the camera's volatile memory (Gamma LUTs: 100% volatile RAM; Table A: 0x02a4000d in coprocessor RAM, run putback to restore).
cd /d "%~dp0"
echo ==== ZV-E10 II log3g10-putback, kit %VERSION%: zve10m2_apply.py log3g10-putback (c7d264cd3e68); LG17 d83f7a21 ====
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing: run setup.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B "tools\camera_tests\CT6_memory_read_check\zve10m2_apply.py" log3g10-putback %*
echo.
echo (ZV-E10 II log3g10-putback, kit %VERSION%, finished)
pause
