@echo off
setlocal

echo ============================================
echo   TagCast - Dev Server
echo ============================================
echo.

cd /d "%~dp0"
cd backend
if errorlevel 1 (
    echo [ERROR] Cannot enter backend directory
    pause
    exit /b 1
)

echo Working dir: %CD%
echo.

echo [1/4] Stopping any old server on port 8000...
for /f "tokens=5" %%a in ('netstat -aon ^| findstr ":8000 " ^| findstr "LISTENING"') do (
    echo   Killing process %%a
    taskkill /F /PID %%a >nul 2>&1
)
echo.

echo [2/4] Installing dependencies...
pip install -r requirements.txt -q 2>nul

echo [3/4] Database will be initialized on startup.
echo.
echo [4/4] Starting server...
echo.
echo ============================================
echo.
echo   Homepage:    http://localhost:8000
echo   Login:       http://localhost:8000/pages/login.html
echo   SuperAdmin:  http://localhost:8000/pages/super-admin/dashboard.html
echo   API Docs:    http://localhost:8000/docs
echo.
echo   Press Ctrl+C to stop
echo.
echo ============================================
echo.

python -m uvicorn app.main:app --host 0.0.0.0 --port 8000

pause
