@echo off
REM Starts the PhishAwareness frontend - Vite dev server on port 5173, and on no other:
REM Vite would take the next port when that is taken, and the browser open what is there.
cd /d "%~dp0frontend"
REM npm writes this file last: an install that was stopped has the folder without it
if exist node_modules\.package-lock.json goto RUN
echo Installing frontend dependencies, first run only...
call npm ci
if errorlevel 1 goto NPMFAIL

:RUN
call npm run dev -- --strictPort
pause
exit /b

:NPMFAIL
echo [ERROR] The console's packages were not installed - read the lines above
echo         (is there an internet connection?). Then run this file again.
pause & exit /b 1
