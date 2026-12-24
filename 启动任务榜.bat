@echo off
cd /d "%~dp0"
where python >nul 2>&1
if errorlevel 1 (
  echo Python was not found. Please install Python 3.10 or newer.
  pause
  exit /b 1
)
echo Starting Task Board. Keep this window open.
start "Task Board" /min python server.py
ping 127.0.0.1 -n 2 >nul
start "" http://localhost:8787
