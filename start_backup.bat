@echo off
setlocal

REM Snapshot this project every 20 minutes into:
REM   C:\_MY_CODE\Cursor\Outlook Service Ticket Integration Backup Folder
REM Double-click this file, or run from a command prompt.
REM Press Ctrl+C to stop.

cd /d "%~dp0"

if not exist "scripts\backup-project.ps1" (
    echo Backup script not found: scripts\backup-project.ps1
    pause
    exit /b 1
)

set "BACKUP_ROOT=C:\_MY_CODE\Cursor\Final Sandbox Netsuite AI Integration Build\Outlook Service Ticket Integration Backup Folder"

echo Starting timed project backup...
echo Snapshots go to:
echo   %BACKUP_ROOT%
echo Press Ctrl+C to stop.
echo.

powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\backup-project.ps1" -BackupRoot "%BACKUP_ROOT%"
set EXIT_CODE=%ERRORLEVEL%

if %EXIT_CODE% neq 0 (
    echo.
    echo Backup script exited with error code %EXIT_CODE%.
    pause
)

exit /b %EXIT_CODE%
