@echo off
title 3 Core Agent OS - keep this window open
cd /d "%~dp0"
set PY=
where python >nul 2>nul && set PY=python
if not defined PY where py >nul 2>nul && set PY=py -3
if not defined PY (
  echo Python was not found. Install Python from https://www.python.org/downloads/
  echo Tick "Add python.exe to PATH" during setup, then run this again.
  pause
  exit /b 1
)
echo Starting your agents...
start "" /min cmd /c "timeout /t 2 >nul & start http://127.0.0.1:8790"
%PY% app\agent_os.py
pause
