@echo off
setlocal
cd /d "%~dp0.." || exit /b 1
echo PC-HOT Weekly - LOCAL ONLY - no fetch, email, commit or push
if not exist ".venv\Scripts\python.exe" (
    echo Missing .venv. See README.md for setup.
    if /i not "%~1"=="--no-pause" pause
    exit /b 1
)
".venv\Scripts\python.exe" -B -X utf8 scripts\local_weekly.py
set "result=%ERRORLEVEL%"
if not "%result%"=="0" echo Local rehearsal FAILED. Check the error above.
if /i not "%~1"=="--no-pause" pause
exit /b %result%
