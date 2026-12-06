@echo off
setlocal
rem Gira HomeServer Recovery: one window for reconstruct (step 03), convert 4.4 to 4.13 (step 06) and compare (step 04).
rem Nothing is sent to a HomeServer. "Gira-Recovery.bat --self-test" runs the offline tests of the window.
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
