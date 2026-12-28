@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if exist ".venv\Scripts\python.exe" goto dependencies
echo Creating a project-local Python environment for VanePlan...
where py >nul 2>nul
if errorlevel 1 goto pythonpath
py -3 -m venv .venv
if not errorlevel 1 goto dependencies
:pythonpath
python -m venv .venv
if errorlevel 1 goto failed
:dependencies
".venv\Scripts\python.exe" -c "import PySide6.QtWidgets, numpy, scipy.stats, bench_desktop" >nul 2>nul
if not errorlevel 1 goto run
echo Installing the desktop dependencies from the Python package index...
".venv\Scripts\python.exe" -m pip install ".[desktop]"
if errorlevel 1 goto failed
:run
".venv\Scripts\python.exe" bench_desktop.py %*
if errorlevel 1 goto failed
exit /b 0
:failed
echo Could not launch VanePlan. Check for 64-bit Python 3.12 and internet on first run.
if /i not "%~1"=="--smoke-test" pause
exit /b 1
