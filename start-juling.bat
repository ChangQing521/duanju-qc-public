@echo off
setlocal EnableExtensions

cd /d "%~dp0"
chcp 65001 >nul
set "SETUP_SCRIPT=%~dp0scripts\setup.ps1"
set "START_SCRIPT=%~dp0scripts\start.ps1"
set "PROJECT_PYTHON=%~dp0.venv\Scripts\python.exe"

if not exist "%SETUP_SCRIPT%" (
    echo [Juling] Missing setup script: %SETUP_SCRIPT%
    goto :failed
)
if not exist "%START_SCRIPT%" (
    echo [Juling] Missing start script: %START_SCRIPT%
    goto :failed
)

if not exist "%PROJECT_PYTHON%" (
    echo [Juling] First run: preparing the project environment...
    powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%SETUP_SCRIPT%"
    if errorlevel 1 goto :failed
)

echo [Juling] Starting backend and frontend...
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%START_SCRIPT%" %*
set "EXIT_CODE=%ERRORLEVEL%"
if not "%EXIT_CODE%"=="0" goto :failed_with_code
exit /b 0

:failed
set "EXIT_CODE=1"

:failed_with_code
echo [Juling] Startup failed with exit code %EXIT_CODE%.
pause
exit /b %EXIT_CODE%
