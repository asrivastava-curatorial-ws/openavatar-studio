; Added to the script that the packager writes for the three set-up programs.

; What happens with a file that is opened by a double click. The packager leaves out the quotation marks, although the path has spaces.
!macro openWith CLASS
  WriteRegStr SHELL_CONTEXT "Software\Classes\${CLASS}\shell\open\command" "" '"$appExe" "%1"'
!macroend
!macro customInstall
  !if "${PRODUCT_NAME}" == "OpenAvatar Runner"
    !insertmacro openWith "OpenAvatar project"
    !insertmacro openWith "OpenAvatar models"
  !endif
  !if "${PRODUCT_NAME}" == "OpenAvatar Animator"
    !insertmacro openWith "OpenAvatar figure"
    !insertmacro openWith "OpenAvatar show"
  !endif
!macroend

; After removing the program, nothing starts together with the PC any more. Models, projects and settings are never touched.
!macro customUnInstall
  ${ifNot} ${isUpdated}
    DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "${APP_ID}"
  ${endIf}
!macroend
