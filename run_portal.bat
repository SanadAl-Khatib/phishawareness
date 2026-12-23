@echo off
REM Starts the Awareness & Remediation Portal (a SEPARATE service) on port 8100.
REM It reuses the backend's Python 3.12 venv and talks to PhishAwareness over
REM REST at http://127.0.0.1:8000, or where portal\.env (PA_BASE_URL) or the portal's
REM Settings page says. Running under the venv python EXPLICITLY is what prevents the
REM "ModuleNotFoundError" that happens under system Python.
cd /d "%~dp0portal"
set "PYEXE=%~dp0backend\.venv\Scripts\python.exe"
if not exist "%PYEXE%" (
  echo [ERROR] Backend venv missing. Run Start-PhishAwareness.bat first.
  pause & exit /b 1
)

REM ensure the portal's deps are in the shared venv (idempotent + quick)
echo [i] Checking portal dependencies...
"%PYEXE%" -m pip install --disable-pip-version-check -q --require-hashes -r requirements.txt
if errorlevel 1 (
  echo [ERROR] The portal's packages were not installed - read the lines above.
  echo         The portal was not started. Run this file again once that is solved.
  pause & exit /b 1
)

REM no setting is given here: one set in this window would win over portal\.env
echo [i] Starting the portal on http://localhost:8100
echo     Background sync: every 300 s, or as PORTAL_AUTO_SYNC_SECONDS in portal\.env says (0 = off)
REM uvicorn takes FORWARDED_ALLOW_IPS before it loads the portal: portal\.env is given to it too
set "ENVFILE="
if exist .env if not defined PORTAL_USE_DOTENV set "ENVFILE=--env-file .env"
REM One portal at a time: cmd holds the .lock file open for as long as the portal runs, and a second
REM window cannot open it. Two started together on a new install both made its database, and failed.
set "MINE="
(set "MINE=1" & "%PYEXE%" -m uvicorn app.main:app --port 8100 %ENVFILE%) 9>.portal.lock
if not defined MINE goto BUSY
pause
exit /b

:BUSY
echo [ERROR] The portal was not started: it is starting or running already, in a window of its own.
echo         Close this window.
pause & exit /b 1
