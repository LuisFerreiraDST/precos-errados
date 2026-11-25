@echo off
cd /d "%~dp0"
call .venv\Scripts\activate.bat
python monitor.py varrer worten "radio popular" >> monitor.log 2>&1
