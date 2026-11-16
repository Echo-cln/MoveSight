@echo off
setlocal
set "MOVESIGHT_PYTHON=%~dp0.venv\Scripts\python.exe"
if exist "%MOVESIGHT_PYTHON%" goto launch
set "MOVESIGHT_PYTHON=%~dp0..\tools\python-3.13.17\python.exe"
if exist "%MOVESIGHT_PYTHON%" goto launch
set "MOVESIGHT_PYTHON=py"
set "MOVESIGHT_VERSION=-3.13"
:launch
"%MOVESIGHT_PYTHON%" %MOVESIGHT_VERSION% "%~dp0scripts\run-web.py"
if errorlevel 1 pause
endlocal
