@echo off
rem The command-line tool: openavatar doctor, openavatar models, openavatar storage ...
setlocal
set "R=%~dp0resources"
set "OPENAVATAR_UI=%R%\ui"
set "OPENAVATAR_PACKS=%R%\packs"
set "OPENAVATAR_BIN=%R%\bin"
set "PYTHONNOUSERSITE=1"
"%R%\engine\python\python.exe" -I -B -X utf8 -m openavatar %*
