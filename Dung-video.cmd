@echo off
cd /d "%~dp0"
python -B V3\studio.py "%~1"
if errorlevel 1 pause
