@echo off
set "WORK_DIR=%~dp0"
if "%WORK_DIR:~-1%"=="\" set "WORK_DIR=%WORK_DIR:~0,-1%"
cd /d "%WORK_DIR%"

set "PY_EXE=python"
if exist "%WORK_DIR%\venv\Scripts\python.exe" set "PY_EXE=%WORK_DIR%\venv\Scripts\python.exe"
if exist "%WORK_DIR%\..\..\venv\Scripts\python.exe" set "PY_EXE=%WORK_DIR%\..\..\venv\Scripts\python.exe"

echo === DANG NHAP FACEBOOK LAN DAU (LUU PROFILE) ===
echo 1. Dang nhap tren Chrome
echo 2. Dang nhap tren Coc Coc
set /p choice="Chon trinh duyet (1/2): "
if "%choice%"=="1" "%PY_EXE%" -u "%WORK_DIR%\modules\fb_poster.py" --browser chrome --login
if "%choice%"=="2" "%PY_EXE%" -u "%WORK_DIR%\modules\fb_poster.py" --browser coccoc --login
pause
