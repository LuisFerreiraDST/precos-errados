@echo off
rem Computador de casa: toda a moda (Urban Project, Tommy oficial, Amazon)
cd /d "%~dp0"
call .venv\Scripts\activate.bat
python monitor.py varrer moda >> monitor.log 2>&1
