@echo off
rem Shared Windows entry for Start-TraceWeave.cmd and SelfCheck.cmd.
rem The package NEVER initializes Visual Studio, rewrites PATH or selects a
rem compiler/generator. It reuses the caller's already-initialized toolchain
rem environment (for example the clang20 + Ninja developer terminal).
setlocal EnableExtensions
set "TW_PILOT_ROOT=%~dp0.."
set "TW_PILOT_MODE=%~1"
set "TW_PILOT_RC=1"
set "TW_PILOT_PYTHON="
chcp 65001 >nul 2>nul
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"

if defined TRACEWEAVE_PYTHON if exist "%TRACEWEAVE_PYTHON%" set "TW_PILOT_PYTHON=%TRACEWEAVE_PYTHON%"
if not defined TW_PILOT_PYTHON (
  for /f "delims=" %%P in ('py -3 -c "import sys; print(sys.executable)" 2^>nul') do if not defined TW_PILOT_PYTHON set "TW_PILOT_PYTHON=%%P"
)
if not defined TW_PILOT_PYTHON (
  for /f "delims=" %%P in ('where python 2^>nul') do (
    if not defined TW_PILOT_PYTHON (
      "%%~P" -c "import sys; raise SystemExit(0 if sys.version_info >= (3,10) else 1)" >nul 2>nul
      if not errorlevel 1 set "TW_PILOT_PYTHON=%%~P"
    )
  )
)
if not defined TW_PILOT_PYTHON goto :no_python
"%TW_PILOT_PYTHON%" -c "import sys; raise SystemExit(0 if sys.version_info >= (3,10) else 1)" >nul 2>nul
if errorlevel 1 goto :old_python

if /i "%TW_PILOT_MODE%"=="check" goto :run_check
"%TW_PILOT_PYTHON%" -X utf8 -u "%TW_PILOT_ROOT%\tools\pilot_launcher.py"
set "TW_PILOT_RC=%ERRORLEVEL%"
goto :finish

:run_check
"%TW_PILOT_PYTHON%" -X utf8 -u "%TW_PILOT_ROOT%\tools\pilot_selfcheck.py"
set "TW_PILOT_RC=%ERRORLEVEL%"
goto :finish

:no_python
echo.
echo [ERROR] Python 3.10 or newer was not found.
echo Install 64-bit Python and make "py -3 --version" or "python --version" work.
echo Or set TRACEWEAVE_PYTHON to the full path of python.exe before running this script.
echo.
set "TW_PILOT_RC=2"
goto :finish

:old_python
echo.
echo [ERROR] The selected Python is older than 3.10.
echo Selected interpreter: %TW_PILOT_PYTHON%
echo.
set "TW_PILOT_RC=2"
goto :finish

:finish
if not defined TRACEWEAVE_NO_PAUSE pause
exit /b %TW_PILOT_RC%
