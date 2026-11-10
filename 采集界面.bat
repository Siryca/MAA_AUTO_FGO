@echo off
chcp 65001 >nul
cd /d "%~dp0"

set "PY=%~dp0..\MaaFGO\python\python.exe"
if not exist "%PY%" set "PY=python"

"%PY%" tools\capture_screens.py %*

echo.
pause
