@echo off
title ZV-E10 II Aspect Markers Putback
rem Sony ZV-E10 II (firmware 1.02): put Aspect Markers (AS38) and Backup_write clamp (AB38) back to stock in RAM.
rem OFFLINE-EMULATED ONLY - not yet tested on physical hardware.
cd /d "%~dp0"
echo ==== ZV-E10 II Aspect Markers Putback ====
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing: run setup.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B "tools\camera_tests\CT6_memory_read_check\zve10m2_apply.py" aspect-markers-putback %*
echo.
pause
