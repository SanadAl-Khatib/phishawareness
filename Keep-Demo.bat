@echo off
setlocal
title PhishAwareness - the demo's kept copy
cd /d "%~dp0"

echo ============================================================
echo   PhishAwareness - the demo's kept copy taken, for its reset
echo ============================================================

REM Phase 9c (L4; decision 8 (1)). Takes the demo's kept copy, demo\phishawareness-demo.kept.db,
REM of the demo database, demo\phishawareness-demo.db - after 9c's rehearsal, when the demo is as
REM the judges should see it; Reset-Demo.bat puts it back. Only while the demo is stopped: nothing
REM may answer on its ports 8000 and 5173 (close the demo's two windows first; a database copied
REM while its API writes is torn). A kept copy taken before is set aside, never deleted. It works
REM in the demo folder alone, on those two fixed names - never on the real install's database,
REM never on backend\.env, which it does not read. It starts nothing and installs nothing.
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
"%PYEXE%" scripts\demo_kept.py keep
if errorlevel 1 goto FAILED
cd /d "%~dp0"
echo.
echo  Reset-Demo.bat puts the kept copy back whenever the demo must start from it again.
pause
exit /b 0

:NOVENV
echo [ERROR] The backend's Python is missing (backend\.venv).
echo         Nothing was changed. Run setup.bat once first.
pause & exit /b 1

:FAILED
cd /d "%~dp0"
echo [ERROR] The kept copy was not taken - read the lines above.
pause & exit /b 1
