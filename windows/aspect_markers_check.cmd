@echo off
title ZV-E10 II Aspect Markers Check
rem Sony ZV-E10 II (firmware 1.02): read-only check for 16:9 Aspect Marker (AS36) and Backup_write@PLT+8 clamp (AB36).
rem OFFLINE-EMULATED ONLY - not yet tested on physical hardware.
cd /d "%~dp0"
echo ==== ZV-E10 II Aspect Markers Check (read-only) ====
echo OFFLINE-EMULATED ONLY - not yet tested on physical hardware.
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing: run setup.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B "tools\camera_tests\CT6_memory_read_check\zve10m2_apply.py" aspect-markers-check %*
echo.
pause
