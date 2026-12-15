@echo off
chcp 65001 >nul
cd /d "%~dp0"
title VMForge Studio 2.0.0

set "PY="
if exist "%~dp0runtime\python.exe" set "PY=%~dp0runtime\python.exe"
if not defined PY (
  where python >nul 2>nul && set "PY=python"
)
if not defined PY (
  where py >nul 2>nul && set "PY=py"
)
if not defined PY (
  echo [ERROR] Python not found. The bundled runtime\python.exe may be missing or broken.
  echo         Re-extract the full package, or install Python 3.9+ with "Add to PATH".
  pause
  exit /b 1
)

set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8

rem Prefer pythonw: no console window, detached from this one
set "PYW="
if exist "%~dp0runtime\pythonw.exe" set "PYW=%~dp0runtime\pythonw.exe"
if not defined PYW (
  where pythonw >nul 2>nul && set "PYW=pythonw"
)
if not defined PYW set "PYW=%PY%"

rem First run: preflight check (prints a summary, never blocks startup)
if not exist "data\settings.json" (
  "%PY%" "%~dp0tools\init_check.py"
  echo.
)

rem Already running: just open the browser
if exist "data\server.pid" (
  set /p OLD=<data\server.pid
  tasklist /FI "PID eq %OLD%" 2>nul | find "%OLD%" >nul && (
    echo VMForge Studio 2.0.0 is already running. Opening the UI...
    start "" http://127.0.0.1:58888/login
    exit /b 0
  )
)

echo Starting VMForge Studio 2.0.0 ...
start "" "%PYW%" "%~dp0server.py" --port 58888 --open
rem Poll for the listener (up to ~20s) instead of a fixed delay
for /L %%i in (1,1,20) do (
  netstat -ano | findstr ":58888" | findstr "LISTENING" >nul
  if not errorlevel 1 goto :listening
  ping -n 2 127.0.0.1 >nul
)
:listening
netstat -ano | findstr ":58888" | findstr "LISTENING" >nul
if errorlevel 1 (
  echo.
  echo  ============================================================
  echo  [ERROR] Service failed to start: port 58888 is not listening.
  echo          Do not guess. Run this line in the window to see the full error:
  echo          "%PY%" "%~dp0server.py" --port 58888
  echo          Or double-click setup.bat for an environment check.
  echo          Common causes: missing runtime\python.exe, port 58888 in use,
  echo                        VMware Workstation missing or non-default path.
  echo  ============================================================
  echo.
  pause
  exit /b 1
)
echo.
echo   VMForge Studio 2.0.0
echo   Login:      http://127.0.0.1:58888/login
echo   Account:    admin / qwe123R!  ^(change it after first login^)
echo   First run:  the setup wizard opens automatically after login
echo   Problems:   a red banner appears at the top of the UI
echo   Stop:       double-click stop.bat ^(VMs are NOT powered off^)
echo   You can close this window; the service keeps running.
ping -n 5 127.0.0.1 >nul
