"""Downloads the small offline models Jarvis needs (wake word + speech) and makes the icon."""
import json
import sys
import time
from pathlib import Path

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP))
import jarvis  # noqa: E402

print("1/3  Downloading the 'Hey Jarvis' wake word model ...", flush=True)
path = jarvis.ensure_wakeword_files(verbose=True)
from openwakeword.model import Model  # noqa: E402
Model(wakeword_models=[str(path)], inference_framework="onnx")
print("     OK", flush=True)

cfg = jarvis.load_config()  # writes config.json if missing
whisper_name = cfg.get("whisper_model", "base.en")
print(f"2/3  Downloading the speech recognition model ({whisper_name}) ...", flush=True)
from faster_whisper import WhisperModel  # noqa: E402
for attempt in range(1, 6):
    try:
        WhisperModel(whisper_name, device="cpu", compute_type="int8")
        break
    except Exception as e:
        print(f"     try {attempt} failed: {e}", flush=True)
        if attempt == 5:
            raise
        time.sleep(5 * attempt)
print("     OK", flush=True)

print("3/3  Making the Lalitha icon ...", flush=True)
img = jarvis.make_icon(size=256)
img.save(APP / "lalitha.ico", sizes=[(256, 256), (64, 64), (48, 48), (32, 32), (16, 16)])
img.save(APP / "lalitha.png")
print("     OK", flush=True)

print("Extra: Telugu voice (optional) ...", flush=True)
try:
    import requests  # noqa: E402
    vdir = APP / "voices"
    vdir.mkdir(exist_ok=True)
    if not list(vdir.glob("te_IN-*.onnx")):
        base = "https://huggingface.co/rhasspy/piper-voices/resolve/main/te/te_IN/{s}/medium/te_IN-{s}-medium.onnx"
        for spk in ("padmavathi", "maya", "venkatesh"):
            url = base.format(s=spk)
            r = requests.get(url, timeout=(20, 300))
            if r.status_code == 200 and len(r.content) > 1_000_000:
                (vdir / f"te_IN-{spk}-medium.onnx").write_bytes(r.content)
                j = requests.get(url + ".json", timeout=60)
                (vdir / f"te_IN-{spk}-medium.onnx.json").write_bytes(j.content)
                print("     Telugu voice:", spk, flush=True)
                break
        else:
            print("     no Telugu voice found online - skipping", flush=True)
    else:
        print("     already installed", flush=True)
except Exception as e:
    print("     Telugu voice skipped:", e, flush=True)

import sounddevice as sd  # noqa: E402
try:
    dev = sd.query_devices(kind="input")
    print("Microphone found:", dev["name"])
except Exception:
    print("WARNING: no microphone found. Plug one in before using Lalitha.")
