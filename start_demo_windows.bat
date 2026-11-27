@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"
title EHS Inspector Agent v0.5.1 - Local Web Demo

if not exist "run_demo.py" (
  echo ERROR: run_demo.py is missing. Extract the FULL v0.5 ZIP first.
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  echo [1/2] First launch: installing the local Python environment...
  call "%~dp0install_demo_windows.bat" /no-pause
  if errorlevel 1 (
    echo ERROR: Python environment setup failed.
    pause
    exit /b 1
  )
)
echo [2/2] Starting EHS Inspector Agent v0.5.1...
echo Web address: http://127.0.0.1:8765/
echo Browser will open automatically after the server is ready.
echo To fully exit EHS backend later, run stop_demo_windows.bat.
echo.
".venv\Scripts\python.exe" -u "run_demo.py" --open-browser
set "EXIT_CODE=%ERRORLEVEL%"
echo.
echo EHS server exited. Code: %EXIT_CODE%
if not "%EXIT_CODE%"=="0" echo Check whether another program already occupies port 8765.
pause
exit /b %EXIT_CODE%
