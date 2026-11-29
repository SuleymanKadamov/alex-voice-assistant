@echo off
chcp 65001 >nul
cd /d "%~dp0"
if exist ".venv312\Scripts\python.exe" (
    ".venv312\Scripts\python.exe" scripts\telegram_bot_kur.py
) else (
    python scripts\telegram_bot_kur.py
)
pause
