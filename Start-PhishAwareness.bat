@echo off
setlocal
title PhishAwareness - Run Everything
cd /d "%~dp0"

echo ============================================================
echo   PhishAwareness - one-click launcher (runs everything)
echo ============================================================

REM --- 1. require Python 3.12 (deps do NOT build on 3.14) ---
py -3.12 --version >nul 2>&1
if errorlevel 1 goto NOPY

REM --- 1b. nothing on its ports yet: a second start would break the first one ---
py -3.12 backend\scripts\ports_free.py
if errorlevel 1 goto TAKEN

REM --- 2. backend venv must be Python 3.12 and whole (rebuild if wrong/stopped half-way/absent) ---
REM     python.exe comes first and pip's list of its own files, RECORD, last: a start whose
REM     window was closed in between leaves the one without the other.
cd backend
if not exist ".venv\Scripts\python.exe" goto MAKEVENV
".venv\Scripts\python.exe" -c "import sys, importlib.metadata as m; sys.exit(sys.version_info[:2] != (3, 12) or not any(d.read_text('RECORD') for d in m.distributions(name='pip')))" >nul 2>&1
if errorlevel 1 ( echo [i] Rebuilding venv on Python 3.12... & rmdir /s /q .venv & goto MAKEVENV )
goto DEPS

:MAKEVENV
echo [i] Creating Python 3.12 virtual environment...
py -3.12 -m venv .venv
if errorlevel 1 goto VENVFAIL

:DEPS
echo [i] Installing/refreshing backend dependencies...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q --require-hashes -r requirements.txt
if errorlevel 1 goto PIPFAIL

REM --- 2b. this install's own keys: backend\.env + portal\.env (audit N8) ---
REM Without them both apps would run on keys published in the source code.
REM Quick when they are already in place; never prints a key.
echo [i] Checking this install's own keys...
".venv\Scripts\python.exe" scripts\make_local_secrets.py
if errorlevel 1 goto KEYFAIL
cd ..

REM --- 2c. asked again: another start may have come while this one installed ---
py -3.12 backend\scripts\ports_free.py
if errorlevel 1 goto TAKEN

REM --- 3. start GoPhish (delivery tool) if it sits beside the project ---
echo [i] Starting GoPhish (optional - only needed for live campaigns)...
start "GoPhish" /d "%~dp0." cmd /k .\run_gophish.bat

REM --- 4. start the API and the Web app, each in its own window ---
REM     The folder is given to start (/d), never to cmd: cmd reads its line once more, and an
REM     ampersand or a name in percent signs in the folder's path would break it there.
start "PhishAwareness API" /d "%~dp0." cmd /k .\run_api.bat
start "PhishAwareness Web" /d "%~dp0." cmd /k .\run_web.bat

REM --- 4b. start the Awareness & Remediation Portal (separate service) ---
start "Remediation Portal" /d "%~dp0." cmd /k .\run_portal.bat

REM --- 5. open the apps in the browser once the servers are up ---
echo [i] Waiting for the web servers to come up...
timeout /t 10 >nul
start "" http://localhost:5173
start "" http://localhost:8100

echo.
echo ============================================================
echo  Running. Four windows opened:
echo    - PhishAwareness API      http://localhost:8000
echo    - PhishAwareness Web      http://localhost:5173   ^<-- THE MAIN APP
echo    - Remediation Portal      http://localhost:8100   ^<-- TRAINING PORTAL
echo    - GoPhish (if present)     https://127.0.0.1:3333  (admin)
echo.
echo  Main app: on the very first start the API window prints a one-time
echo           SETUP CODE - enter it in the main app to create the
echo           administrator account, then sign in with it.
echo  Portal:  Administrator -^> sign in with your PhishAwareness operator
echo           login; employees use "Create account" to start training.
echo           For the portal's background sync, generate the service token
echo           in the console (Manage -^> Integration) and paste it into the
echo           portal's Settings. Training works without it.
echo  To STOP everything: just close those windows.
echo ============================================================
pause
exit /b 0

:NOPY
echo [ERROR] Python 3.12 not found (py -3.12).
echo Install it from https://www.python.org/downloads/release/python-31210/
echo Tick "Add python.exe to PATH" during setup, then re-run this file.
pause & exit /b 1

:TAKEN
echo [ERROR] Nothing was started - read the lines above.
pause & exit /b 1

:VENVFAIL
echo [ERROR] Could not create the virtual environment.
pause & exit /b 1

:PIPFAIL
echo [ERROR] Backend dependency install failed (check your internet connection).
pause & exit /b 1

:KEYFAIL
echo [ERROR] This install's keys are not all in place - read the lines above.
echo         Nothing was started. Fix what they name, then run this file again.
pause & exit /b 1
