@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Stop VMForge Studio

if not exist "data\server.pid" (
  echo No running record found; the service may not be running.
  echo Note: this only affects the web UI, powered-on VMs are untouched.
  pause
  exit /b 0
)

set /p PID=<data\server.pid
if "%PID%"=="" (
  echo PID file is empty, skipping.
  del /q "data\server.pid" >nul 2>&1
  pause
  exit /b 0
)

echo Stopping the management service ^(PID %PID%^)...
taskkill /F /PID %PID% >nul 2>&1
if errorlevel 1 (
  echo Process already gone; cleaning up the record.
) else (
  echo Management service stopped.
)
del /q "data\server.pid" >nul 2>&1

echo.
echo Note: VM power states are unchanged. Power off VMs from the UI if needed.
ping -n 4 127.0.0.1 >nul
