@echo off
rem SSY TraceWeave release - optional local static server for the flagship Studio (Windows).
rem You can also simply double-click studio\dist\index.html; no server is required.
setlocal
set "ROOT=%~dp0.."
set "STUDIO=%ROOT%\studio\dist"
if not defined PORT set "PORT=4319"

if not exist "%STUDIO%\index.html" (
  echo ERROR: "%STUDIO%\index.html" was not found. Unzip the whole archive first.
  pause
  exit /b 1
)

set "PY=python"
where py >nul 2>nul
if not errorlevel 1 set "PY=py -3"

echo SSY TraceWeave Studio ^(local static files only, no network backend^)
echo   directory : %STUDIO%
echo   URL       : http://127.0.0.1:%PORT%/
echo   stop      : Ctrl+C
echo.
echo Open the URL above in your browser. If Python is missing, double-click studio\dist\index.html instead.
echo.
%PY% -m http.server %PORT% --bind 127.0.0.1 --directory "%STUDIO%"
if errorlevel 1 (
  echo.
  echo Python static server could not start ^(or was stopped^).
  echo You can still open the file directly in your browser: "%STUDIO%\index.html"
  pause
)
endlocal
