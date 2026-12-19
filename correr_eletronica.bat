@echo off
rem Computador de casa: le todas as lojas de eletronica (inclui as que bloqueiam a cloud)
cd /d "%~dp0"
call .venv\Scripts\activate.bat
python monitor.py varrer worten "radio popular" globaldata castro auchan tek4life darty "ldlc es" "amazon es tech" tentativa >> monitor.log 2>&1
