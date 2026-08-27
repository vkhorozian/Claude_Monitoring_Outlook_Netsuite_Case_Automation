@echo off
setlocal

REM Start the Outlook Service Ticket Integration ingestion service.
REM Double-click this file, or run from a command prompt.

cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Virtual environment not found.
    echo Run these commands first:
    echo   python -m venv .venv
    echo   .venv\Scripts\pip install -r requirements.txt
    pause
    exit /b 1
)

if not exist ".env" (
    echo Warning: .env file not found.
    echo Copy .env.example to .env and configure your settings.
    echo.
)

echo Starting Outlook email ingestion service...
echo Press Ctrl+C to stop.
echo.

".venv\Scripts\python.exe" -m app.main
set EXIT_CODE=%ERRORLEVEL%

if %EXIT_CODE% neq 0 (
    echo.
    echo Application exited with error code %EXIT_CODE%.
    pause
)

exit /b %EXIT_CODE%
