@echo off
rem Double-click entry: verify this extracted package with the bundled sample.
call "%~dp0tools\pilot_env.cmd" check
exit /b %ERRORLEVEL%
