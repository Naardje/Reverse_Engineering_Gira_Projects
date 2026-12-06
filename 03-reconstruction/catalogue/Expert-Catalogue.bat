@echo off
setlocal
rem Inventory of the Gira Expert installer ZIPs in a folder (default: this folder), merged into catalogue.json.
rem Download the installer ZIPs from Gira yourself. They are unpacked with 7-Zip, never executed.
set "TARGET=%~1"
if not defined TARGET set "TARGET=%~dp0."
where py >/dev/null 2>nul
if errorlevel 1 goto python
py -3 "%~dp0expert_catalogue.py" "%TARGET%" --catalogue "%~dp0catalogue.json"
goto done
:python
where python >/dev/null 2>nul
if errorlevel 1 (
  echo Python 3 is required. Install Python 3.8 or newer.
  pause
  exit /b 1
)
python "%~dp0expert_catalogue.py" "%TARGET%" --catalogue "%~dp0catalogue.json"
:done
set "RC=%ERRORLEVEL%"
if "%RC%"=="2" echo Some inventories are incomplete. See the JSON report.
if not "%RC%"=="0" echo Exit code: %RC%
pause
exit /b %RC%
