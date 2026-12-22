@echo off
rem Double-click entry: start the local trial service and open its console.
call "%~dp0tools\pilot_env.cmd" start
exit /b %ERRORLEVEL%
