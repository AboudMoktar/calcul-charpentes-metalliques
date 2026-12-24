; Installateur Windows — installation pour l'utilisateur courant, sans droits d'administrateur, sans Internet.
Unicode true
!include "MUI2.nsh"
!include "FileFunc.nsh"
!include "x64.nsh"
!include "WinVer.nsh"
!define NOM "Calcul Charpentes Métalliques"
!define COURT "CalculCharpentes"
!define CLE "Software\Microsoft\Windows\CurrentVersion\Uninstall\${COURT}"
Name "${NOM}"
OutFile "sortie\${COURT}-${VERSION}-installation.exe"
InstallDir "$LOCALAPPDATA\Programs\${COURT}"
InstallDirRegKey HKCU "Software\${COURT}" "Dossier"
RequestExecutionLevel user
SetCompressor /SOLID lzma
ManifestDPIAware true
VIProductVersion "${VERSION}.0"
VIAddVersionKey /LANG=1036 "ProductName" "${NOM}"
VIAddVersionKey /LANG=1036 "FileDescription" "Installation de ${NOM}"
VIAddVersionKey /LANG=1036 "FileVersion" "${VERSION}"
VIAddVersionKey /LANG=1036 "LegalCopyright" ""
!define MUI_ICON "icone.ico"
!define MUI_UNICON "icone.ico"
!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TEXT "Ce programme installe ${NOM} ${VERSION} sur ce poste.$\r$\n$\r$\nLe logiciel fonctionne sans Internet. Lors d'une mise à jour, vos projets, moteurs et sauvegardes sont conservés.$\r$\n$\r$\nFermez le logiciel s'il est ouvert, puis cliquez sur Suivant."
!define MUI_FINISHPAGE_RUN "$INSTDIR\${COURT}.exe"
!define MUI_FINISHPAGE_RUN_TEXT "Ouvrir le logiciel"
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "French"

Function .onInit
  ${IfNot} ${RunningX64}
  ${OrIfNot} ${AtLeastWin10}
    MessageBox MB_ICONSTOP "Ce logiciel nécessite Windows 10 ou 11 en 64 bits." /SD IDOK
    Abort
  ${EndIf}
FunctionEnd

; Un exécutable ouvert ne peut pas être remplacé : on le dit au lieu d'installer à moitié.
!macro VerifierFerme
  ${If} ${FileExists} "$INSTDIR\${COURT}.exe"
    ClearErrors
    FileOpen $0 "$INSTDIR\${COURT}.exe" a
    ${If} ${Errors}
      MessageBox MB_ICONSTOP "Le logiciel est ouvert. Fermez-le puis recommencez." /SD IDOK
      Abort
    ${EndIf}
    FileClose $0
  ${EndIf}
!macroend

Section "Installer"
  !insertmacro VerifierFerme
  RMDir /r "$INSTDIR\_internal"
  SetOutPath "$INSTDIR"
  File /r "sortie\${COURT}\*.*"
  WriteUninstaller "$INSTDIR\desinstaller.exe"
  CreateShortcut "$SMPROGRAMS\${NOM}.lnk" "$INSTDIR\${COURT}.exe"
  CreateShortcut "$DESKTOP\${NOM}.lnk" "$INSTDIR\${COURT}.exe"
  WriteRegStr HKCU "Software\${COURT}" "Dossier" "$INSTDIR"
  WriteRegStr HKCU "${CLE}" "DisplayName" "${NOM}"
  WriteRegStr HKCU "${CLE}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${CLE}" "DisplayIcon" "$INSTDIR\${COURT}.exe"
  WriteRegStr HKCU "${CLE}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${CLE}" "UninstallString" '"$INSTDIR\desinstaller.exe"'
  WriteRegStr HKCU "${CLE}" "QuietUninstallString" '"$INSTDIR\desinstaller.exe" /S'
  WriteRegDWORD HKCU "${CLE}" "NoModify" 1
  WriteRegDWORD HKCU "${CLE}" "NoRepair" 1
  ${GetSize} "$INSTDIR" "/S=0K" $0 $1 $2
  IntFmt $0 "0x%08X" $0
  WriteRegDWORD HKCU "${CLE}" "EstimatedSize" "$0"
SectionEnd

; La désinstallation ne touche JAMAIS aux données ($LOCALAPPDATA\CalculCharpentes).
Section "Uninstall"
  !insertmacro VerifierFerme
  RMDir /r "$INSTDIR\_internal"
  Delete "$INSTDIR\${COURT}.exe"
  Delete "$INSTDIR\desinstaller.exe"
  RMDir "$INSTDIR"
  Delete "$SMPROGRAMS\${NOM}.lnk"
  Delete "$DESKTOP\${NOM}.lnk"
  DeleteRegKey HKCU "${CLE}"
  DeleteRegKey HKCU "Software\${COURT}"
  MessageBox MB_ICONINFORMATION "Logiciel désinstallé. Vos projets, moteurs et sauvegardes sont conservés dans :$\r$\n$LOCALAPPDATA\${COURT}" /SD IDOK
SectionEnd
