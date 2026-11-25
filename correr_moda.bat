@echo off
cd /d "%~dp0"
call .venv\Scripts\activate.bat
python monitor.py varrer moda >> monitor.log 2>&1
