@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"
title EHS Inspector Agent v0.5.1 - Stop Backend
echo.
echo ===============================================
echo  EHS Inspector Agent v0.5.1 - Full Backend Exit
echo ===============================================
echo.
if not exist "%~dp0stop_demo_windows.ps1" (
  echo ERROR: stop_demo_windows.ps1 is missing. Keep both stop scripts together.
  if /I not "%~1"=="/quiet" pause
  exit /b 3
)
powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "%~dp0stop_demo_windows.ps1"
set "EXIT_CODE=%ERRORLEVEL%"
echo.
if "%EXIT_CODE%"=="0" (
  echo EHS stop check succeeded.
) else (
  echo Stop check returned code %EXIT_CODE%. Read the messages above.
)
echo.
if /I not "%~1"=="/quiet" pause
exit /b %EXIT_CODE%
