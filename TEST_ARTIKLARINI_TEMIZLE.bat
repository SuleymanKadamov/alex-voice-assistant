@echo off
chcp 65001 >nul
REM Sadece agent_projects icindeki eski test artiklarini siler:
REM   repair_syntax_*, unittest_*, repair_debug_*
REM Baska hicbir klasore dokunmaz.
cd /d "%~dp0agent_projects" || (echo agent_projects klasoru bulunamadi. & pause & exit /b 1)

set COUNT=0
echo Silinecek test klasorleri:
for /d %%D in (repair_syntax_* unittest_* repair_debug_*) do (
    echo    %%D
    set /a COUNT+=1
)
if %COUNT%==0 (
    echo    ^(yok^) - zaten temiz.
    pause
    exit /b 0
)
echo.
echo Toplam: %COUNT% klasor. coding_agent_e2e, TopMan_* ve keyboard SILINMEZ.
set /p OK=Bunlari silmek istiyor musun? (E/H): 
if /i not "%OK%"=="E" (
    echo Iptal edildi, hicbir sey silinmedi.
    pause
    exit /b 0
)
for /d %%D in (repair_syntax_* unittest_* repair_debug_*) do rd /s /q "%%D"
echo Bitti, test artiklari silindi.
pause
