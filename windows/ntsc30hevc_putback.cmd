@echo off
rem ZV-E10 II (firmware 1.02): put back ntsc30_hevc_zve10m2_v1 (NH38: restore XAVC S 4K 29.97p AVC).
rem Hardware-Verified on NTSC 1.02 (#14).
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing: run setup.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B "tools\camera_tests\CT6_memory_read_check\zve10m2_apply.py" ntsc30hevc-putback %*
echo.
pause
