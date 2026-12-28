@echo off
rem ZV-E10 II (firmware 1.02): READ-ONLY check for optional Cine EI live-view Base ISO readout (H36: cineei_hud_zve10m2_v1).
rem OFFLINE-EMULATED ONLY -- NOT YET TESTED ON PHYSICAL HARDWARE.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing: run setup.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B "tools\camera_tests\CT6_memory_read_check\zve10m2_apply.py" cineei-hud-check %*
echo.
pause
