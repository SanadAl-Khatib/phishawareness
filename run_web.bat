@echo off
REM Starts the PhishAwareness frontend - Vite dev server on port 5173, and on no other:
REM Vite would take the next port when that is taken, and the browser open what is there.
cd /d "%~dp0frontend"
REM npm writes this file last: an install that was stopped has the folder without it
if exist node_modules\.package-lock.json goto RUN
echo Installing frontend dependencies, first run only...
REM One install at a time: cmd holds the .lock file open for as long as npm runs, and a second
REM window cannot open it. Two installs in one folder take each other's files away.
set "MINE="
(set "MINE=1" & call npm ci) 9>.npm-ci.lock
if not defined MINE goto BUSY
REM asked again for the file npm writes last, not for npm's exit code: errorlevel 1 does not see
REM one below 0, which npm ends with when another program holds a file open
if not exist node_modules\.package-lock.json goto NPMFAIL

:RUN
REM what "npm run dev" starts, by node itself: the file npm starts it through does not work
REM in a folder whose path has an ampersand in it
node node_modules\vite\bin\vite.js --strictPort
pause
exit /b

:BUSY
echo [ERROR] Another window is installing the console's packages, and starts the console after it.
echo         Close this window.
pause & exit /b 1

:NPMFAIL
echo [ERROR] The console's packages were not installed - read the lines above
echo         (is there an internet connection?). Then run this file again.
pause & exit /b 1
