@echo off
setlocal EnableDelayedExpansion
title DermaScan AI — Universal Windows App Installer
cd /d "%~dp0"

echo ============================================================
echo   DermaScan AI — Offline 65+ Condition Skin AI Installer
echo ============================================================
echo.

where python >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python 3.10+ is required. Please install Python from https://www.python.org/downloads/
    echo         Make sure to check "Add Python to PATH" during installation.
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo [1/4] Creating isolated Python virtual environment (.venv)...
    python -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Failed to create virtual environment.
        pause
        exit /b 1
    )
) else (
    echo [1/4] Found existing virtual environment (.venv).
)

echo [2/4] Installing DermaScan AI backend dependencies...
".venv\Scripts\python.exe" -m pip install --upgrade pip >nul 2>&1
".venv\Scripts\python.exe" -m pip install -r backend\requirements.txt
if errorlevel 1 (
    echo [ERROR] Failed to install Python requirements.
    pause
    exit /b 1
)

if not exist "backend\saved_model\personal_bot\merged_int8.safetensors" (
    echo.
    echo [3/4] Downloading Offline INT8 Personal AI Bot (1.47 GB, optional)...
    ".venv\Scripts\python.exe" backend\ml\download_personal_bot.py
) else (
    echo [3/4] Offline INT8 Personal AI Bot already installed.
)

echo [4/4] Creating Desktop and Start Menu shortcuts for DermaScan AI...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ws = New-Object -ComObject WScript.Shell; " ^
  "$appDir = (Get-Location).Path; " ^
  "$target = Join-Path $appDir 'Launch_DermaScan_AI.bat'; " ^
  "$icon = Join-Path $appDir 'frontend\public\dermascan.ico'; " ^
  "foreach ($dir in @([Environment]::GetFolderPath('Desktop'), (Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs'))) { " ^
  "  $sc = $ws.CreateShortcut((Join-Path $dir 'DermaScan AI.lnk')); " ^
  "  $sc.TargetPath = $target; " ^
  "  $sc.WorkingDirectory = $appDir; " ^
  "  if (Test-Path $icon) { $sc.IconLocation = $icon }; " ^
  "  $sc.Description = 'DermaScan AI — Offline 14-Language Skin Condition Recognition App'; " ^
  "  $sc.Save(); " ^
  "}"

echo.
echo ============================================================
echo   Installation complete! Launching DermaScan AI...
echo   You can reopen it anytime from your Desktop or Start Menu.
echo ============================================================
call "%~dp0Launch_DermaScan_AI.bat"
