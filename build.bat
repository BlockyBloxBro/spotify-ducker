@echo off
rem Builds the app into dist\SpotifyDucker\. Double-click this file on Windows.
cd /d "%~dp0"

where py >nul 2>nul
if errorlevel 1 (
  echo Python isn't installed yet.
  echo Install Python 3.12 from https://www.python.org/downloads/ ^(tick "Add python.exe to PATH"^), then run this again.
  pause
  exit /b 1
)

echo [1/3] Setting up a private Python environment in .venv ...
if not exist .venv\Scripts\python.exe (
  py -3.12 -m venv .venv || py -3 -m venv .venv
)
rem Never fall back to your main Python: stop if the private environment isn't there.
if not exist .venv\Scripts\python.exe goto :fail
set "VPY=%cd%\.venv\Scripts\python.exe"

echo [2/3] Installing libraries ...
rem Exact versions, each checked against its SHA-256 (see locks\ and tools\update-locks.sh).
"%VPY%" -m pip install -q --require-hashes --no-deps -r locks\pip.txt || goto :fail
"%VPY%" -m pip install --require-hashes --no-deps --only-binary :all: -r locks\build-windows.txt || goto :fail

echo [3/3] Building the .exe ...
"%VPY%" -m PyInstaller --noconfirm --clean --onedir --windowed ^
  --name SpotifyDucker --icon assets\app.ico ^
  --collect-all winrt --collect-data customtkinter --hidden-import pycaw.api.audiopolicy ^
  run.pyw || goto :fail

echo.
echo Done! Your app is in: %cd%\dist\SpotifyDucker\
echo Move that whole folder anywhere you like, then double-click SpotifyDucker.exe inside it.
pause
exit /b 0

:fail
echo.
echo Something went wrong. Copy the messages above and send them to Claude.
pause
exit /b 1
