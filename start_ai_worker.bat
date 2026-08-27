@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Virtual environment not found.
    echo Run these commands first:
    echo   python -m venv .venv
    echo   .venv\Scripts\pip install -r requirements.txt
    pause
    exit /b 1
)

echo Starting AI Worker (Phase 3)...
echo Make sure ANTHROPIC_API_KEY is set in .env
echo.

".venv\Scripts\python.exe" -m app.ai.run_worker
set EXIT_CODE=%ERRORLEVEL%

if %EXIT_CODE% neq 0 (
    echo.
    echo AI worker exited with error code %EXIT_CODE%.
    pause
)

exit /b %EXIT_CODE%
