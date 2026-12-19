@echo off
setlocal
title PhishAwareness - the demo's reset
cd /d "%~dp0"

echo ============================================================
echo   PhishAwareness - the demo's reset: its kept copy put back
echo ============================================================

REM Phase 9c (L4; decision 8 (1)). Puts the demo's kept copy, demo\phishawareness-demo.kept.db
REM (Keep-Demo.bat takes it), back over the demo database, demo\phishawareness-demo.db - only
REM while the demo is stopped: nothing may answer on its ports 8000 and 5173 (close the demo's
REM two windows first; a database copied while its API writes is torn). The database it replaces
REM is set aside, with its -wal and -shm, never deleted. It works in the demo folder alone, on
REM those two fixed names - never on the real install's database, never on backend\.env, which
REM it does not read. It starts nothing and installs nothing.
REM The kept copy, and every copy set aside, hold what the demo database holds: your password hash,
REM your two-step secret and your Claude key (encrypted) - never share them, and delete the demo
REM folder after the judges (SR-18). It prints no file's content.

REM --- the demo folder, as Start-Demo.bat takes it (begin) ---
if not defined DEMO_DIR set "DEMO_DIR=%~dp0demo"
if "%DEMO_DIR:~-1%"=="\" set "DEMO_DIR=%DEMO_DIR:~0,-1%"
REM --- the demo folder (end) ---

set "PYEXE=%~dp0backend\.venv\Scripts\python.exe"
if not exist "%PYEXE%" goto NOVENV

REM --- the step: the demo's ports, its folder's files, the copy - it says what it did ---
cd /d "%~dp0backend"
"%PYEXE%" scripts\demo_kept.py reset
if errorlevel 1 goto FAILED
cd /d "%~dp0"
echo.
echo  Start-Demo.bat starts the demo on the database put back.
pause
exit /b 0

:NOVENV
echo [ERROR] The backend's Python is missing (backend\.venv).
echo         Nothing was changed. Run setup.bat once first.
pause & exit /b 1

:FAILED
cd /d "%~dp0"
echo [ERROR] The reset was not done - read the lines above.
pause & exit /b 1
