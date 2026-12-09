@echo off
setlocal
cd /d "%~dp0"
echo Stopping Caravan development processes...
taskkill /FI "WINDOWTITLE eq Caravan API*" /T /F >nul 2>nul
taskkill /FI "WINDOWTITLE eq Caravan Web*" /T /F >nul 2>nul
echo Caravan API and Web terminal processes have been asked to stop.
choice /M "Also stop the PostGIS and Redis Docker containers"
if errorlevel 2 goto :done
where docker >nul 2>nul
if not errorlevel 1 docker compose -f infra\docker-compose.yml stop
:done
echo Done.
pause
