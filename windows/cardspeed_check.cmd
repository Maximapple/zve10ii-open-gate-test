@echo off
set "VERSION=0.2"
title ZV-E10 II cardspeed-check - kit %VERSION%
rem ZV-E10 II (firmware 1.02): Read-only check of full card-speed check off (F36, cardspeed_off_zve10m2_v1). Writes nothing.
rem Read-only check: writes nothing.
cd /d "%~dp0"
echo ==== ZV-E10 II cardspeed-check, kit %VERSION%: zve10m2_apply.py cardspeed-check; F36 c72cb36b ====
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing: run setup.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B "tools\camera_tests\CT6_memory_read_check\zve10m2_apply.py" cardspeed-check %*
echo.
echo (ZV-E10 II cardspeed-check, kit %VERSION%, finished)
pause
