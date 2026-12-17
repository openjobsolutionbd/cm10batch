@echo off
title Chrome Opener - Safe Shutdown
setlocal
where py >nul 2>&1
if errorlevel 1 (
    echo Python was not found.
    pause
    exit /b 1
)
py "%~dp0Chrome_Opener_Shut_Down.py"
endlocal
