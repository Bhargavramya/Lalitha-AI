@echo off
setlocal
cd /d "%~dp0"
title Lalitha installer
echo.
echo  ==========================================
echo     LALITHA - offline voice assistant setup
echo  ==========================================
echo.

where ollama >nul 2>nul
if errorlevel 1 (
  echo Ollama is not installed. Install it from https://ollama.com/download/windows
  echo then run this file again.
  pause
  exit /b 1
)

set "PY="
py -3.11 -V >nul 2>nul && set "PY=py -3.11"
if not defined PY (
  echo [1/5] Installing Python 3.11 ^(free^) ...
  winget install -e --id Python.Python.3.11 --scope user --accept-package-agreements --accept-source-agreements
  py -3.11 -V >nul 2>nul && set "PY=py -3.11"
)
if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" set "PY="%LOCALAPPDATA%\Programs\Python\Python311\python.exe""
if not defined PY (
  echo.
  echo Python was installed but Windows needs a restart to find it.
  echo Please RESTART the PC and double-click install.bat again.
  pause
  exit /b 1
)
echo [1/5] Python OK

if not exist ".venv\Scripts\python.exe" (
  %PY% -m venv .venv
)
echo [2/5] Installing Lalitha parts ^(5-10 minutes^) ...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt pywin32 pygetwindow
if errorlevel 1 (
  echo.
  echo Something failed while installing. Send a screenshot of this window to Claude.
  pause
  exit /b 1
)

echo Optional: hand gestures and voice ID (large downloads, can be skipped) ...
".venv\Scripts\python.exe" -m pip install "mediapipe==0.10.14" || echo Gestures could not be installed - skipping.
".venv\Scripts\python.exe" -m pip install webrtcvad-wheels && ".venv\Scripts\python.exe" -m pip install --no-deps resemblyzer && ".venv\Scripts\python.exe" -m pip install librosa torch scipy || echo Voice ID could not be installed - skipping.

echo Optional: photo search (free offline picture model) ...
".venv\Scripts\python.exe" -m pip install fastembed || echo Photo search could not be installed - skipping.

echo Optional: free Telugu voice ...
".venv\Scripts\python.exe" -m pip install piper-tts || echo Telugu voice could not be installed - skipping.

echo [3/5] Downloading AI models in Ollama ...
ollama pull gemma3:4b
ollama pull nomic-embed-text

echo [4/5] Downloading wake word and speech models ...
".venv\Scripts\python.exe" setup_models.py
if errorlevel 1 (
  echo.
  echo Model download failed. Check the internet and run install.bat again.
  pause
  exit /b 1
)

echo [5/5] Adding Lalitha to Startup and Desktop ...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0make_shortcuts.ps1"

echo Connecting Lalitha to the Claude app (optional) ...
".venv\Scripts\python.exe" -m pip install "mcp<2" || echo Claude connector could not be installed - skipping.
if exist "%APPDATA%\Claude" powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0add_claude_connector.ps1"

echo.
echo  Done! Lalitha is starting. Look for the glowing round button on your screen.
echo  Say "Hey Jarvis" ... wait for the beep ... then speak.
echo.
start "" ".venv\Scripts\pythonw.exe" "%~dp0jarvis.py"
pause
