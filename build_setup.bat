@echo off
setlocal
cd /d "%~dp0"
title Build Zycraft Installer
if not exist "dist\Zycraft.exe" (
 echo Build dist\Zycraft.exe first using build_exe.bat
 pause
 exit /b 1
)
if not exist "_installer_stage" mkdir "_installer_stage"
copy /y "dist\Zycraft.exe" "_installer_stage\Zycraft.exe" >nul
python -m pip install --upgrade pyinstaller
if errorlevel 1 goto failed
python -m PyInstaller --noconfirm --clean --onefile --windowed --name ZycraftSetup --icon "zycraft.ico" --add-data "_installer_stage\Zycraft.exe;." --add-data "zycraft.ico;." --add-data "zycraft_logo.png;." SetupWizard.py
if errorlevel 1 goto failed
echo.
echo Installer created: dist\ZycraftSetup.exe
pause
exit /b 0
:failed
echo Installer build failed.
pause
exit /b 1
