@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PY=python"
if exist ".venv312\Scripts\python.exe" set "PY=%CD%\.venv312\Scripts\python.exe"
set PYTHONIOENCODING=utf-8
set "PYTHONPATH=%CD%;%CD%\tests"
if not exist logs mkdir logs
echo ALEX testleri calisiyor, lutfen bekle (1-2 dakika)...
REM Onceki surumun yanlislikla tests\ icinde actigi test klasorunu temizle
if exist "tests\agent_projects" rd /s /q "tests\agent_projects"
REM Sadece guvenli testler: Telegram acan / Chrome tercihini silen testler calistirilmaz.
(
  echo ===== %date% %time% =====
  echo ----- BIRIM TESTLERI -----
  "%PY%" -m unittest -v test_json_parsing test_patch_apply test_repair_loop test_coding_agent test_known_folders test_reliability_paths test_p0_slice1 2>&1
  echo ----- CANLI ARASTIRMA TESTI -----
  "%PY%" scripts\test_research_live.py 2>&1
) > logs\alex_test_output.txt 2>&1
type logs\alex_test_output.txt
echo.
echo Bitti. Sonuclar logs\alex_test_output.txt dosyasina kaydedildi.
pause
