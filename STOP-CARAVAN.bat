@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0infra\caravan-local.ps1" -Stop %*
set "RESULT=%ERRORLEVEL%"
if /i "%~1" neq "-NoBrowser" pause
exit /b %RESULT%
