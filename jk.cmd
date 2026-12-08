@echo off
setlocal
set "ROOT=%~dp0"
if "%JK_VENV%"=="" set "JK_VENV=%ROOT%.venv"
if "%1"=="install" (
  python -c "import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)" || (echo Python 3.12 or newer is required, from python.org & exit /b 3)
  python -m venv --clear "%JK_VENV%" || exit /b 3
  "%JK_VENV%\Scripts\python.exe" -m pip install --quiet -r "%ROOT%requirements.txt" || exit /b 3
  echo installed into %JK_VENV%
  exit /b 0
)
set "PY=%JK_VENV%\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
set "PYTHONPATH=%ROOT%;%PYTHONPATH%"
"%PY%" -m jobkit %*
