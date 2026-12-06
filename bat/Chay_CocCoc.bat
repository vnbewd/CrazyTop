@echo off
title JARVIS - Coc Coc Poster
cd /d "%~dp0"
"%~dp0venv\Scripts\python.exe" "%~dp0modules\fb_poster.py" --browser coccoc
pause
