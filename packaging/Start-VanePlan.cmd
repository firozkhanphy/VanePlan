@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "QT_PLUGIN_PATH=%CD%\runtime\Lib\site-packages\PySide6\plugins"
set "QT_QPA_PLATFORM_PLUGIN_PATH=%QT_PLUGIN_PATH%\platforms"
set "PATH=%CD%\runtime;%CD%\runtime\Lib\site-packages\PySide6;%CD%\runtime\Lib\site-packages\shiboken6;%PATH%"
if not exist "runtime\python.exe" goto failed
"runtime\python.exe" -B "app\bench_desktop.py" %*
if not errorlevel 1 exit /b 0
:failed
echo VanePlan could not start. Extract the complete ZIP to a short writable path.
if /i not "%~1"=="--smoke-test" pause
exit /b 1
