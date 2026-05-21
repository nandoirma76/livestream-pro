@echo off
setlocal
title LiveStream Pro
color 0B

if not exist ".venv\Scripts\activate.bat" (
    echo.
    echo   .venv not found. Run setup.bat first.
    echo.
    pause
    exit /b 1
)

call ".venv\Scripts\activate.bat"

python main.py
set EXITCODE=%errorlevel%

if not %EXITCODE%==0 (
    echo.
    echo   LiveStream Pro exited with code %EXITCODE%.
    echo   See logs\ for details.
    echo.
    pause
)
endlocal
exit /b %EXITCODE%
