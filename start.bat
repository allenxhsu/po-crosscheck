@echo off
REM Run PO Crosscheck from source on Windows (needs Python 3.10+ from python.org or the Microsoft Store).
REM First run creates a private .venv here and installs the app; later runs start instantly.
setlocal
cd /d "%~dp0"
set PY=
where py >nul 2>nul && set PY=py -3
if "%PY%"=="" ( where python >nul 2>nul && set PY=python )
if "%PY%"=="" (
  echo Python 3.10 or newer is required: https://www.python.org/downloads/  ^(tick "Add python.exe to PATH"^)
  pause
  exit /b 1
)
if not exist ".venv\Scripts\po-crosscheck.exe" (
  echo First run: setting up, about a minute...
  %PY% -m venv .venv || goto :fail
  ".venv\Scripts\python.exe" -m pip install --quiet --upgrade pip
  ".venv\Scripts\python.exe" -m pip install --quiet . || goto :fail
)
".venv\Scripts\po-crosscheck.exe" %*
exit /b %errorlevel%
:fail
echo Setup failed. If you are behind a company proxy, set HTTPS_PROXY and try again.
pause
exit /b 1
