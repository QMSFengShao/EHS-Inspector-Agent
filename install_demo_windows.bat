@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"
set "NO_PAUSE=0"
if /I "%~1"=="/no-pause" set "NO_PAUSE=1"
if not exist ".venv\Scripts\python.exe" (
  echo Creating compatible Python virtual environment...
  py -3.13 --version >nul 2>&1
  if not errorlevel 1 (
    py -3.13 -m venv .venv
  ) else (
    py -3 -m venv .venv
  )
  if errorlevel 1 goto INSTALL_ERROR
)
".venv\Scripts\python.exe" -m pip install -r requirements-demo.txt -r requirements.txt
if errorlevel 1 goto INSTALL_ERROR
echo EHS Inspector Agent v0.5.1 dependencies are ready.
if "%NO_PAUSE%"=="0" pause
exit /b 0

:INSTALL_ERROR
echo ERROR: Python 3.11+ and internet access are needed for initial setup.
if "%NO_PAUSE%"=="0" pause
exit /b 1
