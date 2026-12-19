@echo off
cd /d "%~dp0"
python -B V3\uhd.py
if errorlevel 1 pause
