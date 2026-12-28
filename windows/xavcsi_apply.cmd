@echo off
rem ZV-E10 II (firmware 1.02): apply ogfilesi2560_zve10m2_v1 (SI19: XAVC S-I 4K All-Intra 3840x2560). 100%% volatile RAM only.
rem OFFLINE-EMULATED ONLY -- NOT YET TESTED ON PHYSICAL HARDWARE.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing: run setup.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B "tools\camera_tests\CT6_memory_read_check\zve10m2_apply.py" xavcsi %*
echo.
pause
