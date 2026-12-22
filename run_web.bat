@echo off
REM Starts the PhishAwareness frontend - Vite dev server on port 5173, and on no other:
REM Vite would take the next port when that is taken, and the browser open what is there.
cd /d "%~dp0frontend"
if not exist node_modules echo Installing frontend dependencies, first run only...
if not exist node_modules call npm ci
call npm run dev -- --strictPort
pause
