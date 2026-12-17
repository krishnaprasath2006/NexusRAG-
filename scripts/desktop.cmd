@echo off
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0.." || goto fail
set "PYTHONUTF8=1"
set "PYTHONUNBUFFERED=1"
set "PYTHONPATH="
if exist "backend\.venv\Scripts\python.exe" goto run
if /i "%~1"=="stop" goto noenv
echo Setting up a private Python environment. First setup needs internet.
where py.exe >nul 2>&1
if errorlevel 1 goto needpython
py -3.11 -m venv "backend\.venv"
if errorlevel 1 goto needpython
:run
"backend\.venv\Scripts\python.exe" "scripts\desktop.py" "%~1"
if errorlevel 1 goto fail
if /i "%~1"=="models" pause
exit /b 0
:needpython
echo Install Python 3.11 x64 with the Windows py launcher and try again.
goto fail
:noenv
echo No project Python environment in this folder.
:fail
echo NexusRAG did not finish. Read the error above. Press a key to close.
pause >nul
exit /b 1
