@echo off
rem Installs the Retail Management System on this computer, or updates it.
rem Double-click this file in the downloaded folder. See INSTALL-WINDOWS.md.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\install_production.ps1" %*
if errorlevel 1 (
    echo.
    echo Installation stopped. Read the red message above, fix it, then double-click this file again.
)
echo.
pause
