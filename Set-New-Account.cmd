@echo off
setlocal
cd /d "%~dp0"
set "OWNER_SETUP_ON_LAUNCH=true"
pushd frontend
call npm.cmd run build
if errorlevel 1 (
  popd
  echo Frontend build failed. No account changes were made.
  pause
  exit /b 1
)
popd
powershell.exe -NoProfile -File "%~dp0scripts\start-workspace.ps1"
if errorlevel 1 pause
endlocal
