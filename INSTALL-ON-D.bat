@echo off
title Install 3 Core Agent OS on D:
if not exist "D:\" (
  echo D: drive not found. This system installs on D: only.
  pause
  exit /b 1
)
if /I "%~dp0"=="D:\3CoreAgents\" (
  echo Already installed here. Just run START-3CORE-AGENTS.bat
  pause
  exit /b 0
)
echo Installing 3 Core Agent OS to D:\3CoreAgents ...
if not exist "D:\3CoreAgents\app" mkdir "D:\3CoreAgents\app"
xcopy /E /Y /I "%~dp0app" "D:\3CoreAgents\app" >nul
copy /Y "%~dp0START-3CORE-AGENTS.bat" "D:\3CoreAgents\" >nul
copy /Y "%~dp0README.md" "D:\3CoreAgents\" >nul
copy /Y "%~dp0TEST-TOMORROW.md" "D:\3CoreAgents\" >nul
echo.
echo Done. Your agents, tasks and config will live in D:\3CoreAgents\data
echo (Re-running this installer never deletes your data or config.)
echo.
echo Now double-click D:\3CoreAgents\START-3CORE-AGENTS.bat
pause
