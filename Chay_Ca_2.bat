@echo off
title JARVIS - Launcher
cd /d "D:\JARVIS_AI"
start "JARVIS - Chrome" cmd /k ""D:\JARVIS_AI\venv\Scripts\python.exe" "D:\JARVIS_AI\main.py" --browser chrome"
start "JARVIS - CocCoc" cmd /k ""D:\JARVIS_AI\venv\Scripts\python.exe" "D:\JARVIS_AI\main.py" --browser coccoc"
