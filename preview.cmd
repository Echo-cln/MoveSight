@echo off
setlocal
set "PREVIEW_PYTHON=%~dp0.venv\Scripts\python.exe"
if exist "%PREVIEW_PYTHON%" goto launch
set "PREVIEW_PYTHON=%~dp0..\tools\python-3.13.17\python.exe"
if exist "%PREVIEW_PYTHON%" goto launch
set "PREVIEW_PYTHON=py"
set "PREVIEW_VERSION=-3.13"
:launch
if "%~1"=="" (
  "%PREVIEW_PYTHON%" %PREVIEW_VERSION% "%~dp0scripts\preview.py"
) else (
  "%PREVIEW_PYTHON%" %PREVIEW_VERSION% "%~dp0scripts\preview.py" --video "%~1"
)
if errorlevel 1 pause
endlocal
