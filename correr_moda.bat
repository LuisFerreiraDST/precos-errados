@echo off
rem Tommy oficial e Amazon so funcionam a partir de casa; a Urban Project corre no GitHub
cd /d "%~dp0"
call .venv\Scripts\activate.bat
python monitor.py varrer "tommy oficial" amazon >> monitor.log 2>&1
