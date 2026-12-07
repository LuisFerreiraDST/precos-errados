@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist .venv (echo Corra primeiro instalar.bat & pause & exit /b 1)
call .venv\Scripts\activate.bat
echo === Teste de aviso (deve chegar ao Telegram) ===
python monitor.py testar-aviso
echo === Eletronica (Worten, Radio Popular, Globaldata, Castro, Auchan) ===
python monitor.py varrer worten "radio popular" globaldata castro auchan
echo === Moda ===
python monitor.py varrer moda
pause
