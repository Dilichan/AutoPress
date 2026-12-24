@echo off
cd /d "%~dp0"
py "%~dp0macro_recorder.py"
if errorlevel 1 pause
