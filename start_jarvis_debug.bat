@echo off
cd /d "%~dp0"
title Jarvis (debug window - shows what Jarvis hears)
echo Close the tray Jarvis first (right-click icon - Quit Jarvis), then use this window to see live logs.
".venv\Scripts\python.exe" jarvis.py
pause
