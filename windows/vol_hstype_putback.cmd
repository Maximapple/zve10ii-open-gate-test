@echo off
rem ZV-E10 II (firmware 1.02): OFFLINE-EMULATED ONLY - not yet tested on physical hardware:
rem Volatile Movie-only HsTypeToIndex putback (VH42).
rem WRITES into camera RAM only (zero writes to 0x015ff090 / BKID 0x00030072). A cold boot returns it to stock.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing: run setup.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B "tools\camera_tests\CT6_memory_read_check\zve10m2_apply.py" vol-hstype-putback %*
echo.
pause
