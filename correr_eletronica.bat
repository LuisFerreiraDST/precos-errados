@echo off
rem No computador de casa so corre a Worten: as outras lojas correm no GitHub, 24 h por dia
cd /d "%~dp0"
call .venv\Scripts\activate.bat
python monitor.py varrer worten >> monitor.log 2>&1
