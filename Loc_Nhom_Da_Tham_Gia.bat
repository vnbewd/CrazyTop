@echo off
chcp 65001 >nul
set "WORK_DIR=%~dp0"
if "%WORK_DIR:~-1%"=="\" set "WORK_DIR=%WORK_DIR:~0,-1%"
cd /d "%WORK_DIR%"

set "PY_EXE=python"
if exist "%WORK_DIR%\venv\Scripts\python.exe" set "PY_EXE=%WORK_DIR%\venv\Scripts\python.exe"
if exist "%WORK_DIR%\..\..\venv\Scripts\python.exe" set "PY_EXE=%WORK_DIR%\..\..\venv\Scripts\python.exe"

echo === QUET ^& LOC NHOM CHUNG CUA 2 TRINH DUYET ===
echo 1. Quet nhom da tham gia tren Chrome
echo 2. Quet nhom da tham gia tren Coc Coc
echo 3. Quet SONG SONG 2 trinh duyet (Chrome + Coc Coc) roi loc GIAO NHAU theo tu khoa
echo 4. Chi loc GIAO NHAU theo tu khoa (so ca TEN NHOM + LINK, giu duoc ca link ID so)
echo 5. Lay TOAN BO nhom CHUNG giua Chrome va Coc Coc (KHONG loc tu khoa, giu het ca link so)
set /p choice="Chon (1/2/3/4/5): "

if "%choice%"=="1" goto opt1
if "%choice%"=="2" goto opt2
if "%choice%"=="3" goto opt3
if "%choice%"=="4" goto opt4
if "%choice%"=="5" goto opt5
goto end

:opt1
"%PY_EXE%" -u "%WORK_DIR%\modules\find_joined_groups.py" --browser chrome
goto end

:opt2
"%PY_EXE%" -u "%WORK_DIR%\modules\find_joined_groups.py" --browser coccoc
goto end

:opt3
set "kw="
set /p kw="Nhap tu khoa can tim (vi du: bds an duong): "
echo Dang mo SONG SONG Chrome va Coc Coc de quet...
powershell -NoProfile -Command "$p1 = Start-Process -FilePath '%PY_EXE%' -ArgumentList '-u', '"%WORK_DIR%\modules\find_joined_groups.py"', '--browser', 'chrome' -PassThru; $p2 = Start-Process -FilePath '%PY_EXE%' -ArgumentList '-u', '"%WORK_DIR%\modules\find_joined_groups.py"', '--browser', 'coccoc' -PassThru; Wait-Process -Id $p1.Id, $p2.Id"
"%PY_EXE%" -u "%WORK_DIR%\modules\merge_groups.py" --both-browsers --keywords "%kw%"
goto end

:opt4
set "kw="
set /p kw="Nhap tu khoa can tim (vi du: bds an duong): "
"%PY_EXE%" -u "%WORK_DIR%\modules\merge_groups.py" --both-browsers --keywords "%kw%"
goto end

:opt5
"%PY_EXE%" -u "%WORK_DIR%\modules\merge_groups.py" --both-browsers --all-common
goto end

:end
pause
