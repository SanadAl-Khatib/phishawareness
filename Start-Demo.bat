@echo off
setlocal
title PhishAwareness - the demo
cd /d "%~dp0"

echo ============================================================
echo   PhishAwareness - the judges' demo, on a database of its own
echo ============================================================

REM Phase 9c (L1; decisions 8 (1) and 41 (1)). The demo runs on its own database,
REM demo\phishawareness-demo.db, with the settings below - made in this window only,
REM they win over backend\.env, which is left as it is and still gives this install's
REM keys. It starts the demo's API and console only. It installs nothing. Only you
REM start it: the demo database holds your password, two-step secret and Claude key.

REM --- the demo's own environment (begin) ---
if not defined DEMO_DIR set "DEMO_DIR=%~dp0demo"
if "%DEMO_DIR:~-1%"=="\" set "DEMO_DIR=%DEMO_DIR:~0,-1%"
set "ENV=development"
set "DATABASE_URL=sqlite:///%DEMO_DIR:\=/%/phishawareness-demo.db"
set "NIGHTLY_RECOMPUTE=0"
set "USE_ALEMBIC=0"
set "SIGN_IN_COUNTRIES=off"
set "MAIL_OUTBOX_DIR=%DEMO_DIR%\mail_outbox"
set "DEV_OUTBOX_VIEWER=1"
set "CONSOLE_URL=http://localhost:5173"
REM --- the demo's own environment (end) ---

set "PYEXE=%~dp0backend\.venv\Scripts\python.exe"
if not exist "%PYEXE%" goto NOVENV
REM npm writes this file last: an install that was stopped has the folder without it
if not exist "%~dp0frontend\node_modules\.package-lock.json" goto NONODE

REM --- 1. this install's own keys, and nothing on the demo's ports 8000 and 5173 ---
cd /d "%~dp0backend"
echo [i] Checking this install's keys and the demo's ports...
"%PYEXE%" scripts\demo_ready.py
if errorlevel 1 goto NOTREADY

REM --- 2. the demo seed, at every start: it migrates the demo database, adds what is missing ---
if not exist "%DEMO_DIR%\" mkdir "%DEMO_DIR%"
"%PYEXE%" scripts\demo_seed.py
if errorlevel 1 goto SEEDFAIL

REM --- 3. the demo's API on 127.0.0.1:8000; its console, Vite's dev server on localhost:5173,
REM     started by node itself: npm starts nothing in a folder with an ampersand in its path.
REM     demo_api.py is uvicorn with the start's lock held while it runs: a second start is refused ---
start "PhishAwareness demo - API" /d "%~dp0backend" cmd /k ".venv\Scripts\python.exe scripts\demo_api.py --host 127.0.0.1 --port 8000"
start "PhishAwareness demo - console" /d "%~dp0frontend" cmd /k "node node_modules\vite\bin\vite.js --strictPort"

REM --- 4. the console opened once both answer: on localhost, never 127.0.0.1 (decision 18);
REM     one that does not answer is said, with what to do - never that the demo runs ---
echo [i] Waiting for the demo's API and console to answer...
"%PYEXE%" scripts\demo_ready.py --wait
if errorlevel 1 goto NOTSTARTED
start "" http://localhost:5173
cd /d "%~dp0"

echo.
echo ============================================================
echo  The demo is running, in two windows:
echo    - the demo API       http://127.0.0.1:8000
echo    - the demo console   http://localhost:5173
echo  Open the console on localhost, never on 127.0.0.1: the demo's
echo  landing page answers on 127.0.0.1 and must not get its cookies.
echo.
echo  A new demo database: the API window prints a one-time SETUP CODE.
echo  Enter it in the console to make the super administrator. Then read
echo  the setup link by TYPING this address into the browser's bar:
echo      http://localhost:8000/dev/outbox
echo  - a click from another page is refused there. If backend\.env
echo  names an SMTP server, the link is in that mailbox.
echo.
echo  No GoPhish and no portal run in the demo.
echo  To STOP the demo: close its two windows.
echo ============================================================
pause
exit /b 0

:NOVENV
echo [ERROR] The backend's Python is missing (backend\.venv).
echo         The demo installs nothing: run setup.bat once first.
pause & exit /b 1

:NONODE
echo [ERROR] The console's packages are missing or not complete (frontend\node_modules).
echo         The demo installs nothing: run setup.bat once first.
pause & exit /b 1

:NOTREADY
echo [ERROR] The demo was not started - read the lines above.
pause & exit /b 1

:NOTSTARTED
echo.
echo [ERROR] The demo did not start: the port named above does not answer.
echo         8000: the window "PhishAwareness demo - API"
echo         5173: the window "PhishAwareness demo - console"
echo         1. Read the last lines of that window: they say why.
echo         2. Close both of these windows.
echo         3. Double-click Start-Demo.bat again.
pause & exit /b 1

:SEEDFAIL
echo [ERROR] The demo seed did not finish - read the lines above. Nothing was started.
pause & exit /b 1
