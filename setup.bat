@echo off
setlocal enabledelayedexpansion
title LiveStream Pro - Setup
color 0B

echo.
echo ============================================================
echo   LiveStream Pro - Setup
echo ============================================================
echo.

REM ---------- Python check ----------
echo [1/5] Checking Python ...
where py >nul 2>nul
if %errorlevel%==0 (
    set "PY_LAUNCHER=py -3.12"
    py -3.12 --version >nul 2>nul
    if not !errorlevel!==0 (
        echo   Python 3.12 not registered with the py launcher.
        echo   Trying default python ...
        set "PY_LAUNCHER=python"
    )
) else (
    set "PY_LAUNCHER=python"
)

%PY_LAUNCHER% --version
if %errorlevel% neq 0 (
    echo.
    echo   [ERROR] Python is not installed or not on PATH.
    echo   Install Python 3.12+ from https://www.python.org/downloads/
    echo.
    pause
    exit /b 1
)

REM ---------- Virtual env ----------
echo.
echo [2/5] Creating virtual environment (.venv) ...
if not exist ".venv" (
    %PY_LAUNCHER% -m venv .venv
    if %errorlevel% neq 0 (
        echo   [ERROR] Failed to create venv.
        pause
        exit /b 1
    )
) else (
    echo   .venv already exists, skipping.
)

call ".venv\Scripts\activate.bat"

REM ---------- Pip + requirements ----------
echo.
echo [3/5] Upgrading pip ...
python -m pip install --upgrade pip wheel setuptools >nul

echo.
echo [4/5] Installing requirements ...
python -m pip install -r requirements.txt
if %errorlevel% neq 0 (
    echo   [ERROR] Failed to install requirements.
    pause
    exit /b 1
)

REM ---------- Folders ----------
echo.
echo [5/5] Creating runtime folders ...
for %%D in (logs database config streams temp ffmpeg assets) do (
    if not exist "%%D" mkdir "%%D"
)

REM ---------- FFmpeg auto-download (Windows portable) ----------
if not exist "ffmpeg\bin\ffmpeg.exe" (
    echo.
    echo   FFmpeg not found. Launching in-app installer when you start LiveStream Pro.
    echo   You can also download manually from https://www.gyan.dev/ffmpeg/builds/
)

echo.
echo ============================================================
echo   Setup complete. Run run.bat to start LiveStream Pro.
echo ============================================================
echo.
pause
endlocal
