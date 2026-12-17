@echo off
cd /d "%~dp0"
py Analyze_Diagnostics.py
if errorlevel 1 pause
pause
