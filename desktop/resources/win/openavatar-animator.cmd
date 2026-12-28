@echo off
rem One command for both: the program, and the engine's commands such as openavatar-animator boards
setlocal
set "R=%~dp0resources"
for %%c in (serve boards install add storage -h --help --version) do if "%~1"=="%%c" goto engine
start "" "%~dp0OpenAvatar Animator.exe" %*
exit /b
:engine
set "OPENAVATAR_APP=animator"
set "OPENAVATAR_UI=%R%\ui"
set "PYTHONNOUSERSITE=1"
"%R%\engine\python\python.exe" -I -B -X utf8 -m openavatar %*
