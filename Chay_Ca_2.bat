@echo off
set "WORK_DIR=%~dp0"
if "%WORK_DIR:~-1%"=="\" set "WORK_DIR=%WORK_DIR:~0,-1%"
cd /d "%WORK_DIR%"

set "PY_EXE=python"
if exist "%WORK_DIR%\venv\Scripts\python.exe" set "PY_EXE=%WORK_DIR%\venv\Scripts\python.exe"
if exist "%WORK_DIR%\..\..\venv\Scripts\python.exe" set "PY_EXE=%WORK_DIR%\..\..\venv\Scripts\python.exe"

echo [CrazyTop] Dang khoi chay song song Chrome (trai) va Coc Coc (phai) chia doi man hinh...

set "RUN_CH=%TEMP%\crazytop_run_chrome.bat"
set "RUN_CC=%TEMP%\crazytop_run_coccoc.bat"

> "%RUN_CH%" (
  echo @echo off
  echo cd /d "%WORK_DIR%"
  echo "%PY_EXE%" -u "%WORK_DIR%\modules\fb_poster.py" --browser chrome --split half-left
  echo pause
)

> "%RUN_CC%" (
  echo @echo off
  echo cd /d "%WORK_DIR%"
  echo "%PY_EXE%" -u "%WORK_DIR%\modules\fb_poster.py" --browser coccoc --split half-right
  echo pause
)

start "CrazyTop - Chrome" cmd /c "%RUN_CH%"
start "CrazyTop - CocCoc" cmd /c "%RUN_CC%"
