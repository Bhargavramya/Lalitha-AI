"""
Platform layer: the same Lalitha code runs on Windows and macOS.
Everything that differs between the two (sounds, opening files, keys, volume, lock, apps) lives here.
"""
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

IS_WIN = sys.platform.startswith("win")
IS_MAC = sys.platform == "darwin"
HOME = Path.home()
MOD = "command" if IS_MAC else "ctrl"   # main shortcut key


def _run(cmd, **kw):
    kw.setdefault("stdout", subprocess.DEVNULL)
    kw.setdefault("stderr", subprocess.DEVNULL)
    if IS_WIN:
        kw.setdefault("creationflags", 0x08000000)
    return subprocess.run(cmd, **kw)


def osa(script):
    """Run AppleScript (macOS)."""
    return subprocess.run(["osascript", "-e", script], capture_output=True, text=True)


# ------------------------------------------------------------------ open files / apps / links
def open_path(target):
    if IS_WIN:
        os.startfile(target)
    elif IS_MAC:
        t = str(target)
        if t.endswith(".app") or "/" in t or ":" in t:
            subprocess.Popen(["open", t])
        else:
            subprocess.Popen(["open", "-a", t])
    else:
        subprocess.Popen(["xdg-open", str(target)])


def show_in_folder(path):
    if IS_WIN:
        subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
    elif IS_MAC:
        subprocess.Popen(["open", "-R", str(path)])


def app_index():
    """name(lower) -> launch target for installed apps."""
    out = {}
    if IS_WIN:
        roots = [Path(os.environ.get("PROGRAMDATA", "C:/ProgramData")) / "Microsoft/Windows/Start Menu/Programs",
                 Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs",
                 HOME / "Desktop", Path(os.environ.get("PUBLIC", "C:/Users/Public")) / "Desktop"]
        for r in roots:
            if r.exists():
                for p in r.rglob("*.lnk"):
                    n = p.stem.lower()
                    if "uninstall" not in n and "readme" not in n:
                        out.setdefault(n, str(p))
    elif IS_MAC:
        for r in (Path("/Applications"), Path("/System/Applications"), Path("/System/Applications/Utilities"),
                  HOME / "Applications"):
            if r.exists():
                for p in r.glob("*.app"):
                    out.setdefault(p.stem.lower(), str(p))
                for p in r.glob("*/*.app"):
                    out.setdefault(p.stem.lower(), str(p))
    return out


def default_apps():
    if IS_MAC:
        return {"chrome": "Google Chrome", "google chrome": "Google Chrome", "safari": "Safari",
                "excel": "Microsoft Excel", "word": "Microsoft Word", "powerpoint": "Microsoft PowerPoint",
                "notes": "Notes", "calculator": "Calculator", "finder": "Finder", "files": "Finder",
                "settings": "System Settings", "whatsapp": "WhatsApp", "camera": "Photo Booth",
                "photos": "Photos", "music": "Music", "mail": "Mail", "calendar": "Calendar",
                "terminal": "Terminal", "activity monitor": "Activity Monitor", "facetime": "FaceTime"}
    return {"chrome": "chrome", "google chrome": "chrome", "edge": "msedge", "excel": "excel", "word": "winword",
            "powerpoint": "powerpnt", "notepad": "notepad", "calculator": "calc", "paint": "mspaint",
            "file explorer": "explorer", "explorer": "explorer", "files": "explorer", "settings": "ms-settings:",
            "whatsapp": "whatsapp:", "camera": "microsoft.windows.camera:", "task manager": "taskmgr",
            "control panel": "control", "this pc": "shell:MyComputerFolder", "my computer": "shell:MyComputerFolder",
            "computer": "shell:MyComputerFolder", "recycle bin": "shell:RecycleBinFolder"}


def search_roots():
    roots = []
    for sub in ("Desktop", "Documents", "Downloads", "Pictures", "Videos", "Movies"):
        for base in (HOME, HOME / "OneDrive"):
            p = base / sub
            if p.exists():
                roots.append(str(p))
    if IS_WIN:
        for letter in "DEFGHIJKLMNOPQRSTUVWXYZ":
            p = f"{letter}:\\"
            try:
                if os.path.isdir(p):
                    roots.append(p)
            except Exception:
                pass
    elif IS_MAC:
        v = Path("/Volumes")
        if v.exists():
            for d in v.iterdir():
                if d.is_dir() and not d.name.startswith("Macintosh"):
                    roots.append(str(d))
        gd = HOME / "Library" / "CloudStorage"
        if gd.exists():
            roots += [str(p) for p in gd.iterdir() if p.is_dir()]
    return roots


# ------------------------------------------------------------------ sounds
def beep(kind="wake"):
    def _b():
        try:
            if IS_WIN:
                import winsound
                seq = {"wake": [(880, 80), (1320, 90)], "cancel": [(520, 70), (360, 110)],
                       "reminder": [(988, 120), (1319, 160)] * 2, "error": [(300, 220)],
                       "warn": [(700, 90), (700, 90)]}.get(kind, [(880, 80)])
                for f, d in seq:
                    winsound.Beep(f, d)
            elif IS_MAC:
                snd = {"wake": "Tink", "cancel": "Pop", "reminder": "Glass", "error": "Basso",
                       "warn": "Funk"}.get(kind, "Tink")
                _run(["afplay", f"/System/Library/Sounds/{snd}.aiff"])
        except Exception:
            pass
    threading.Thread(target=_b, daemon=True).start()


def play_wav(path, stop_event):
    """Play a wav file; return early if stop_event is set."""
    if IS_WIN:
        import wave
        import winsound
        winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC)
        try:
            with wave.open(str(path), "rb") as wf:
                dur = wf.getnframes() / float(wf.getframerate())
        except Exception:
            dur = 3.0
        end = time.time() + dur + 0.2
        while time.time() < end:
            if stop_event.is_set():
                winsound.PlaySound(None, winsound.SND_PURGE)
                return
            time.sleep(0.05)
    else:
        p = subprocess.Popen(["afplay" if IS_MAC else "aplay", str(path)],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        while p.poll() is None:
            if stop_event.is_set():
                p.kill()
                return
            time.sleep(0.05)


def say_system(text, stop_event, voice=None, rate=None):
    """Built-in voice: macOS 'say' (Windows uses SAPI inside jarvis.Speaker)."""
    if not IS_MAC:
        return False
    cmd = ["say"]
    if voice:
        cmd += ["-v", voice]
    if rate:
        cmd += ["-r", str(rate)]
    p = subprocess.Popen(cmd + [text], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    while p.poll() is None:
        if stop_event.is_set():
            p.kill()
            break
        time.sleep(0.05)
    return True


# ------------------------------------------------------------------ media, volume, power
def media(action, times=1):
    """action: volume_up, volume_down, mute, play_pause, next, prev"""
    if IS_WIN:
        import ctypes
        vk = {"volume_up": 0xAF, "volume_down": 0xAE, "mute": 0xAD, "play_pause": 0xB3, "next": 0xB0,
              "prev": 0xB1}[action]
        for _ in range(times):
            ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
            ctypes.windll.user32.keybd_event(vk, 0, 2, 0)
            time.sleep(0.01)
    elif IS_MAC:
        if action in ("volume_up", "volume_down"):
            step = 6 * times * (1 if action == "volume_up" else -1)
            osa(f"set volume output volume ((output volume of (get volume settings)) + {step})")
        elif action == "mute":
            osa("set volume output muted (not (output muted of (get volume settings)))")
        else:
            cmd = {"play_pause": "playpause", "next": "next track", "prev": "previous track"}[action]
            for app in ("Music", "Spotify"):
                r = osa(f'if application "{app}" is running then tell application "{app}" to {cmd}')
                if r.returncode == 0:
                    pass


def set_volume(level):
    if IS_MAC:
        osa(f"set volume output volume {int(level)}")
    else:
        media("volume_down", 50)
        media("volume_up", round(level / 2))


def lock_screen():
    if IS_WIN:
        import ctypes
        ctypes.windll.user32.LockWorkStation()
    elif IS_MAC:
        osa('tell application "System Events" to keystroke "q" using {control down, command down}')


def shutdown(seconds):
    if IS_WIN:
        _run(["shutdown", "/s", "/t", str(int(seconds))])
    elif IS_MAC:
        def later():
            time.sleep(seconds)
            osa('tell application "System Events" to shut down')
        t = threading.Thread(target=later, daemon=True)
        t.start()
        shutdown.timer = t


def cancel_shutdown():
    if IS_WIN:
        _run(["shutdown", "/a"])
    else:
        shutdown.timer = None  # the waiting thread is daemon; app restart also cancels


def system_drive():
    return (os.environ.get("SystemDrive", "C:") + "\\") if IS_WIN else "/"


def light_mode():
    try:
        if IS_WIN:
            import winreg
            k = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                               r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize")
            return winreg.QueryValueEx(k, "AppsUseLightTheme")[0] == 1
        if IS_MAC:
            r = subprocess.run(["defaults", "read", "-g", "AppleInterfaceStyle"], capture_output=True, text=True)
            return "Dark" not in r.stdout
    except Exception:
        pass
    return False


def alert_beep():
    beep("warn")


# ------------------------------------------------------------------ one copy only
_lock_handle = None


def single_instance(name="LalithaAssistant"):
    global _lock_handle
    if IS_WIN:
        try:
            import win32api
            import win32event
            import winerror
            _lock_handle = win32event.CreateMutex(None, False, "Global\\JarvisAssistantBhargav")
            return win32api.GetLastError() != winerror.ERROR_ALREADY_EXISTS
        except ImportError:
            return True
    import fcntl
    lock = Path.home() / f".{name}.lock"
    _lock_handle = open(lock, "w")
    try:
        fcntl.flock(_lock_handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


# ------------------------------------------------------------------ keyboard & mouse (voice control)
def _pg():
    import pyautogui
    pyautogui.FAILSAFE = True
    pyautogui.PAUSE = 0.05
    return pyautogui


KEY_NAMES = {"enter": "enter", "return": "enter", "tab": "tab", "escape": "esc", "esc": "esc", "space": "space",
             "backspace": "backspace", "delete": "delete", "up": "up", "down": "down", "left": "left",
             "right": "right", "home": "home", "end": "end", "page up": "pageup", "page down": "pagedown"}

SHORTCUTS = {
    "copy": [MOD, "c"], "paste": [MOD, "v"], "cut": [MOD, "x"], "undo": [MOD, "z"], "redo": [MOD, "shift", "z"]
    if IS_MAC else [MOD, "y"], "select all": [MOD, "a"], "save": [MOD, "s"], "find": [MOD, "f"],
    "new tab": [MOD, "t"], "close tab": [MOD, "w"], "reopen tab": [MOD, "shift", "t"], "refresh": [MOD, "r"],
    "reload": [MOD, "r"], "print": [MOD, "p"], "new window": [MOD, "n"], "zoom in": [MOD, "="],
    "zoom out": [MOD, "-"], "next tab": ["ctrl", "tab"], "previous tab": ["ctrl", "shift", "tab"],
    "go back": ["command", "["] if IS_MAC else ["alt", "left"], "go forward": ["command", "]"] if IS_MAC else
    ["alt", "right"], "close window": ["command", "w"] if IS_MAC else ["alt", "f4"],
    "close app": ["command", "q"] if IS_MAC else ["alt", "f4"],
    "switch window": ["command", "tab"] if IS_MAC else ["alt", "tab"],
    "minimize": ["command", "m"] if IS_MAC else ["win", "down"],
    "maximize": ["ctrl", "command", "f"] if IS_MAC else ["win", "up"],
    "full screen": ["ctrl", "command", "f"] if IS_MAC else ["f11"],
    "show desktop": ["f11"] if IS_MAC else ["win", "d"],
    "screenshot": ["command", "shift", "4"] if IS_MAC else ["win", "shift", "s"],
    "spotlight": ["command", "space"] if IS_MAC else ["win"],
}


def hotkey(keys):
    _pg().hotkey(*keys)


def press(key, times=1):
    pg = _pg()
    for _ in range(times):
        pg.press(key)


def scroll(direction, amount=5):
    pg = _pg()
    clicks = amount * (3 if IS_MAC else 120) // (1 if IS_MAC else 1)
    if direction in ("up", "down"):
        pg.scroll(clicks if direction == "up" else -clicks)
    else:
        pg.hscroll(clicks if direction == "right" else -clicks)


def type_text(text):
    """Type any text (also Telugu/₹) by pasting it."""
    import pyperclip
    old = None
    try:
        old = pyperclip.paste()
    except Exception:
        pass
    pyperclip.copy(text)
    time.sleep(0.05)
    hotkey([MOD, "v"])
    time.sleep(0.15)
    if old is not None:
        threading.Timer(1.0, lambda: pyperclip.copy(old)).start()


def click_at(x, y, double=False, right=False):
    pg = _pg()
    pg.moveTo(x, y, duration=0.15)
    if right:
        pg.rightClick()
    elif double:
        pg.doubleClick()
    else:
        pg.click()


def screen_scale():
    """Screenshot pixels per screen point (2 on Retina Macs)."""
    try:
        import mss
        pg = _pg()
        with mss.mss() as s:
            mon = s.monitors[1]
        w, _ = pg.size()
        return max(1.0, mon["width"] / float(w)) if mon["width"] >= w else 1.0
    except Exception:
        return 1.0


def switch_to_app(name):
    """Bring an app/window to the front by (part of) its name."""
    if IS_MAC:
        r = osa(f'tell application "System Events" to set p to name of every application process whose '
                f'background only is false')
        names = [n.strip() for n in r.stdout.split(",") if n.strip()]
        import difflib
        low = {n.lower(): n for n in names}
        k = next((n for n in low if name.lower() in n), None) or \
            (difflib.get_close_matches(name.lower(), list(low), 1, 0.6) or [None])[0]
        if k:
            osa(f'tell application "{low[k]}" to activate')
            return low[k]
        return None
    try:
        import pygetwindow as gw
        wins = [w for w in gw.getAllWindows() if w.title and name.lower() in w.title.lower()]
        if wins:
            w = wins[0]
            if w.isMinimized:
                w.restore()
            w.activate()
            return w.title
    except Exception:
        pass
    return None


# ------------------------------------------------------------------ OCR (find text on screen)
_ocr = None


def ocr(img):
    """Return [(text, (x, y, w, h)), ...] in image pixels. Apple Vision on Mac, RapidOCR elsewhere."""
    global _ocr
    if IS_MAC:
        try:
            from ocrmac import ocrmac
            W, H = img.size
            res = ocrmac.OCR(img, recognition_level="accurate").recognize()
            out = []
            for text, conf, (x, y, w, h) in res:
                out.append((text, (x * W, (1 - y - h) * H, w * W, h * H)))
            return out
        except Exception:
            pass
    try:
        if _ocr is None:
            from rapidocr_onnxruntime import RapidOCR
            _ocr = RapidOCR()
        import numpy as np
        res, _ = _ocr(np.array(img.convert("RGB")))
        out = []
        for box, text, conf in res or []:
            xs = [p[0] for p in box]
            ys = [p[1] for p in box]
            out.append((text, (min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))))
        return out
    except Exception:
        return []


def find_text_on_screen(target, img):
    import difflib
    words = ocr(img)
    t = target.lower().strip()
    best, bs = None, 0.0
    for text, box in words:
        low = text.lower()
        s = 1.0 if t == low else (0.9 if t in low else difflib.SequenceMatcher(None, t, low).ratio())
        if s > bs:
            best, bs = (text, box), s
    return best if bs >= 0.6 else None
