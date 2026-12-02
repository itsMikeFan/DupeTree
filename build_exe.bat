@echo off
rem Builds DupeTree.exe from main.pyw. Put this file next to main.pyw and double-click it.
cd /d "%~dp0"
echo.
echo === Building DupeTree.exe ===
echo.

if not exist "main.pyw" (
  echo main.pyw was not found in this folder. Run this script from the DupeTree folder.
  pause
  exit /b 1
)

where py >nul 2>nul
if errorlevel 1 (
  echo Python is not installed. Installing it now with winget...
  winget install -e --id Python.Python.3.13 --scope user --accept-package-agreements --accept-source-agreements
  set "PATH=%LOCALAPPDATA%\Programs\Python\Launcher;%PATH%"
)

where py >nul 2>nul
if errorlevel 1 (
  echo.
  echo Python could not be found. Close this window and run the script again,
  echo or install Python from python.org and then run the script again.
  pause
  exit /b 1
)

echo Installing PySide6 and PyInstaller...
py -m pip install --upgrade --quiet -r requirements.txt pyinstaller
if errorlevel 1 (
  echo Installing the packages failed.
  pause
  exit /b 1
)

echo Building the exe (takes a minute or two)...
py -m PyInstaller --noconfirm --onefile --windowed --uac-admin --name DupeTree ^
  --icon assets\dupetree.ico ^
  --add-data "dupetree\themes;themes" ^
  --exclude-module PySide6.QtWebEngineCore --exclude-module PySide6.QtWebEngineWidgets ^
  --exclude-module PySide6.Qt3DCore --exclude-module PySide6.QtQuick --exclude-module PySide6.QtQml ^
  --exclude-module PySide6.QtMultimedia --exclude-module PySide6.QtPdf ^
  main.pyw
if errorlevel 1 (
  echo The build failed. Send me the text above.
  pause
  exit /b 1
)

copy /y "dist\DupeTree.exe" "DupeTree.exe" >nul
rmdir /s /q build dist >nul 2>nul
del /q DupeTree.spec >nul 2>nul

echo.
echo Done! DupeTree.exe is in this folder.
pause
