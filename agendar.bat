@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo A criar tarefas no Agendador de Tarefas do Windows...
schtasks /create /f /tn "PrecosErrados-Eletronica" /tr "\"%~dp0correr_eletronica.bat\"" /sc hourly /st 00:17 || (pause & exit /b 1)
schtasks /create /f /tn "PrecosErrados-Moda" /tr "\"%~dp0correr_moda.bat\"" /sc hourly /mo 3 /st 00:41 || (pause & exit /b 1)
echo.
echo Pronto! Eletronica: de hora a hora. Moda: de 3 em 3 horas.
echo O registo fica em monitor.log nesta pasta.
echo Para desligar, corra desagendar.bat
pause
