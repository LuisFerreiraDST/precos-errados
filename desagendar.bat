@echo off
schtasks /delete /f /tn "PrecosErrados-Eletronica"
schtasks /delete /f /tn "PrecosErrados-Moda"
echo Agendamento removido.
pause
