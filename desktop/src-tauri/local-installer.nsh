; Local test installations require a fresh directory, including on reinstall.
!macro NSIS_HOOK_PREINSTALL
  FindFirst $R8 $R9 "$INSTDIR\*"
  cp_next:
    StrCmp $R9 "" cp_empty
    StrCmp $R9 "." cp_skip
    StrCmp $R9 ".." cp_skip
    FindClose $R8
    MessageBox MB_OK|MB_ICONSTOP "Choose an empty folder for this local test build." /SD IDOK
    SetErrorLevel 1
    Abort
  cp_skip:
    FindNext $R8 $R9
    Goto cp_next
  cp_empty:
    FindClose $R8
!macroend
