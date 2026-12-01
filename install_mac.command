#!/bin/bash
# Lalitha for Mac - one-click installer (double-click this file)
cd "$(dirname "$0")"
APP="$(pwd)"
echo ""
echo "  =========================================="
echo "     LALITHA - offline assistant (Mac setup)"
echo "  =========================================="
echo ""

# 1) Python 3.11 (with a modern Tk for the widget)
PY=""
for c in /Library/Frameworks/Python.framework/Versions/3.11/bin/python3.11 /opt/homebrew/bin/python3.11 /usr/local/bin/python3.11; do
  [ -x "$c" ] && PY="$c" && break
done
if [ -z "$PY" ]; then
  echo "[1/6] Installing Python 3.11 (free, from python.org). Your Mac password may be asked..."
  curl -L -o /tmp/python311.pkg https://www.python.org/ftp/python/3.11.9/python-3.11.9-macos11.pkg
  sudo installer -pkg /tmp/python311.pkg -target / || { echo "Python install failed"; read -p "Press Enter"; exit 1; }
  PY=/Library/Frameworks/Python.framework/Versions/3.11/bin/python3.11
fi
echo "[1/6] Python OK: $PY"

# 2) Ollama
if ! command -v ollama >/dev/null 2>&1 && [ ! -d /Applications/Ollama.app ]; then
  echo "[2/6] Installing Ollama (free)..."
  curl -L -o /tmp/Ollama.zip https://ollama.com/download/Ollama-darwin.zip
  unzip -oq /tmp/Ollama.zip -d /Applications
fi
open -a Ollama
sleep 5
OLLAMA=$(command -v ollama || echo /Applications/Ollama.app/Contents/Resources/ollama)
echo "[2/6] Ollama OK"

# 3) AI models sized for this Mac's memory
MEM_GB=$(( $(sysctl -n hw.memsize) / 1073741824 ))
if [ "$MEM_GB" -ge 16 ]; then MODEL="gemma3:12b"; WHISPER="small.en"; else MODEL="gemma3:4b"; WHISPER="base.en"; fi
echo "[3/6] This Mac has ${MEM_GB} GB memory -> using $MODEL"
"$OLLAMA" pull "$MODEL"
"$OLLAMA" pull nomic-embed-text

# 4) Lalitha's parts
echo "[4/6] Installing Lalitha parts (5-10 minutes)..."
[ -x .venv/bin/python ] || "$PY" -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt pyobjc ocrmac piper-tts "mcp<2" || { echo "Install failed - send a screenshot to Claude"; read -p "Press Enter"; exit 1; }
.venv/bin/python -m pip install "mediapipe==0.10.14" || echo "Gestures skipped"
.venv/bin/python -m pip install resemblyzer || echo "Voice ID skipped"
.venv/bin/python -m pip install fastembed || echo "Photo search skipped"

# Mac settings
.venv/bin/python - <<PYCFG
import json, pathlib
p = pathlib.Path("config.json")
c = json.loads(p.read_text()) if p.exists() else {}
c.update({"chat_model": "$MODEL", "vision_model": "$MODEL", "whisper_model": "$WHISPER", "voice": "Serena"})
p.write_text(json.dumps(c, indent=2))
PYCFG

# 5) wake word + speech models
echo "[5/6] Downloading wake word and speech models..."
.venv/bin/python setup_models.py || { echo "Model download failed - check internet and run again"; read -p "Press Enter"; exit 1; }

# 6) start at login + Desktop launcher
echo "[6/6] Adding Lalitha to login items and Desktop..."
PLIST="$HOME/Library/LaunchAgents/com.lalitha.assistant.plist"
mkdir -p "$HOME/Library/LaunchAgents"
cat > "$PLIST" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>Label</key><string>com.lalitha.assistant</string>
<key>ProgramArguments</key><array><string>$APP/.venv/bin/python</string><string>$APP/jarvis.py</string></array>
<key>WorkingDirectory</key><string>$APP</string>
<key>RunAtLoad</key><true/>
<key>ProcessType</key><string>Interactive</string>
</dict></plist>
PL
cat > "$HOME/Desktop/Lalitha.command" <<LC
#!/bin/bash
cd "$APP" && .venv/bin/python jarvis.py
LC
chmod +x "$HOME/Desktop/Lalitha.command"
launchctl unload "$PLIST" 2>/dev/null; launchctl load "$PLIST"

echo ""
echo "  Done! Lalitha is starting. The Mac will ask for permissions - please click Allow / OK for:"
echo "  Microphone, Screen Recording, Accessibility (for voice control) and Camera (face/gestures)."
echo "  Details: MAC_SETUP.txt"
read -p "Press Enter to close"
