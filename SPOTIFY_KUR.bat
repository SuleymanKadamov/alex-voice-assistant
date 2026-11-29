@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ALEX - Spotify gercek calma kurulumu
echo.
if exist ".venv312\Scripts\python.exe" (
    ".venv312\Scripts\python.exe" "scripts\spotify_kur.py"
) else if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" "scripts\spotify_kur.py"
) else (
    python "scripts\spotify_kur.py"
)
echo.
pause
