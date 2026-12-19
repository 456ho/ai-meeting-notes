@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo === STT Continuous Learning ===
echo Checking if batch calibration is still running...

REM Wait for batch_calibrate to finish (check every 30s)
:wait_loop
tasklist /FI "WINDOWTITLE eq batch_calibrate" 2>nul | find /i "python" >nul
if %errorlevel%==0 (
    echo Batch calibration still running, waiting...
    timeout /t 30 /nobreak >nul
    goto wait_loop
)

echo Starting continuous learning (50 videos/hour)...
python -u -m stt.continuous_learn --per-hour 50 --stop-after 0
pause
