@echo off
set "VERSION=0.2"
rem ZV-E10 II (firmware 1.02): read-only check of lens_af_bypass_zve10m2_v1 (Erlla Method 05 lens AF filter getter). OFFLINE-EMULATED ONLY — not yet tested on physical hardware.
rem READ-ONLY: nothing in the camera's memory or settings is changed. Extra options are passed on, e.g.  --dry-run  --selftest
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing: run setup.cmd first.
  pause
  exit /b 1
)
set /p FWV=Firmware version shown in the camera's menu (Setup, Version), e.g. 1.02:
".venv\Scripts\python.exe" -I -B "tools\camera_tests\CT6_memory_read_check\zve10m2_run.py" LAF15 --go --firmware-shown %FWV% %*
echo.
pause
