@echo off
rem ZV-E10 II (firmware 1.02): put back Wi-Fi FTP Transfer UI v2 stack (X22 -> O22 -> T20 -> X20 -> O20 -> T38).
rem OFFLINE-EMULATED ONLY -- NOT YET TESTED ON PHYSICAL HARDWARE.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing: run setup.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B "tools\camera_tests\CT6_memory_read_check\zve10m2_apply.py" ftp-putback %*
echo.
pause
