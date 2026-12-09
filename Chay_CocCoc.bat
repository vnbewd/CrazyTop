@echo off
set "WORK_DIR=%~dp0"
if "%WORK_DIR:~-1%"=="\" set "WORK_DIR=%WORK_DIR:~0,-1%"
cd /d "%WORK_DIR%"

set "PY_EXE=python"
if exist "%WORK_DIR%\venv\Scripts\python.exe" set "PY_EXE=%WORK_DIR%\venv\Scripts\python.exe"
if exist "%WORK_DIR%\..\..\venv\Scripts\python.exe" set "PY_EXE=%WORK_DIR%\..\..\venv\Scripts\python.exe"

echo [CrazyTop] Dang chay dang bai tren Coc Coc (nua man hinh phai)...
"%PY_EXE%" -u "%WORK_DIR%\modules\fb_poster.py" --browser coccoc --split half-right
pause
