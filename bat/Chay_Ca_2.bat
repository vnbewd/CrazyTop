@echo off
title JARVIS - Ca 2 trinh duyet Poster
cd /d "%~dp0"
"%~dp0venv\Scripts\python.exe" "%~dp0modules\fb_poster.py" --browser both
pause
