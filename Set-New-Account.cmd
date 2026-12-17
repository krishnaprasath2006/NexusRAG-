@echo off
setlocal DisableDelayedExpansion
if not exist "%~dp0scripts\desktop.cmd" (
  echo Extract the entire NexusRAG ZIP before opening this file.
  pause
  exit /b 1
)
call "%~dp0scripts\desktop.cmd" account
exit /b %errorlevel%
