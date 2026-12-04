@echo off
title DermaScan AI — Launching Standalone App...
cd /d "%~dp0"

set "APP_URL=http://localhost:8000"
set "APP_PROFILE=%LOCALAPPDATA%\DermaScanAI_AppProfile"
set "PYTHON_EXE=python"
if exist "%~dp0.venv\Scripts\python.exe" set "PYTHON_EXE=%~dp0.venv\Scripts\python.exe"

powershell -NoProfile -Command "try { $r = Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8000/api/health -TimeoutSec 2; if ($r.StatusCode -eq 200) { exit 0 } else { exit 1 } } catch { exit 1 }"
if errorlevel 1 (
    echo Starting DermaScan AI local server...
    start "DermaScan AI Server" /MIN cmd /c "cd /d \"%~dp0\" && \"%PYTHON_EXE%\" run.py --host 0.0.0.0 --no-browser"
    powershell -NoProfile -Command "for ($i=0; $i -lt 45; $i++) { try { $r = Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8000/api/health -TimeoutSec 2; if ($r.StatusCode -eq 200) { exit 0 } } catch {}; Start-Sleep -Seconds 1 }; exit 1"
)

if exist "%ProgramFiles%\Google\Chrome\Application\chrome.exe" (
    start "" "%ProgramFiles%\Google\Chrome\Application\chrome.exe" --app=%APP_URL% --user-data-dir="%APP_PROFILE%" --window-size=1380,860 --no-first-run --no-default-browser-check
    exit /b 0
)
if exist "%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe" (
    start "" "%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe" --app=%APP_URL% --user-data-dir="%APP_PROFILE%" --window-size=1380,860 --no-first-run --no-default-browser-check
    exit /b 0
)
if exist "%ProgramFiles%\Microsoft\Edge\Application\msedge.exe" (
    start "" "%ProgramFiles%\Microsoft\Edge\Application\msedge.exe" --app=%APP_URL% --user-data-dir="%APP_PROFILE%" --window-size=1380,860 --no-first-run --no-default-browser-check
    exit /b 0
)
start "" "%APP_URL%"
