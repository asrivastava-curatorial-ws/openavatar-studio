@echo off
rem One command for both: the kiosk program, and the engine's commands such as openavatar-runner doctor
setlocal
set "R=%~dp0resources"
set "RUN="
if "%~1"=="--browser" set "RUN=run"
if defined RUN goto engine
for %%c in (serve run open models storage doctor -h --help --version) do if "%~1"=="%%c" goto engine
start "" "%~dp0OpenAvatar Runner.exe" %*
exit /b
:engine
set "OPENAVATAR_APP=runner"
set "OPENAVATAR_UI=%R%\ui"
set "OPENAVATAR_PACKS=%R%\packs"
set "OPENAVATAR_BIN=%R%\bin"
set "PYTHONNOUSERSITE=1"
"%R%\engine\python\python.exe" -I -B -X utf8 -m openavatar %RUN% %*
