@echo off
REM =====================================================================
REM  PhishAwareness - one-click setup
REM  Installs Python 3.12, Node.js, GoPhish (optional) and all project
REM  dependencies, so the app is ready to run. Uses winget.
REM
REM  Administrator rights are required to install Python/Node, so you
REM  will see a Windows UAC prompt. The app itself runs without admin.
REM  After this finishes, double-click Start-PhishAwareness.bat.
REM =====================================================================
net session >nul 2>&1
if not errorlevel 1 goto ELEVATED
echo Requesting administrator privileges to install prerequisites...
REM The path of setup.ps1 goes through the environment: an apostrophe in it broke this line.
REM PowerShell itself is started as administrator, not setup.bat: Windows would run that
REM through cmd, which an ampersand in the path stops.
set "SETUP_PS1=%~dp0setup.ps1"
powershell -NoProfile -Command "Start-Process -Verb RunAs -FilePath (Join-Path $PSHOME 'powershell.exe') -ArgumentList ('-NoProfile -ExecutionPolicy Bypass -File ' + [char]34 + $env:SETUP_PS1 + [char]34)"
exit /b

:ELEVATED
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup.ps1"
