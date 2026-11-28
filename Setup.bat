@echo off
REM Double-click this file to install Bridge. It runs setup.ps1 (PowerShell) without changing your system's script policy.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup.ps1"
echo.
pause
