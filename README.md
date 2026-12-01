# Lalitha — offline voice assistant (free)

A private, mostly-offline "Jarvis"-style assistant for Windows and macOS, built on Ollama.
Voice ("Hey Jarvis"), an Iron Man–style widget, business tools (customers, events, quotations),
screen control, file sharing, Echo Show / Alexa, a phone app, and more.

## Install
- **Windows:** run `install.bat`
- **macOS:** right-click `install_mac.command` → Open
Needs [Ollama](https://ollama.com) (the installer sets it up). Everything is free.

## Update
In the app, say or type **“update yourself”** — it pulls the latest from this repo and restarts.
First time, set the source once: **“set update repo to `<your-username>/lalitha`”**.
**“undo the update”** rolls back.

## What stays private (never in this repo)
Your data (customers, chats, memory, prices), settings (`config.json`), the AI models and voices.
These live only on your computer — see `.gitignore`. There are **no passwords or API keys** in the code;
keys are stored in your system's secure keychain.

## Guides
See the `*.txt` files: CONTROL_EVERYTHING, AWAY_FROM_PC, FILE_SHARING, ECHO_SHOW_SETUP,
PHONE_EXTRAS, SMART_HOME_SETUP, MAC_SETUP, UPDATING.
