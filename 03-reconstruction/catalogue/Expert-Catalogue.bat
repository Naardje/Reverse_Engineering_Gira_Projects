@echo off
setlocal
rem Inventory of the Gira Expert installer ZIPs in a folder (default: this folder), merged into catalogue.json.
rem Download the installer ZIPs from Gira yourself. They are unpacked with 7-Zip, never executed.
set "HERE=%~dp0"
set "TARGET=%~f1"
if "%~1"=="" set "TARGET=%HERE%."
set "PYEXE="
set "PYARGS="
where py.exe >nul 2>nul
if not errorlevel 1 (
  py -3 -I -B -c "import sys; sys.exit(0 if sys.version_info >= (3,8) else 1)" >nul 2>nul
  if not errorlevel 1 (
    set "PYEXE=py.exe"
    set "PYARGS=-3"
  )
)
if not defined PYEXE (
  where python.exe >nul 2>nul
  if not errorlevel 1 (
    python -I -B -c "import sys; sys.exit(0 if sys.version_info >= (3,8) else 1)" >nul 2>nul
    if not errorlevel 1 set "PYEXE=python.exe"
  )
)
if not defined PYEXE (
  echo Python 3.8 or newer is required.
  pause
  exit /b 1
)
"%PYEXE%" %PYARGS% -I -B "%HERE%expert_catalogue.py" "%TARGET%" --catalogue "%HERE%catalogue.json"
set "RC=%ERRORLEVEL%"
if "%RC%"=="2" echo Some inventories are incomplete. See the JSON report.
if not "%RC%"=="0" echo Exit code: %RC%
pause
exit /b %RC%
