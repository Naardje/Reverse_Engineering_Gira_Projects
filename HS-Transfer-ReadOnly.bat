@echo off
setlocal
cd /d "%~dp0"
title Gira HomeServer PRG.DAT Extractor v0.1.0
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
"%PYEXE%" %PYARGS% -I -B "%~dp0hs_transfer_readonly.py" --self-test
if errorlevel 1 (
  echo Safety tests failed. All network traffic blocked.
  pause
  exit /b 1
)
echo.
"%PYEXE%" %PYARGS% -I -B "%~dp0hs_transfer_readonly.py"
set "RC=%ERRORLEVEL%"
echo.
pause
exit /b %RC%
