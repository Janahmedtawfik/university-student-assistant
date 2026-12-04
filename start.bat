@echo off
rem Double-click to start the University Student Assistant.
cd /d "%~dp0"
python --version >nul 2>nul || (echo Install Python 3.11 or newer from python.org, then try again. & pause & exit /b 1)
python scripts\setup_offline.py --check >nul 2>nul || python scripts\setup_offline.py
if errorlevel 1 (pause & exit /b 1)
python app.py --open
pause
