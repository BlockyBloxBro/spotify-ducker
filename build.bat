@echo off
rem Builds dist\SpotifyDucker.exe. Double-click this file on Windows.
cd /d "%~dp0"

where py >nul 2>nul
if errorlevel 1 (
  echo Python isn't installed yet.
  echo Install Python 3.12 from https://www.python.org/downloads/ ^(tick "Add python.exe to PATH"^), then run this again.
  pause
  exit /b 1
)

echo [1/3] Setting up a private Python environment in .venv ...
if not exist .venv py -3.12 -m venv .venv || py -3 -m venv .venv
call .venv\Scripts\activate.bat

echo [2/3] Installing libraries ...
python -m pip install --upgrade pip >nul
pip install -r requirements-build.txt || goto :fail

echo [3/3] Building the .exe ...
pyinstaller --noconfirm --clean --onefile --windowed ^
  --name SpotifyDucker --icon assets\app.ico ^
  --collect-all winrt --collect-data customtkinter --hidden-import pycaw.api.audiopolicy ^
  run.pyw || goto :fail

echo.
echo Done! Your app is at: %cd%\dist\SpotifyDucker.exe
echo Move it anywhere you like, then double-click it. It appears by the clock.
pause
exit /b 0

:fail
echo.
echo Something went wrong. Copy the messages above and send them to Claude.
pause
exit /b 1
