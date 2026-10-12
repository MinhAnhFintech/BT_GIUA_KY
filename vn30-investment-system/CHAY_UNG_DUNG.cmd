@echo off
rem One command: build the dashboard if needed, then serve API + UI on 127.0.0.1.
rem   CHAY_UNG_DUNG.cmd          start (build only when frontend\dist is missing)
rem   CHAY_UNG_DUNG.cmd build    rebuild the dashboard first
rem Optional (automated checks): VN30_PORT (default 8000), VN30_NO_BROWSER=1, VN30_NO_PAUSE=1
setlocal
cd /d "%~dp0"
if "%VN30_PORT%"=="" set VN30_PORT=8000
set PY=%USERPROFILE%\.venv\Scripts\python.exe
if not exist "%PY%" (
  echo Khong thay Python venv tai %PY%. Chay CAI_DAT.cmd truoc.
  goto end_fail
)
if /i "%~1"=="build" goto build
if exist "frontend\dist\index.html" goto serve
:build
where npm >nul 2>nul
if errorlevel 1 (
  echo Can Node.js/npm de build giao dien lan dau: https://nodejs.org
  goto end_fail
)
pushd frontend
if not exist node_modules call npm ci || goto failed
call npm run build || goto failed
popd
:serve
echo Mo http://127.0.0.1:%VN30_PORT% (Ctrl+C de dung)
if not defined VN30_NO_BROWSER start "" http://127.0.0.1:%VN30_PORT%/
"%PY%" -m backend.app.api --port %VN30_PORT%
if not defined VN30_NO_PAUSE pause
exit /b 0
:failed
popd
echo Build giao dien that bai.
:end_fail
if not defined VN30_NO_PAUSE pause
exit /b 1
