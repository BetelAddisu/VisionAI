@echo off
REM VisionAI one-click start for Windows.
REM First run: creates a private Python environment (.venv) and installs
REM dependencies (needs internet, takes a few minutes). Later runs start fast.
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
  echo Python was not found. Install Python 3.11 or newer from https://www.python.org/downloads/
  echo During setup, tick "Add python.exe to PATH". Then run this file again.
  pause
  exit /b 1
)

where ffmpeg >nul 2>nul
if errorlevel 1 (
  echo ffmpeg was not found. Install it by opening PowerShell and running:
  echo     winget install Gyan.FFmpeg
  echo Then close this window and run this file again.
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo Setting up VisionAI for the first time...
  python -m venv .venv || goto :fail
  ".venv\Scripts\python.exe" -m pip install --upgrade pip
  ".venv\Scripts\python.exe" -m pip install -e . || goto :fail
)

echo Starting VisionAI at http://localhost:12000  (close this window to stop)
start "" http://localhost:12000
".venv\Scripts\python.exe" -m uvicorn backend.main:app --host 127.0.0.1 --port 12000
pause
exit /b 0

:fail
echo Setup failed. Copy the messages above and share them so the problem can be fixed.
pause
exit /b 1
