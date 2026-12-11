@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === A preparar o monitor de precos ===
where python >nul 2>nul || (echo Python nao encontrado. Instale em https://www.python.org/downloads/ e marque "Add Python to PATH". & pause & exit /b 1)
if not exist .venv python -m venv .venv || (pause & exit /b 1)
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt || (pause & exit /b 1)
python -m playwright install chromium || (pause & exit /b 1)
if not exist config.toml copy config.exemplo.toml config.toml >nul
echo.
python monitor.py configurar
echo.
echo === Pronto! ===
echo 1. Abra config.toml no Bloco de Notas e ponha o token e o chat id do Telegram (ver README.md).
echo 2. Depois faca duplo clique em arrancar.bat
pause
