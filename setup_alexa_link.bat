@echo off
title Lalitha - secure link for Alexa (Tailscale Funnel)
where tailscale >nul 2>nul
if errorlevel 1 (
  echo Tailscale is not installed. Opening the download page...
  echo Install it, sign in with Google, then run this file again.
  start https://tailscale.com/download/windows
  pause
  exit /b 1
)
echo Turning on the secure link for Alexa (only Lalitha's Alexa door, port 8766, is shared) ...
echo If a web link appears below, open it, click Enable, then run this file again.
echo.
tailscale funnel --bg 8766
echo.
tailscale funnel status
echo.
echo Copy the https://....ts.net address above and add  /alexa  at the end.
echo Example:  https://desktop-abc.tail1234.ts.net/alexa
echo Paste it as the Endpoint in the Alexa developer console (see ECHO_SHOW_SETUP.txt).
pause
