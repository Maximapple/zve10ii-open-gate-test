@echo off
rem ZV-E10 II (firmware 1.02): hardened Wi-Fi-only FTP Transfer settings UI v2 (T36 -> T37 -> O19 -> X19 -> T19 -> O21 -> X21). RAM-only.
rem OFFLINE-EMULATED ONLY -- NOT YET TESTED ON PHYSICAL HARDWARE.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing: run setup.cmd first.
  pause
  exit /b 1
)
set /p W=Type WIFI-ON once Wi-Fi Connect is ON in the Network menu: 
if /i not "%W%"=="WIFI-ON" (
  echo Not confirmed: nothing was sent.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B "tools\camera_tests\CT6_memory_read_check\zve10m2_apply.py" ftp %*
echo.
pause
