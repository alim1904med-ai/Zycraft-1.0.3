@echo off
setlocal
cd /d "%~dp0"
title Zycraft EXE Builder
echo ==========================================
echo          ZYCRAFT - EXE BUILDER
echo ==========================================
echo.
set "PYTHON_CMD="
where py.exe >nul 2>nul
if not errorlevel 1 set "PYTHON_CMD=py"
if not defined PYTHON_CMD (
    where python.exe >nul 2>nul
    if not errorlevel 1 set "PYTHON_CMD=python"
)
if not defined PYTHON_CMD (
    echo ERROR: Python was not found. Install Python and enable Add Python to PATH.
    pause
    exit /b 1
)
echo [1/3] Installing build dependencies...
%PYTHON_CMD% -m pip install --upgrade pyinstaller minecraft-launcher-lib pillow certifi requests
if errorlevel 1 goto failed
echo.
echo [2/3] Building Zycraft.exe...
%PYTHON_CMD% -m PyInstaller --noconfirm --clean --onefile --windowed --name Zycraft --icon "zycraft.ico" --add-data "hero.webp;." --add-data "zycraft_logo.png;." --collect-all minecraft_launcher_lib --collect-all certifi --collect-all requests Zycraft.py
if errorlevel 1 goto failed
echo.
echo [3/3] BUILD COMPLETE
echo EXE: %CD%\dist\Zycraft.exe
echo.
pause
exit /b 0
:failed
echo.
echo BUILD FAILED. Check error messages above.
pause
exit /b 1
