Unicode True

!include "MUI2.nsh"
!include "FileFunc.nsh"

!define APP_NAME "MyDBMCP"
!define APP_PUBLISHER "MyDBMCP"
!define UNINSTALL_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APP_NAME}"
!define STARTUP_KEY "Software\Microsoft\Windows\CurrentVersion\Run"

Name "${APP_NAME} ${APP_VERSION}"
OutFile "${OUT_FILE}"
InstallDir "$LOCALAPPDATA\Programs\${APP_NAME}"
InstallDirRegKey HKCU "${UNINSTALL_KEY}" "InstallLocation"
RequestExecutionLevel user

VIProductVersion "${APP_BASE_VERSION}.0"
VIAddVersionKey "ProductName" "${APP_NAME}"
VIAddVersionKey "FileDescription" "${APP_NAME} Setup"
VIAddVersionKey "FileVersion" "${APP_VERSION}"
VIAddVersionKey "ProductVersion" "${APP_VERSION}"
VIAddVersionKey "CompanyName" "${APP_PUBLISHER}"
VIAddVersionKey "LegalCopyright" "MyDBMCP Contributors"

!define MUI_ABORTWARNING
!define MUI_ICON "${ICON_FILE}"
!define MUI_UNICON "${ICON_FILE}"
!define MUI_FINISHPAGE_RUN "$INSTDIR\MyDBMCP.exe"
!define MUI_FINISHPAGE_RUN_TEXT "Launch ${APP_NAME} now"

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH

!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES

!insertmacro MUI_LANGUAGE "English"

Section "MyDBMCP Core Files (Required)" SecCore
  SectionIn RO
  SetOutPath "$INSTDIR"
  File /r "${SOURCE_DIR}\*.*"

  WriteUninstaller "$INSTDIR\Uninstall.exe"

  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayName" "${APP_NAME}"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayVersion" "${APP_VERSION}"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "Publisher" "${APP_PUBLISHER}"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayIcon" "$INSTDIR\MyDBMCP.exe"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoRepair" 1

  ${GetSize} "$INSTDIR" "/S=0K" $0 $1 $2
  IntFmt $0 "0x%08X" $0
  WriteRegDWORD HKCU "${UNINSTALL_KEY}" "EstimatedSize" "$0"
SectionEnd

Section "Start Menu & Desktop Shortcuts" SecShortcuts
  CreateDirectory "$SMPROGRAMS\${APP_NAME}"
  CreateShortcut "$SMPROGRAMS\${APP_NAME}\${APP_NAME}.lnk" "$INSTDIR\MyDBMCP.exe" "" "$INSTDIR\MyDBMCP.exe" 0
  CreateShortcut "$SMPROGRAMS\${APP_NAME}\${APP_NAME} (Show Monitor).lnk" "$INSTDIR\MyDBMCP.exe" "--show-monitor" "$INSTDIR\MyDBMCP.exe" 0
  CreateShortcut "$SMPROGRAMS\${APP_NAME}\Uninstall ${APP_NAME}.lnk" "$INSTDIR\Uninstall.exe"
  CreateShortcut "$DESKTOP\${APP_NAME}.lnk" "$INSTDIR\MyDBMCP.exe" "" "$INSTDIR\MyDBMCP.exe" 0
SectionEnd

Section /o "Launch MyDBMCP on Windows Startup" SecStartup
  WriteRegStr HKCU "${STARTUP_KEY}" "${APP_NAME}" '"$INSTDIR\MyDBMCP.exe"'
SectionEnd

Section "Add to User PATH (enables mydbmcp-bridge)" SecPath
  System::Call 'Kernel32::SetEnvironmentVariable(t "MYDBMCP_PATH_DIR", t "$INSTDIR")'
  nsExec::ExecToLog "powershell.exe -NoProfile -NonInteractive -WindowStyle Hidden -Command $\"$$d = $$env:MYDBMCP_PATH_DIR; $$p = [Environment]::GetEnvironmentVariable('Path', 'User'); $$parts = @(); if ($$p) { $$parts = $$p.Split(';') | Where-Object { $$_ -and ($$_ -ne $$d) } }; [Environment]::SetEnvironmentVariable('Path', (($$parts + $$d) -join ';'), 'User')$\""
SectionEnd

LangString DESC_SecCore ${LANG_ENGLISH} "Installs MyDBMCP.exe, mydbmcp-bridge.exe, and runtime libraries."
LangString DESC_SecShortcuts ${LANG_ENGLISH} "Creates Start Menu and Desktop shortcuts for MyDBMCP."
LangString DESC_SecStartup ${LANG_ENGLISH} "Automatically starts MyDBMCP in the system tray when you sign in."
LangString DESC_SecPath ${LANG_ENGLISH} "Adds the install directory to your User PATH so AI agents can run mydbmcp-bridge directly."

!insertmacro MUI_FUNCTION_DESCRIPTION_BEGIN
  !insertmacro MUI_DESCRIPTION_TEXT ${SecCore} $(DESC_SecCore)
  !insertmacro MUI_DESCRIPTION_TEXT ${SecShortcuts} $(DESC_SecShortcuts)
  !insertmacro MUI_DESCRIPTION_TEXT ${SecStartup} $(DESC_SecStartup)
  !insertmacro MUI_DESCRIPTION_TEXT ${SecPath} $(DESC_SecPath)
!insertmacro MUI_FUNCTION_DESCRIPTION_END

Section "Uninstall"
  System::Call 'Kernel32::SetEnvironmentVariable(t "MYDBMCP_PATH_DIR", t "$INSTDIR")'
  nsExec::ExecToLog "powershell.exe -NoProfile -NonInteractive -WindowStyle Hidden -Command $\"$$d = $$env:MYDBMCP_PATH_DIR; $$p = [Environment]::GetEnvironmentVariable('Path', 'User'); if ($$p) { $$parts = $$p.Split(';') | Where-Object { $$_ -and ($$_ -ne $$d) } }; [Environment]::SetEnvironmentVariable('Path', ($$parts -join ';'), 'User')$\""

  DeleteRegValue HKCU "${STARTUP_KEY}" "${APP_NAME}"
  DeleteRegKey HKCU "${UNINSTALL_KEY}"

  Delete "$DESKTOP\${APP_NAME}.lnk"
  RMDir /r "$SMPROGRAMS\${APP_NAME}"
  RMDir /r "$INSTDIR"
SectionEnd
