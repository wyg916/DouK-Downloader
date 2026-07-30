@echo off
setlocal

cd /d "%~dp0"
set "PYTHONIOENCODING=utf-8"
set "ENTRY_SCRIPT=gui_main.py"

if exist "venv\Scripts\python.exe" (
    set "PYTHON_CMD=%cd%\venv\Scripts\python.exe"
) else (
    set "PYTHON_CMD=python"
)

echo Current directory: %cd%
echo Starting DouK-Downloader GUI...
"%PYTHON_CMD%" "%ENTRY_SCRIPT%"
set "EXIT_CODE=%ERRORLEVEL%"

echo.
if not "%EXIT_CODE%"=="0" (
    echo Program exited with code %EXIT_CODE%.
)
echo Program finished, press any key to close...
pause >nul
exit /b %EXIT_CODE%
