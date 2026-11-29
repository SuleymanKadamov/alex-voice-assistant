@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ALEX - Telegram hesabi baglama (bir kerelik giris)
echo.
if exist ".venv312\Scripts\python.exe" (
    ".venv312\Scripts\python.exe" "scripts\telegram_hesap_kur.py"
) else if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" "scripts\telegram_hesap_kur.py"
) else (
    python "scripts\telegram_hesap_kur.py"
)
echo.
pause
