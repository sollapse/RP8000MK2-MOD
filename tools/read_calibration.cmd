@echo off
where python >nul 2>nul || (echo Python 3 is needed: https://www.python.org/downloads/ & pause & exit /b 1)
python -B "%~dp0read_calibration.py" %*
echo.
pause
