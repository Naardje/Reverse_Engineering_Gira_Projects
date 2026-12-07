@echo off
setlocal
rem Gira HomeServer Recovery: one window with a tab for each step, 1 to 6 (extract, decode, reconstruct, compare, upload, convert).
rem Tabs 1 and 5 contact a HomeServer only after a typed confirmation. "Gira-Recovery.bat --self-test" runs the offline tests.
set "HERE=%~dp0"
set "PYEXE="
set "PYW="
set "PYARGS="
where py.exe >nul 2>nul
if not errorlevel 1 (
  py -3 -I -B -c "import sys, tkinter; sys.exit(0 if sys.version_info >= (3,8) else 1)" >nul 2>nul
  if not errorlevel 1 (
    set "PYEXE=py.exe"
    set "PYW=pyw.exe"
    set "PYARGS=-3"
  )
)
if not defined PYEXE (
  where python.exe >nul 2>nul
  if not errorlevel 1 (
    python -I -B -c "import sys, tkinter; sys.exit(0 if sys.version_info >= (3,8) else 1)" >nul 2>nul
    if not errorlevel 1 (
      set "PYEXE=python.exe"
      set "PYW=pythonw.exe"
    )
  )
)
if not defined PYEXE (
  echo Python 3.8 or newer with tkinter is required ^(the installer from python.org includes it^).
  pause
  exit /b 1
)
if /i "%~1"=="--self-test" (
  "%PYEXE%" %PYARGS% -I -B "%HERE%gui\recovery_gui.py" --self-test
  exit /b %ERRORLEVEL%
)
where "%PYW%" >nul 2>nul
if errorlevel 1 set "PYW=%PYEXE%"
start "" "%PYW%" %PYARGS% -I -B "%HERE%gui\recovery_gui.py"
exit /b 0
