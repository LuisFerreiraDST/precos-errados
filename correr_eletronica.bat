@echo off
cd /d "%~dp0"
call .venv\Scripts\activate.bat
python monitor.py varrer worten "radio popular" globaldata castro auchan >> monitor.log 2>&1
