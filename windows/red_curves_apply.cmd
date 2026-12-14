@echo off
set "VERSION=0.2"
title ZV-E10 II red-curves - kit %VERSION%
rem ZV-E10 II (firmware 1.02): apply RED Log3G10 + RWG (LG16 + RW16).
rem OFFLINE-EMULATED ONLY -- not yet tested on physical hardware. WRITES into the camera's volatile memory (Gamma LUTs: 100% volatile RAM; Table A: 0x02a4000d in coprocessor RAM, run putback to restore).
cd /d "%~dp0"
echo ==== ZV-E10 II red-curves, kit %VERSION%: zve10m2_apply.py red-curves (c7d264cd3e68); LG16 c80382ab; RW16 14213f04 ====
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing: run setup.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B "tools\camera_tests\CT6_memory_read_check\zve10m2_apply.py" red-curves %*
echo.
echo (ZV-E10 II red-curves, kit %VERSION%, finished)
pause
