@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist .venv (echo Corra primeiro instalar.bat & pause & exit /b 1)
call .venv\Scripts\activate.bat
echo === Teste de aviso (deve chegar ao Telegram) ===
python monitor.py testar-aviso
echo === Worten (as outras lojas correm no GitHub) ===
python monitor.py varrer worten
echo === Moda: Tommy oficial e Amazon ===
python monitor.py varrer "tommy oficial" amazon
pause
