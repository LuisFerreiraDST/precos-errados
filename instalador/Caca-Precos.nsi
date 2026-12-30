; Instalador do Caça-Preços (NSIS). Construído por instalador/construir.sh
; Instala para o utilizador atual, sem pedir administrador:
;   %LOCALAPPDATA%\Programs\Caça-Preços\python   Python embutido (com requests e playwright)
;   %LOCALAPPDATA%\Programs\Caça-Preços\app      o programa
; Os dados (definições, desejos, histórico) ficam em %LOCALAPPDATA%\Caça-Preços e nunca são tocados.
Unicode true
!include "MUI2.nsh"
!include "FileFunc.nsh"

!ifndef VERSAO
  !define VERSAO "0.0.0"
!endif
!define NOME "Caça-Preços"
!define CHAVE_DESINST "Software\Microsoft\Windows\CurrentVersion\Uninstall\CacaPrecos"

Name "${NOME}"
OutFile "Caca-Precos-Setup.exe"
InstallDir "$LOCALAPPDATA\Programs\${NOME}"
RequestExecutionLevel user
SetCompressor /SOLID lzma
BrandingText "${NOME} ${VERSAO}"
VIProductVersion "${VERSAO}.0"
VIAddVersionKey "ProductName" "${NOME}"
VIAddVersionKey "FileDescription" "Instalador do ${NOME}"
VIAddVersionKey "FileVersion" "${VERSAO}"
VIAddVersionKey "ProductVersion" "${VERSAO}"
VIAddVersionKey "LegalCopyright" "Uso pessoal"

!define MUI_ICON "stage\app\app.ico"
!define MUI_UNICON "stage\app\app.ico"
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_TEXT "Abrir o Caça-Preços"
!define MUI_FINISHPAGE_RUN_FUNCTION Abrir
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Portuguese"

Function Abrir
  Exec '"$INSTDIR\python\pythonw.exe" "$INSTDIR\app\app.py"'
FunctionEnd

Section "Caça-Preços"
  ; Fecha a versão que estiver a correr (a própria app pede para sair)
  IfFileExists "$INSTDIR\app\app.py" 0 +3
    ExecWait '"$INSTDIR\python\python.exe" "$INSTDIR\app\app.py" --fechar'
    Sleep 3000
  ; Versões antigas usavam o Agendador de Tarefas
  nsExec::Exec 'schtasks /delete /f /tn "PrecosErrados-Eletronica"'
  nsExec::Exec 'schtasks /delete /f /tn "PrecosErrados-Moda"'

  ; O programa é substituído por inteiro (os dados estão noutra pasta)
  RMDir /r "$INSTDIR\app"
  SetOutPath "$INSTDIR\python"
  File /r "stage\python\*.*"
  SetOutPath "$INSTDIR\app"
  File /r "stage\app\*.*"
  FileOpen $0 "$INSTDIR\app\instalado.txt" w
  FileWrite $0 "Instalado pelo instalador ${VERSAO}$\r$\n"
  FileClose $0

  ; Atalhos: ambiente de trabalho, menu Iniciar e arranque com o Windows (em segundo plano)
  SetOutPath "$INSTDIR\app"
  CreateShortcut "$DESKTOP\${NOME}.lnk" "$INSTDIR\python\pythonw.exe" '"$INSTDIR\app\app.py"' "$INSTDIR\app\app.ico"
  CreateDirectory "$SMPROGRAMS\${NOME}"
  CreateShortcut "$SMPROGRAMS\${NOME}\${NOME}.lnk" "$INSTDIR\python\pythonw.exe" '"$INSTDIR\app\app.py"' "$INSTDIR\app\app.ico"
  CreateShortcut "$SMPROGRAMS\${NOME}\Desinstalar ${NOME}.lnk" "$INSTDIR\Desinstalar.exe"
  CreateShortcut "$SMSTARTUP\${NOME}.lnk" "$INSTDIR\python\pythonw.exe" '"$INSTDIR\app\app.py" --fundo' "$INSTDIR\app\app.ico"

  WriteUninstaller "$INSTDIR\Desinstalar.exe"
  WriteRegStr HKCU "${CHAVE_DESINST}" "DisplayName" "${NOME}"
  WriteRegStr HKCU "${CHAVE_DESINST}" "DisplayVersion" "${VERSAO}"
  WriteRegStr HKCU "${CHAVE_DESINST}" "Publisher" "Caça-Preços"
  WriteRegStr HKCU "${CHAVE_DESINST}" "DisplayIcon" "$INSTDIR\app\app.ico"
  WriteRegStr HKCU "${CHAVE_DESINST}" "UninstallString" '"$INSTDIR\Desinstalar.exe"'
  WriteRegStr HKCU "${CHAVE_DESINST}" "QuietUninstallString" '"$INSTDIR\Desinstalar.exe" /S'
  WriteRegDWORD HKCU "${CHAVE_DESINST}" "NoModify" 1
  WriteRegDWORD HKCU "${CHAVE_DESINST}" "NoRepair" 1
  ${GetSize} "$INSTDIR" "/S=0K" $0 $1 $2
  WriteRegDWORD HKCU "${CHAVE_DESINST}" "EstimatedSize" $0

  ; Atualização feita pela app (modo silencioso): volta a abrir a app no fim
  IfSilent 0 +2
    Call Abrir
SectionEnd

Section "Uninstall"
  ExecWait '"$INSTDIR\python\python.exe" "$INSTDIR\app\app.py" --fechar'
  Sleep 2000
  Delete "$DESKTOP\${NOME}.lnk"
  Delete "$SMSTARTUP\${NOME}.lnk"
  RMDir /r "$SMPROGRAMS\${NOME}"
  RMDir /r "$INSTDIR\app"
  RMDir /r "$INSTDIR\python"
  Delete "$INSTDIR\Desinstalar.exe"
  RMDir "$INSTDIR"
  DeleteRegKey HKCU "${CHAVE_DESINST}"
  MessageBox MB_OK "O programa foi removido. Os seus dados (definições, desejos e histórico de preços) ficaram em $LOCALAPPDATA\Caça-Preços — apague essa pasta se não os quiser guardar." /SD IDOK
SectionEnd
