@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist .venv (echo Corra primeiro instalar.bat & pause & exit /b 1)
call .venv\Scripts\activate.bat
echo === Relatorio de precos de tecnologia ===
echo 1) Fazer leitura nova de todas as lojas (cerca de 1h15) e abrir o relatorio
echo 2) Abrir o relatorio com a ultima leitura
set /p op=Escolha 1 ou 2 [1]: 
if "%op%"=="2" (python monitor.py relatorio) else (python monitor.py relatorio --ler)
pause
