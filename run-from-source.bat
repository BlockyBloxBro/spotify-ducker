@echo off
rem Runs the app straight from the Python files (no .exe needed). Handy for trying changes.
cd /d "%~dp0"
if not exist .venv py -3.12 -m venv .venv || py -3 -m venv .venv
call .venv\Scripts\activate.bat
pip install -q -r requirements.txt
start "" pythonw run.pyw
