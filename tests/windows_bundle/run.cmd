@echo off
rem Runs run.ps1 next to this file (Windows test programs built by the playground). Double-click it.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run.ps1" %*
echo.
pause
