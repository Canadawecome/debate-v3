@echo off
cd /d "%~dp0"
python -B debate.py
if errorlevel 1 pause
