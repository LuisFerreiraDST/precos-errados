@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist .venv (echo Corra primeiro instalar.bat & pause & exit /b 1)
call .venv\Scripts\activate.bat
echo === Teste de aviso (deve chegar ao Telegram) ===
python monitor.py testar-aviso
echo === Eletronica: todas as lojas ===
python monitor.py varrer worten "radio popular" globaldata castro auchan tek4life darty "ldlc es" "amazon es tech" tentativa
echo === Moda ===
python monitor.py varrer moda
pause
