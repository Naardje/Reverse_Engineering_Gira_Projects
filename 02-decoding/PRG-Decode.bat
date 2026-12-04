@echo off
setlocal
cd /d "%~dp0"
title Gira HomeServer PRG.DAT Decoder v0.1.0
if "%~1"=="" (
  echo Drag a prg.dat file onto this launcher.
  echo Usage: PRG-Decode.bat path\to\prg.dat
  pause
  exit /b 1
)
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
  echo Python 3.8+ not found. Nothing decoded.
  pause
  exit /b 1
)
echo Running offline self-test.
"%PYEXE%" %PYARGS% -I -B "%~dp0prg_decode.py" --self-test
if errorlevel 1 (
  echo Self-test failed. Nothing decoded.
  pause
  exit /b 1
)
echo.
"%PYEXE%" %PYARGS% -I -B "%~dp0prg_decode.py" "%~1" --auto
set "RC=%ERRORLEVEL%"
echo.
pause
exit /b %RC%
