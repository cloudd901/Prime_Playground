@echo off
setlocal

cd /d "%~dp0"

python --version >nul 2>&1
if errorlevel 1 goto try_py_launcher
goto run_with_python

:try_py_launcher
py -3 --version >nul 2>&1
if errorlevel 1 goto missing_python
goto run_with_py_launcher

:run_with_python
python prime_playground.py
set "exit_code=%errorlevel%"
goto report_result

:run_with_py_launcher
py -3 prime_playground.py
set "exit_code=%errorlevel%"
goto report_result

:missing_python
set "exit_code=1"
echo.
echo Prime Playground could not start. Verify that Python 3.11 or newer is installed and available as "python" or "py -3".

:report_result
if not "%exit_code%"=="0" (
    echo.
    echo Prime Playground exited with code %exit_code%.
)

endlocal & exit /b %exit_code%
