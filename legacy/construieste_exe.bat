@echo off
rem Construieste DupeTree.exe din dupetree.pyw (pune-l in acelasi folder si da dublu-click).
cd /d "%~dp0"
echo.
echo === Construiesc DupeTree.exe ===
echo.

if not exist "dupetree.pyw" (
  echo Nu gasesc dupetree.pyw in acest folder. Pune scriptul langa el.
  pause
  exit /b 1
)

where py >nul 2>nul
if errorlevel 1 (
  echo Python nu este instalat. Il instalez acum cu winget...
  winget install -e --id Python.Python.3.13 --scope user --accept-package-agreements --accept-source-agreements
  set "PATH=%LOCALAPPDATA%\Programs\Python\Launcher;%PATH%"
)

where py >nul 2>nul
if errorlevel 1 (
  echo.
  echo Nu am putut gasi Python. Inchide fereastra si porneste din nou scriptul,
  echo sau instaleaza Python de pe python.org si apoi reporneste scriptul.
  pause
  exit /b 1
)

echo Instalez PyInstaller...
py -m pip install --upgrade --quiet pyinstaller
if errorlevel 1 (
  echo Instalarea PyInstaller a esuat.
  pause
  exit /b 1
)

echo Construiesc exe-ul (dureaza cam un minut)...
py -m PyInstaller --noconfirm --onefile --windowed --uac-admin --name DupeTree dupetree.pyw
if errorlevel 1 (
  echo Construirea a esuat. Trimite-mi textul de mai sus.
  pause
  exit /b 1
)

copy /y "dist\DupeTree.exe" "DupeTree.exe" >nul
rmdir /s /q build dist >nul 2>nul
del /q DupeTree.spec >nul 2>nul

echo.
echo Gata! DupeTree.exe este in acest folder.
pause
