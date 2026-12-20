@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Caça-Preços - instalação
echo === Caça-Preços: instalação ===
echo.
where python >nul 2>nul || (echo Python nao encontrado. Instale em https://www.python.org/downloads/ e marque "Add Python to PATH". & pause & exit /b 1)

rem Versoes antigas usavam o Agendador de Tarefas: a app substitui-o (evita procuras a dobrar)
schtasks /delete /f /tn "PrecosErrados-Eletronica" >nul 2>nul
schtasks /delete /f /tn "PrecosErrados-Moda" >nul 2>nul

if not exist .venv python -m venv .venv || (pause & exit /b 1)
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip -q
pip install -r requirements.txt -q || (pause & exit /b 1)
python -m playwright install chromium || (pause & exit /b 1)
if not exist config.toml copy config.exemplo.toml config.toml >nul

echo.
echo A criar o atalho no ambiente de trabalho e o arranque com o Windows...
python app.py --instalar-atalhos

echo.
echo === Pronto! ===
echo O Caça-Preços vai abrir agora. Na primeira vez, va a Definicoes e ponha o Telegram.
echo Daqui para a frente abra-o pelo atalho "Caça-Preços" no ambiente de trabalho.
start "" .venv\Scripts\pythonw.exe app.py
timeout /t 5 >nul
