@echo off
setlocal EnableExtensions

REM Start the Outlook Service Ticket Integration web UI.
REM   start_web.bat          - prompts: local or LAN
REM   start_web.bat local    - this PC only (127.0.0.1)
REM   start_web.bat lan      - LAN (0.0.0.0) for http://<pc-ip>:8000
REM Only one web server can use port 8000 at a time.
REM First-time LAN: run allow_lan_access.ps1 as Administrator.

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

set "MODE=%~1"
if /I "%MODE%"=="lan" goto :mode_lan
if /I "%MODE%"=="local" goto :mode_local
if /I "%MODE%"=="localhost" goto :mode_local

echo.
echo Web server mode
echo   [1] Local only  - http://127.0.0.1:8000  (this PC)
echo   [2] LAN         - other devices on your network
echo.
set /p "CHOICE=Choose 1 or 2 [1]: "
if "%CHOICE%"=="" set "CHOICE=1"
if "%CHOICE%"=="2" goto :mode_lan
if /I "%CHOICE%"=="lan" goto :mode_lan
goto :mode_local

:mode_local
set "WEB_BIND_LAN="
set "WEB_HOST=127.0.0.1"
echo.
echo Starting web application (local only)...
echo Open http://127.0.0.1:8000 in your browser.
echo Press Ctrl+C to stop.
echo.
goto :run

:mode_lan
REM WEB_BIND_LAN wins over .env WEB_HOST=127.0.0.1
set "WEB_BIND_LAN=1"
set "WEB_HOST=0.0.0.0"
echo.
echo Starting web application (LAN)...
echo.
echo Local:  http://127.0.0.1:8000
for /f "tokens=2 delims=:" %%A in ('ipconfig ^| findstr /R /C:"IPv4 Address"') do (
    for /f "tokens=* delims= " %%B in ("%%A") do (
        if not "%%B"=="127.0.0.1" echo LAN:    http://%%B:8000
    )
)
echo.
echo If other PCs cannot connect, run allow_lan_access.ps1 as Administrator once.
echo Press Ctrl+C to stop.
echo.
goto :run

:run
".venv\Scripts\python.exe" -m app.web
set EXIT_CODE=%ERRORLEVEL%

if %EXIT_CODE% neq 0 (
    echo.
    echo Application exited with error code %EXIT_CODE%.
    pause
)

exit /b %EXIT_CODE%
