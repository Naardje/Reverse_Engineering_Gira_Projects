@echo off
setlocal
rem Resolve the launcher folder and the input before changing directory: when the
rem launcher is started by a relative path, cmd re-evaluates %~dp0 against the new folder.
rem Drop an .hst file on this launcher, or start it and type the path.
set "HERE=%~dp0"
set "INPUT="
if not "%~1"=="" set "INPUT=%~f1"
cd /d "%HERE%"
title Gira HomeServer HST Upload v0.1.0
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
  echo Python 3.8+ not found. Nothing installed or sent.
  pause
  exit /b 1
)
echo Running offline safety tests - no network traffic.
"%PYEXE%" %PYARGS% -I -B "%HERE%hs_transfer_upload.py" --self-test
if errorlevel 1 (
  echo Safety tests failed. All network traffic blocked.
  pause
  exit /b 1
)
echo.
if not defined INPUT (
  "%PYEXE%" %PYARGS% -I -B "%HERE%hs_transfer_upload.py"
) else (
  "%PYEXE%" %PYARGS% -I -B "%HERE%hs_transfer_upload.py" "%INPUT%"
)
set "RC=%ERRORLEVEL%"
echo.
pause
exit /b %RC%
