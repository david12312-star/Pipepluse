@echo off
cd /d "%~dp0"
python -m simplepulse --gui
if errorlevel 1 pause
