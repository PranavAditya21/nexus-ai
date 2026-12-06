@echo off
setlocal
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"

echo ============================================
echo   Starting NEXUS AI (Backend + Frontend)
echo ============================================

if not exist "%ROOT%\.env" (
    copy "%ROOT%\.env.example" "%ROOT%\.env" >nul
    echo Created .env from .env.example. Remember to set GROQ_API_KEY if needed.
)

echo [1/3] Applying database migrations...
pushd "%ROOT%\backend"
"%ROOT%\backend\.venv\Scripts\alembic.exe" upgrade head
popd

echo [2/3] Starting Backend API on http://127.0.0.1:8000 ...
start "NEXUS AI - Backend API" cmd /k "cd /d ""%ROOT%\backend"" && .venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000"

echo [3/3] Starting Frontend UI on http://localhost:5173 ...
start "NEXUS AI - Frontend UI" cmd /k "cd /d ""%ROOT%\frontend"" && npm run dev -- --port 5173"

timeout /t 3 /nobreak >nul
start "" "http://localhost:5173"

echo.
echo NEXUS AI is launching! Close the two opened terminal windows whenever you want to stop the servers.
endlocal
