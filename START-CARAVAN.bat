@echo off
setlocal EnableExtensions
 title Caravan Launcher
set "ROOT=%~dp0"
cd /d "%ROOT%"

echo.
echo  ==========================================
echo       CARAVAN - LOCAL DEVELOPMENT
echo  ==========================================
echo.

where node >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Node.js was not found. Install Node.js 20.9 or newer, then rerun this file.
  pause
  exit /b 1
)
where npm >nul 2>nul
if errorlevel 1 (
  echo [ERROR] npm was not found. Reinstall Node.js with npm included.
  pause
  exit /b 1
)

where py >nul 2>nul
if not errorlevel 1 (
  set "PYTHON_CMD=py -3"
) else (
  where python >nul 2>nul
  if errorlevel 1 (
    echo [ERROR] Python 3.11 or newer was not found. Install Python and enable PATH access.
    pause
    exit /b 1
  )
  set "PYTHON_CMD=python"
)

if not exist ".env" (
  copy ".env.example" ".env" >nul
  echo [INFO] Created .env from .env.example.
)
if not exist "apps\web\.env.local" (
  copy "apps\web\.env.local.example" "apps\web\.env.local" >nul
  echo [INFO] Created frontend .env.local.
)

rem Lightweight SQLite is the default. Docker/PostGIS is opt-in only.
if "%CARAVAN_USE_DOCKER%"=="1" goto :docker_mode
set "DATABASE_URL=sqlite:///./caravan_dev.db"
set "REDIS_URL="
echo [INFO] SQLite mode selected. Docker is not required.
goto :infrastructure_ready

:docker_mode
where docker >nul 2>nul
if errorlevel 1 (
  echo [ERROR] CARAVAN_USE_DOCKER=1, but Docker was not found.
  pause
  exit /b 1
)
docker info >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Docker Desktop is not running. Start it or unset CARAVAN_USE_DOCKER.
  pause
  exit /b 1
)
echo [INFO] Starting optional PostGIS and Redis containers...
docker compose -f infra\docker-compose.yml up -d --wait
if errorlevel 1 goto :docker_error
set "DATABASE_URL=postgresql+psycopg://caravan:caravan_dev_password@127.0.0.1:5432/caravan"
set "REDIS_URL=redis://127.0.0.1:6379/0"
echo [INFO] PostGIS + Redis mode selected.

:infrastructure_ready
if not exist "apps\api\.venv\Scripts\python.exe" (
  echo [INFO] Creating Python virtual environment...
  %PYTHON_CMD% -m venv apps\api\.venv
  if errorlevel 1 goto :python_error
)

echo [INFO] Installing / verifying backend dependencies...
"apps\api\.venv\Scripts\python.exe" -m pip install -r apps\api\requirements-dev.txt
if errorlevel 1 goto :python_error

echo [INFO] Applying database migrations...
pushd apps\api
".venv\Scripts\python.exe" -m alembic upgrade head
if errorlevel 1 (
  popd
  echo [ERROR] Database migration failed. Check the local database configuration.
  pause
  exit /b 1
)
popd

if not exist "apps\web\node_modules\next\package.json" goto :install_frontend
if not exist "apps\web\node_modules\ogl\package.json" goto :install_frontend
goto :frontend_ready

:install_frontend
echo [INFO] Installing frontend dependencies. This requires an internet connection on first run...
pushd apps\web
call npm install
if errorlevel 1 (
  popd
  echo [ERROR] Frontend dependency installation failed.
  pause
  exit /b 1
)
popd

:frontend_ready

echo [INFO] Starting the Caravan API...
start "Caravan API" /D "%ROOT%apps\api" cmd /k ".venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000"

echo [INFO] Starting the Caravan web app...
start "Caravan Web" /D "%ROOT%apps\web" cmd /k "npm run dev"

timeout /t 4 /nobreak >nul
start "" http://localhost:3000

echo.
echo  ==========================================
echo   CARAVAN IS STARTING
echo.
echo   Web app:  http://localhost:3000
echo   API:      http://127.0.0.1:8000
echo   API docs: http://127.0.0.1:8000/docs
echo.
echo   SQLite is the default. For optional Docker mode,
echo   set CARAVAN_USE_DOCKER=1 before running this file.
echo  ==========================================
echo.
pause
exit /b 0

:docker_error
echo [ERROR] Docker services could not be started.
pause
exit /b 1

:python_error
echo [ERROR] Backend setup failed. Check Python and package installation.
pause
exit /b 1
