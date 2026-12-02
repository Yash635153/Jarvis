@echo off
REM build.bat — one-click local Windows build for JARVIS v5.
REM Run this from the jarvis-installer-v5 folder on Windows.
REM It is idempotent: re-running it reuses the venv and rebuilds.
REM Steps: check Python 3.14 -> venv -> pip install -> Vosk model
REM -> PyInstaller (jarvis.spec) -> Inno Setup (setup.iss).
REM Output: Output\Setup-JARVIS-5.0.0.exe
REM NOTE: this script does NOT build a Windows .exe on Linux/macOS.
REM It must run on Windows (or via the GitHub Actions workflow).

setlocal
cd /d "%~dp0"
echo ================================================
echo  JARVIS v5 — Windows build
echo ================================================

REM --- 1. Python ---
where py >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Python launcher 'py' was not found.
  echo Install Python 3.14 from https://www.python.org/downloads/
  echo and tick "Add python.exe to PATH", then run build.bat again.
  pause
  exit /b 1
)
py -3.14 --version >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Python 3.14 was not found. Install Python 3.14 first.
  pause
  exit /b 1
)
echo [1/6] Python 3.14 found.

REM --- 2. Source check ---
if not exist "..\jarvis-v5\jarvis_gui.py" (
  echo [ERROR] Cannot find ..\jarvis-v5\jarvis_gui.py
  echo The jarvis-v5 folder must sit next to jarvis-installer-v5.
  pause
  exit /b 1
)
echo [2/6] Source found in ..\jarvis-v5.

REM --- 3. Virtual environment + dependencies ---
if not exist "venv\Scripts\python.exe" (
  echo [3/6] Creating venv...
  py -3.14 -m venv venv
  if errorlevel 1 (
    echo [ERROR] Could not create the venv.
    pause
    exit /b 1
  )
) else (
  echo [3/6] venv already exists, reusing it.
)
venv\Scripts\python.exe -m pip install --upgrade pip
venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 (
  echo [ERROR] pip install failed. Check your internet and try again.
  pause
  exit /b 1
)
echo [3/6] Dependencies installed.

REM --- 4. Vosk wake-word model (~40 MB) ---
if not exist "..\jarvis-v5\vosk-model-small-en-us-0.15\am\final.mdl" (
  echo [4/6] Downloading Vosk model vosk-model-small-en-us-0.15...
  powershell -NoProfile -NonInteractive -Command "Invoke-WebRequest -Uri 'https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip' -OutFile 'vosk-model.zip'"
  if errorlevel 1 (
    echo [ERROR] Vosk model download failed. Check your internet.
    pause
    exit /b 1
  )
  powershell -NoProfile -NonInteractive -Command "Expand-Archive -Path 'vosk-model.zip' -DestinationPath '..\jarvis-v5' -Force"
  del vosk-model.zip
) else (
  echo [4/6] Vosk model already present.
)

REM --- 5. PyInstaller build ---
echo [5/6] Building JARVIS with PyInstaller (this takes a few minutes)...
venv\Scripts\pyinstaller.exe jarvis.spec --noconfirm
if errorlevel 1 (
  echo [ERROR] PyInstaller build failed.
  pause
  exit /b 1
)
if not exist "dist\JARVIS\JARVIS.exe" (
  echo [ERROR] dist\JARVIS\JARVIS.exe was not created.
  pause
  exit /b 1
)
echo [5/6] JARVIS.exe built.

REM --- 6. Inno Setup installer ---
where iscc >nul 2>nul
if errorlevel 1 (
  echo.
  echo [STOP] Inno Setup is not installed, so the installer cannot be built yet.
  echo The app itself IS built: dist\JARVIS\JARVIS.exe
  echo.
  echo To finish the installer:
  echo   1. Download Inno Setup 6 from https://jrsoftware.org/isdl.php
  echo   2. Install it (tick "Add to PATH" if offered).
  echo   3. Run build.bat again.
  pause
  exit /b 2
)
echo [6/6] Building the installer with Inno Setup...
iscc setup.iss
if errorlevel 1 (
  echo [ERROR] Inno Setup build failed.
  pause
  exit /b 1
)

echo.
echo ================================================
echo  DONE. Installer is at:
echo  %CD%\Output\Setup-JARVIS-5.0.0.exe
echo  Double-click it, then Next, Install, Finish.
echo ================================================
pause
exit /b 0
