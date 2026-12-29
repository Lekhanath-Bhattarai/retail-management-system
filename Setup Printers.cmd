@echo off
rem Sets up the Barcode and Receipt printers on this computer. See PRINTERS.md.
rem Install the Xprinter XP-365B driver first, then double-click this file.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\setup_printers.ps1" %*
if not "%errorlevel%"=="0" (
    echo.
    echo Printer setup stopped. Read the red message above, fix it, then double-click this file again.
)
echo.
pause
