@echo off
rem ZV-E10 II (firmware 1.02): apply ntsc30_hevc_zve10m2_v1 (NH37: XAVC S 4K 29.97p HEVC 4:2:0/4:2:2 10-bit). 100%% volatile RAM only.
rem Hardware-Verified on NTSC 1.02 (#14: 3840x2160 29.97p HEVC 4:2:2 10-bit ~140 Mbps, V60 OK).
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing: run setup.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B "tools\camera_tests\CT6_memory_read_check\zve10m2_apply.py" ntsc30hevc %*
echo.
pause
