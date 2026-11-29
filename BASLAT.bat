@echo off
chcp 65001 >nul
cd /d "%~dp0"

REM Sanal ortam: once .venv312 (Python 3.12, pyaudio burada kurulu), sonra .venv, sonra venv, en son sistem Python'u
if exist ".venv312\Scripts\pythonw.exe" (
    start "" ".venv312\Scripts\pythonw.exe" main.py
) else if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" main.py
) else if exist "venv\Scripts\pythonw.exe" (
    start "" "venv\Scripts\pythonw.exe" main.py
) else (
    start "" pythonw main.py
)
