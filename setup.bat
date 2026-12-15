@echo off
chcp 65001 >nul
cd /d "%~dp0"
title VMForge Studio 2.0.0 - Preflight Check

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
"%PY%" "%~dp0tools\init_check.py"
echo.
pause
