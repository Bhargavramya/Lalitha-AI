"""
Lalitha (formerly Jarvis) - offline voice assistant for Windows.
Wake word "Hey Jarvis" (openWakeWord) -> speech to text (faster-whisper)
-> commands / Ollama (gemma3:4b) -> spoken reply (Windows voice).
Everything runs on this PC. No internet needed after setup.
"""
import os
import sys
import re
import io
import json
import time
import random
import base64
import difflib
import threading
import queue
import subprocess
import traceback
import datetime as dt
from collections import deque
from pathlib import Path

VERSION = "3.3.0"
APP_DIR = Path(__file__).resolve().parent
DATA_DIR = APP_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)
LOG_FILE = DATA_DIR / "jarvis.log"
CONFIG_FILE = APP_DIR / "config.json"
NOTES_FILE = DATA_DIR / "notes.txt"
HISTORY_FILE = DATA_DIR / "history.txt"
DRAFTS_FILE = DATA_DIR / "whatsapp_drafts.txt"
REMINDERS_FILE = DATA_DIR / "reminders.json"
CUSTOMERS_FILE = DATA_DIR / "customers.json"
EVENTS_FILE = DATA_DIR / "events.json"
PRICE_FILE = DATA_DIR / "price_list.csv"
STATE_FILE = DATA_DIR / "state.json"
LOGO_FILE = APP_DIR / "logo.png"

# pythonw.exe has no console: send stray prints to the log instead of crashing.
HEADLESS = sys.stdout is None or sys.stderr is None
if HEADLESS:
    _logf = open(LOG_FILE, "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stdout or _logf
    sys.stderr = sys.stderr or _logf

import numpy as np  # noqa: E402
import requests     # noqa: E402
sys.path.insert(0, str(APP_DIR))
import features     # noqa: E402
import chats        # noqa: E402
import plat         # noqa: E402
import jarvis_plus  # noqa: E402
import jarvis_more  # noqa: E402
import jarvis_control  # noqa: E402
import memory as memmod  # noqa: E402

_log_lock = threading.Lock()


def log(*parts):
    line = f"{dt.datetime.now():%Y-%m-%d %H:%M:%S}  " + " ".join(str(p) for p in parts)
    with _log_lock:
        try:
            with open(LOG_FILE, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except Exception:
            pass
        if not HEADLESS:
            try:
                print(line, flush=True)
            except Exception:
                pass


def add_history(who, text):
    try:
        with open(HISTORY_FILE, "a", encoding="utf-8") as f:
            f.write(f"[{dt.datetime.now():%d %b %Y %I:%M %p}] {who}: {text}\n")
    except Exception:
        pass


# --------------------------------------------------------------------------- config
HOME = Path.home()
DEFAULT_CONFIG = {
    "assistant_name": "Lalitha",
    "wake_phrase": "Hey Jarvis",
    "wake_model": "",
    "your_name": "Bhargav",
    "about_me": ("I am Bhargav from Visakhapatnam. I run Lalitha Event Decors (event decoration) "
                 "and Lalitha Naturals (organic store with branches in Gajuwaka and Kurmannapalem), "
                 "and I am starting Varnana.in, a gifting business."),
    "ollama_url": "http://127.0.0.1:11434",
    "chat_model": "gemma3:4b",
    "vision_model": "gemma3:4b",
    "embed_model": "nomic-embed-text",
    "keep_model_loaded": "10m",
    "whisper_model": "base.en",
    "wake_threshold": 0.5,
    "mic_device": None,
    "voice": "Zira" if plat.IS_WIN else "Serena",
    "voice_rate": 1,
    "greet_on_start": True,
    "show_widget": True,
    "business_name": "Lalitha Event Decors",
    "business_phone": "8686612186",
    "business_website": "www.lalithaeventdecors.com",
    "business_address": "Visakhapatnam",
    "brand_color": "#8B1D2C",
    "gst_percent": 18,
    "quote_terms": ["50% advance to confirm the booking, balance on the event day.",
                    "Prices valid for 15 days from the quotation date.",
                    "Generator, venue permissions and transport outside the city are extra unless mentioned."],
    "quotations_folder": str(HOME / "Documents" / "Lalitha Quotations"),
    "screenshots_folder": str(HOME / "Pictures" / "Lalitha Screenshots"),
    "morning_briefing_time": "08:30",
    "briefing_news": True,
    "city": "Visakhapatnam",
    "latitude": 17.6868,
    "longitude": 83.2185,
    "file_search_roots": [],
    "phone_access": True,
    "shared_folder": "",
    "online_ai": True,
    "privacy": "smart",
    "gemini_models": ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.8-flash"],
    "gemini_daily_limit": 450,
    "online_brain": "auto",
    "memory_learn": True,
    "voice_engine": "neural",
    "neural_voice": "en_GB-cori",
    "voice_effect": "hud",
    "voice_speed": 1.1,
    "startup_line": "All systems online, {name}.",
    "conversation_mode": True,
    "alerts": True,
    "quiet_hours": [22, 7],
    "evening_alert_hour": 19,
    "voice_id_threshold": 0.72,
    "away_lock_minutes": 2,
    "alexa_relay": True,
    "read_notifications": True,
    "watch_sensitivity": 0.04,
    "memory_use_chats": True,
    "claude_model": "claude-haiku-5-5",
    "claude_monthly_limit_usd": 2.0,
    "backup_folder": "",
    "backup_every_hours": 24,
    "text_size": "normal",
    "listen_seconds_max": 12,
    "silence_seconds": 1.0,
    "docs_folder": str(HOME / "Documents" / "Lalitha Docs"),
    "music_folder": str(HOME / "Music"),
    "apps": plat.default_apps(),
    "folders": {
        "documents": str(HOME / "Documents"), "downloads": str(HOME / "Downloads"),
        "desktop": str(HOME / "Desktop"), "pictures": str(HOME / "Pictures"),
        "music": str(HOME / "Music"), "videos": str(HOME / "Videos"),
        "lalitha docs": str(HOME / "Documents" / "Lalitha Docs"),
        "quotations": str(HOME / "Documents" / "Lalitha Quotations"),
        "screenshots": str(HOME / "Pictures" / "Lalitha Screenshots")
    },
    "websites": {
        "youtube": "https://www.youtube.com", "gmail": "https://mail.google.com",
        "google sheets": "https://sheets.google.com", "google drive": "https://drive.google.com",
        "whatsapp web": "https://web.whatsapp.com", "claude": "https://claude.ai",
        "my website": "https://www.lalithaeventdecors.com"
    },
    "search_folders": [],
    # ---- v3.1
    "address_as": "Boss",
    "multilingual_whisper": "small",
    "business_report_time": "19:30",
    "wishes_time": "09:00",
    "billing_url": "https://www.app.bbhargav.com",
    "emergency_location": "",
    "team_auto_send": True,
    "intruder_lock": True,
    "night_watch_hours": [23, 6],
    "night_watch_sensitivity": 0.03,
    "night_watch_siren": False,
    "push_server": "https://ntfy.sh",
    "suit_up_startup": True,
    "photo_folders": [],
    "call_notes_max_minutes": 90,
    "update_repo": "",
    "update_branch": "main"
}


def load_config():
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    if CONFIG_FILE.exists():
        try:
            user = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            for k, v in user.items():
                if isinstance(v, dict) and isinstance(cfg.get(k), dict):
                    cfg[k].update(v)
                else:
                    cfg[k] = v
        except Exception as e:
            log("config.json has a mistake, using defaults:", e)
    else:
        CONFIG_FILE.write_text(json.dumps(DEFAULT_CONFIG, indent=2), encoding="utf-8")
    return cfg


# --------------------------------------------------------------------------- text helpers
NUM_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20,
    "twenty five": 25, "thirty": 30, "forty": 40, "forty five": 45, "fifty": 50, "sixty": 60,
    "a couple of": 2, "couple of": 2,
}


def normalize(text):
    t = text.lower().strip()
    t = re.sub(r"^\W*((hey|ok|okay|hello)\s+)?(jarvis|lalitha)\W*", "", t)
    t = t.replace("p.m.", "pm").replace("a.m.", "am").replace("p.m", "pm").replace("a.m", "am")
    t = t.replace("o'clock", "").replace("o clock", "")
    t = re.sub(r"\b(\d{1,2})\s*(pm|am)\b", r"\1 \2", t)
    for w in sorted(NUM_WORDS, key=len, reverse=True):
        t = re.sub(rf"\b{w}\b", str(NUM_WORDS[w]), t)
    t = re.sub(r"[^\w\s:.'₹/-]", " ", t)
    t = re.sub(r"\s+", " ", t).strip(" .")
    return t


def has_telugu(text):
    return bool(re.search(r"[\u0C00-\u0C7F]", text or ""))


def strip_think(text):
    return re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()


def clean_for_speech(text):
    t = strip_think(text)
    t = re.sub(r"```.*?```", " ", t, flags=re.S)
    t = re.sub(r"https?://\S+", "a link", t)
    t = t.replace("₹", " rupees ").replace("&", " and ")
    t = re.sub(r"[*#_`>|~]+", " ", t)
    t = re.sub(r"^\s*[-•]\s*", "", t, flags=re.M)
    t = re.sub(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]", "", t)
    return re.sub(r"\s+", " ", t).strip()


# --------------------------------------------------------------------------- time parsing
TIME_PHRASE = re.compile(
    r"(?:\b(?P<tom1>tomorrow)\s+)?"
    r"(?:"
    r"(?:\b(?:at|for|by)\s+)(?P<h>\d{1,2})(?:[:.](?P<m>\d{2}))?\s*(?P<ap>am|pm)?"
    r"|\bin\s+(?P<rel>(?:\d+|a|an|half an)\s*(?:hours?|hrs?|minutes?|mins?|seconds?|secs?)"
    r"(?:\s+(?:and\s+)?\d+\s*(?:minutes?|mins?))?)"
    r")"
    r"(?:\s+(?P<tom2>tomorrow))?\b")


def parse_relative(rel):
    rel = rel.replace("half an hour", "30 minutes").replace("half an", "30")
    total = 0
    for num, unit in re.findall(r"(\d+|an|a)\s*(hours?|hrs?|minutes?|mins?|seconds?|secs?)", rel):
        n = 1 if num in ("a", "an") else int(num)
        if unit.startswith("h"):
            total += n * 3600
        elif unit.startswith("m"):
            total += n * 60
        else:
            total += n
    return total


def parse_time_phrase(text, now=None):
    """Find a time like 'at 5 pm', 'in 10 minutes', 'tomorrow at 9'. Returns (datetime, matched_text)."""
    now = now or dt.datetime.now()
    m = TIME_PHRASE.search(text)
    if not m:
        return None, None
    if m.group("rel"):
        secs = parse_relative(m.group("rel"))
        if secs <= 0:
            return None, None
        return now + dt.timedelta(seconds=secs), m.group(0)
    h = int(m.group("h"))
    mi = int(m.group("m") or 0)
    ap = m.group("ap")
    if h > 23 or mi > 59:
        return None, None
    if ap == "pm" and h < 12:
        h += 12
    elif ap == "am" and h == 12:
        h = 0
    elif not ap and 1 <= h <= 7:
        h += 12  # "at 5" usually means 5 pm
    when = now.replace(hour=h, minute=mi, second=0, microsecond=0)
    if m.group("tom1") or m.group("tom2"):
        when += dt.timedelta(days=1)
    elif when <= now:
        when += dt.timedelta(days=1)
    return when, m.group(0)


def say_when(when, now=None):
    now = now or dt.datetime.now()
    t = when.strftime("%I:%M %p").lstrip("0")
    if when.date() == now.date():
        return f"today at {t}"
    if when.date() == (now + dt.timedelta(days=1)).date():
        return f"tomorrow at {t}"
    return f"{when:%a %d %b} at {t}"


# --------------------------------------------------------------------------- intent detection
def classify(raw):
    """Return (intent, data) for a spoken or typed sentence. Pure function (easy to test)."""
    t = normalize(raw)
    if not t:
        return "empty", {}
    if re.fullmatch(r"(stop|cancel|never ?mind|nothing|shut up|quiet|be quiet|ok stop|okay stop|stop it)", t):
        return "stop", {}
    if re.search(r"\b(stop|pause) listening\b|\bgo to sleep\b", t):
        return "pause", {}
    if re.search(r"\bwhat can you do\b|\bhelp me use you\b|\byour (commands|features)\b", t):
        return "help", {}
    ctl = jarvis_control.classify_control(t, raw)
    if ctl:
        return ctl
    more = jarvis_more.classify_more(t, raw)
    if more:
        return more
    plus = jarvis_plus.classify_plus(t, raw)
    if plus:
        return plus
    m = re.match(r"^(?:please )?(?:remember|keep in mind|memorise|memorize|save in (?:your )?memory)(?: that)?[:,]?\s+(.+)$", t)
    if m and not re.search(r"\bremember (to|me)\b", t[:14]):
        body = re.sub(r"^\W*((hey|ok|okay)\s+)?(jarvis|lalitha)\W*", "", raw.strip(), flags=re.I)
        body = re.sub(r"^(?:please )?(?:remember|keep in mind|memorise|memorize|save in (?:your )?memory)(?: that)?[:,]?\s*",
                      "", body, flags=re.I)
        return "memory_add", {"text": body}
    m = re.match(r"^(?:please )?forget (?:that |about |the fact that )?(.+)$", t)
    if m and not re.search(r"\b(conversation|chat)\b", t):
        return "memory_forget", {"text": m.group(1)}
    if re.fullmatch(r"undo|undo that|bring it back", t):
        return "memory_undo", {}
    if re.search(r"\bwhat do you (remember|know) about me\b|\b(show|open|list) (your |my )?memory\b|\bwhat (do )?you remember\b", t):
        return "memory_list", {}
    m = re.match(r"^(?:open|show|find|go to) (?:the |my |our )?(?:old |previous |last )?(?:chat|conversation)s? (?:about|on|with|named|called|regarding) (.+)$", t)
    if m:
        return "open_chat", {"query": m.group(1)}
    if re.search(r"\b(new conversation|new chat|start over|start a new (chat|conversation)|forget (this|that) conversation|reset chat)\b", t):
        return "reset_chat", {}
    # language
    m = re.search(r"\btelugu mode (on|off)\b|\b(?:reply|answer|talk|speak|respond|switch)(?: to me)?(?: in| to) (telugu|english)\b"
                  r"|\bturn (on|off) telugu( mode)?\b", t)
    if m:
        if m.group(3):
            on = m.group(3) == "on"
        else:
            on = (m.group(1) == "on") if m.group(1) else (m.group(2) == "telugu")
        return "language", {"lang": "te" if on else "en"}
    # morning briefing
    if re.search(r"\bgood morning\b|\bmorning (briefing|brief|update|report|summary)\b|\bbrief me\b|"
                 r"\bdaily (briefing|summary|report)\b|\bwhat('s| is) (on )?(my|the) (plan|day|schedule)\b|\bmy day\b", t):
        return "briefing", {}
    if re.search(r"\bwhat('s| is)? the time\b|\bwhat time is it\b|\btime (is it )?now\b|^time$", t):
        return "time", {}
    if re.search(r"\bwhat('s| is)? (the |today's )?(date|day)\b|\btoday's date\b|\bwhich day is (it|today)\b", t):
        return "date", {}
    # stopwatch / timers / alarms
    if re.search(r"\bstop ?watch\b", t):
        act = "stop" if re.search(r"\b(stop|end|finish|reset)\b(?! ?watch)", t.replace("stopwatch", "").replace("stop watch", "")) \
            else ("status" if re.search(r"\b(how long|time|status|check)\b", t) else "start")
        return "stopwatch", {"action": act}
    if re.search(r"\b(cancel|stop|delete|clear) (the |my |all )?timers?\b", t):
        return "timer_cancel", {}
    if re.search(r"\b(how much|how long).{0,15}\b(left|remaining)\b|\btimer status\b", t):
        return "timer_left", {}
    if re.search(r"\btimer\b", t):
        secs = parse_relative(t.replace("half an hour", "30 minutes"))
        m = re.search(r"\b(\d+)\s*(?:-\s*)?(minute|min|second|sec|hour|hr)s?\b", t)
        if not secs and m:
            secs = parse_relative(f"{m.group(1)} {m.group(2)}")
        label = ""
        lm = re.search(r"\bfor (?!\d)(?!a\b)(?!an\b)(.+)$", t)
        if lm and not re.search(r"\d+\s*(minute|min|second|sec|hour|hr)", lm.group(1)):
            label = lm.group(1).strip()
        return "timer", {"seconds": secs, "label": label}
    if re.search(r"\b(cancel|stop|delete|clear|turn off) (the |my |all )?alarms?\b", t):
        return "alarm_cancel", {}
    if re.search(r"\balarm\b|\bwake me( up)?\b", t):
        tt = t
        if re.search(r"\bwake me\b", t) and not re.search(r"\b(am|pm)\b", t):
            tt = re.sub(r"\b(at|for) (\d{1,2}(?:[:.]\d{2})?)\b", r"\1 \2 am", t)
        when, _ = parse_time_phrase(re.sub(r"\bfor (\d)", r"at \1", tt))
        return "alarm", {"when": when}
    # volume / media
    m = re.search(r"\bset (the )?volume (to|at) (\d{1,3})", t)
    if m:
        return "volume_set", {"level": min(100, int(m.group(3)))}
    if re.search(r"\b(volume up|increase (the )?volume|louder|raise (the )?volume|turn (it |the volume )?up)\b", t):
        return "volume_up", {}
    if re.search(r"\b(volume down|decrease (the )?volume|lower (the )?volume|softer|turn (it |the volume )?down|reduce (the )?volume)\b", t):
        return "volume_down", {}
    if re.search(r"\b(unmute|mute)\b", t) and not re.search(r"\bmute (your|jarvis|lalitha)", t):
        return "volume_mute", {}
    if re.search(r"\b(next song|next track|skip (the )?song)\b", t):
        return "media_next", {}
    if re.search(r"\b(previous song|previous track|last song)\b", t):
        return "media_prev", {}
    if re.search(r"\b(pause|resume|stop) (the )?(music|song|video)\b|\bplay pause\b", t):
        return "media_pause", {}
    if re.search(r"\bplay (some |my )?(music|songs?)\b", t):
        return "music", {}
    # pc power
    if re.search(r"\block (the |my )?(pc|computer|screen|system|laptop)\b", t):
        return "lock", {}
    if re.search(r"\b(cancel|stop|abort) (the )?shut ?down\b", t):
        return "shutdown_cancel", {}
    if re.search(r"\bshut ?down\b|\bturn off (the |my )?(pc|computer|system)\b", t):
        when, _ = parse_time_phrase(t)
        return "shutdown", {"when": when}
    # system / weather / news
    if re.search(r"\b(system|pc|computer|laptop) (status|health|check)\b|\bhow is my (pc|computer|laptop|system)\b|"
                 r"\bbattery\b|\b(ram|memory) (usage|used|free)\b|\bhow much (ram|memory)\b|\b(disk|storage|free) space\b|"
                 r"\bcpu\b|\bam i online\b|\binternet (working|connection|status)\b|\bis (the )?internet\b", t):
        return "system", {}
    if re.search(r"\b(weather|forecast|temperature outside|will it rain|is it raining|rain (today|tomorrow)|how hot)\b", t):
        return "weather", {"when": "tomorrow" if "tomorrow" in t else "today"}
    m = re.search(r"\b(news|headlines)\b(?:\s+(?:about|on|for|regarding)\s+(.+))?", t)
    if m:
        return "news", {"topic": (m.group(2) or "").strip()}
    m = re.match(r"^(?:please )?ask claude[:,]?\s*(.*)$", t)
    if m:
        q = re.sub(r"^\W*((hey|ok|okay)\s+)?(jarvis|lalitha)\W*", "", raw.strip(), flags=re.I)
        q = re.sub(r"^(?:please )?ask claude[:,]?\s*", "", q, flags=re.I)
        return "ask_claude", {"question": q or "Help me with the above."}
    # online / offline AI
    if re.search(r"\b(go|stay|work|be) (fully )?offline\b|\b(online ai|internet ai|gemini) off\b|\bturn off (online ai|gemini)\b", t):
        return "ai_mode", {"mode": "offline"}
    if re.search(r"\b(use|go|turn on) (the )?(online|internet|gemini)( ai)?\b|\b(online ai|gemini) on\b", t):
        return "ai_mode", {"mode": "online"}
    # phone / backup / mail / calendar / agent
    if re.search(r"\b(phone|mobile|iphone) (access|link|app|address|pin)\b|\bconnect (my )?(phone|iphone|mobile)\b", t):
        return "phone_info", {}
    if re.search(r"\b(backup|back up)\b", t) and not re.search(r"\brestore\b", t):
        return "backup", {}
    if re.search(r"\brestore\b.*\bbackup\b|\bbackup\b.*\brestore\b", t):
        return "restore_info", {}
    if re.search(r"\b(check|read|any|new|unread|show) (my )?(new )?(e-?mails?|mails?|gmail|inbox)\b|\bemails?\b.*\b(today|new|unread)\b", t):
        return "email", {}
    if re.search(r"\b(my |the )?(google )?calendar\b|\b(meetings|appointments)\b.*\b(today|tomorrow)\b|\bwhat('s| is) on (my )?schedule\b", t):
        return "calendar", {"when": "tomorrow" if "tomorrow" in t else "today"}
    m = re.match(r"^(?:agent|agent mode|step by step|research|do this step by step|plan and do)[:,]?\s+(.+)$", t)
    if m:
        return "agent", {"task": raw.split(":", 1)[-1].strip() if ":" in raw else m.group(1)}
    # notes and reminders
    if re.search(r"\bopen (my )?notes\b", t):
        return "notes_open", {}
    if re.search(r"\b(read|what are|tell me|show) (me )?(my )?notes\b|\bmy notes\b$", t):
        return "notes_read", {}
    m = re.match(r"^(?:please )?(?:take a note|make a note|note down|note|write down|save a note)(?: that)?[:,]?\s+(.+)$", t)
    if m:
        return "note_add", {"text": m.group(1)}
    if re.search(r"\b(what are|read|tell me|list|any|show) (my |the )?reminders\b|\bmy reminders\b", t):
        return "reminders_list", {}
    if re.search(r"\b(cancel|delete|clear|remove) (all )?(my |the )?reminders?\b", t):
        return "reminders_clear", {}
    if re.search(r"\bremind me\b|\bset (a |an )?reminder\b|\breminder (for|at|in|to)\b", t):
        when, phrase = parse_time_phrase(t)
        task = t
        if phrase:
            task = task.replace(phrase, " ")
        task = re.sub(r"^.*?\b(remind me|set (a |an )?reminder|reminder)\b", "", task)
        task = re.sub(r"^\s*(to|that|about|for)\b", "", task.strip())
        task = re.sub(r"\b(to|that|about|for)\s*$", "", task.strip())
        task = re.sub(r"^\s*(to|that|about)\b", "", task.strip()).strip(" ,.")
        return "reminder_add", {"when": when, "text": task}
    # customers & leads
    if re.search(r"\b(save|add|new|create|note)\s+(a\s+|the\s+)?(new\s+)?(customer|client|lead|enquiry|inquiry|contact)\b", t):
        return "customer_add", {"text": raw.strip()}
    if re.search(r"\b(customers?|clients?|leads?|enquir(y|ies)|inquir(y|ies))\b", t) or \
            re.search(r"\b(phone )?number (of|for) [a-z]+|\bwho (booked|called|enquired)\b|\b[a-z]+'s (phone|number|mobile)\b", t):
        if not re.search(r"\b(quotation|quote|estimate|whats ?app|reply|message)\b", t) and \
                not re.match(r"^(how|why|can|could|should|give|tips|ideas|suggest|write|explain)\b", t):
            return "customer_find", {"query": t}
    # events
    if re.search(r"\b(add|save|new|create|put)\s+(an?\s+)?(event|function|booking|programme|program)\b", t):
        return "event_add", {"text": raw.strip()}
    if re.search(r"\b(upcoming|next|coming|this week'?s?|this month'?s?|my|all)\s+(events|functions|bookings|programmes|programs)\b|"
                 r"\bevents (this|next) (week|month)\b|\bwhat'?s coming up\b|\bwhat('s| is) (on )?this (week|month)\b", t):
        days = 7 if "week" in t else (31 if "month" in t else 60)
        return "events_list", {"days": days}
    if re.search(r"\bhow many days\b|\bdays (left|to go|remaining)\b|\bcountdown\b|\bwhen is (the |my )?[a-z]", t):
        return "event_countdown", {"query": t}
    # quotation & prices
    if re.search(r"\b(make|create|prepare|generate|new|write|give)\s+(me\s+)?(a\s+|an\s+)?(quotation|quote|estimate)\b|"
                 r"^(quotation|quote|estimate)\b", t):
        return "quotation", {"text": raw.strip()}
    m = re.search(r"\b(?:set|update|change|save|make)\s+(?:the\s+)?(?:price|rate)\s+(?:of|for)\s+(.+?)\s+(?:to|as|=|is|at)\s+(?:rs\s*)?([\d.,]+\s*(?:k|thousand|lakhs?)?)", t)
    if m:
        return "price_set", {"item": m.group(1), "rate": m.group(2)}
    m = re.search(r"\b(?:what(?:'s| is)? the |our |my )?(?:price|rate|cost) (?:of|for) (.+?)\??$", t)
    if m and not re.search(r"\b(according|document|docs)\b", t):
        return "price_get", {"item": m.group(1)}
    # screenshots / text grab / clipboard
    if re.search(r"\b(take|capture|save|grab) (a |the )?screen ?shot\b|^screen ?shot$|\bscreenshot (please|now)\b", t):
        return "screenshot", {}
    if re.search(r"\b(grab|copy|extract|get|pull|take|read out|type out) (the |all |out )?(text|words|matter|writing)\b", t) or \
            re.search(r"\btext (from|on|in|of) (the |this |that |my )?(copied )?(screen|image|photo|picture|bill|screenshot|clipboard)\b", t):
        src = "clipboard" if re.search(r"\b(copied|clipboard)\b", t) else "screen"
        return "text_grab", {"source": src}
    if re.search(r"\b(copied|clipboard)\b", t):
        act = "custom"
        lang = ""
        if re.search(r"\b(fix|correct|improve|polish|grammar|spelling|rewrite|better)\b", t):
            act = "fix"
        elif re.search(r"\b(shorten|short|summar\w*|brief)\b", t):
            act = "short"
        elif re.search(r"\btranslat\w*|\bin (telugu|english|hindi)\b|\bto (telugu|english|hindi)\b", t):
            act = "translate"
            lm = re.search(r"\b(telugu|english|hindi)\b", t)
            lang = lm.group(1) if lm else "english"
        elif re.search(r"\b(reply|respond|answer)\b", t):
            act = "reply"
        elif re.search(r"\b(read|speak|say)\b", t):
            act = "read"
        elif re.search(r"\b(explain|mean|meaning|what is)\b", t):
            act = "explain"
        return "clipboard", {"action": act, "lang": lang, "request": raw.strip()}
    # an image file path pasted in the question
    m = re.search(r"([a-zA-Z]:[\\/][^\"<>|*?]+?\.(?:jpe?g|png|webp|bmp|gif))", raw, flags=re.I)
    if m:
        q = raw.replace(m.group(1), " ").strip(" .?,") or "What does this image show? Read any text in it."
        return "image_file", {"path": m.group(1), "question": q}
    # screen
    if re.search(r"\b(my |the |this )?(screen|display|monitor)\b|\bwhat am i looking at\b|\bread this\b|"
                 r"\b(this|the current) (page|window|bill|message|email|sheet|document)\b|\blook at (this|that)\b", t):
        return "screen", {"question": raw.strip()}
    # documents (answers from the Jarvis Docs folder)
    if re.search(r"\b(update|refresh|rebuild|re ?index|reload) (my |the )?(documents?|docs|index)\b", t):
        return "docs_update", {}
    if re.search(r"\b(according to|based on|from|in|ask|search|check|look (up|in|through))\b.{0,15}"
                 r"\b(my |the )?(documents?|docs|price ?lists?|records|jarvis docs|lalitha docs)\b", t):
        return "docs_ask", {"question": raw.strip()}
    # web search
    m = re.match(r"^(?:please )?(?:search|look up|find)(?: on)? (google|youtube|the web|internet|online) (?:for )?(.+)$", t) or \
        re.match(r"^(?:please )?(google|youtube) (?:for )?(.+)$", t)
    if m:
        site = "youtube" if m.group(1) == "youtube" else "google"
        return "web_search", {"site": site, "query": m.group(2)}
    m = re.match(r"^(?:please )?(?:search|look up)(?: for)? (.+?) on (google|youtube)$", t)
    if m:
        return "web_search", {"site": m.group(2), "query": m.group(1)}
    # open a website address directly
    m = re.match(r"^(?:please |can you )?(?:open|go to|visit|launch)\s*(?:in chrome\s*|in browser\s*)?"
                 r"((?:https?://)?(?:[\w-]+\.)+(?:com|in|org|net|co|io|ai|app|dev|me|info|biz|shop|store)(?:[/?#]\S*)?)$",
                 raw.strip().lower())
    if m:
        return "open_url", {"url": m.group(1)}
    # file finder
    m = re.match(r"^(?:please |can you |could you )?(?:find|locate|where is|where's|search for|search|look for)(?: me)?\s+(.+)$", t)
    if m:
        return "file_find", {"query": m.group(1)}
    m = re.match(r"^(?:please |can you |could you )?(?:open|launch|start|run|show)(?: up)? (.+)$", t)
    if m:
        return "open", {"target": m.group(1)}
    # whatsapp drafts
    if re.search(r"\bwhats ?app\b", t) and re.search(r"\b(reply|message|msg|text|write|draft|send|tell)\b", t):
        return "whatsapp", {"request": raw.strip()}
    if re.search(r"\b(reply|message|msg)\b.{0,20}\b(customer|client|vendor|supplier)\b", t):
        return "whatsapp", {"request": raw.strip()}
    if re.search(r"\bcopy (that|it|this|the answer|your answer)\b", t):
        return "copy_last", {}
    if re.search(r"\b(repeat that|say (that|it) again|what did you say)\b", t):
        return "repeat", {}
    # exact maths last (so it never steals other commands)
    if re.search(r"\d", t):
        ans = features.calculate(raw)
        if ans:
            return "calc", {"answer": ans}
    return "chat", {"text": raw.strip()}


# --------------------------------------------------------------------------- Windows helpers
def press_key(action, times=1):
    plat.media(action, times)


VK_MUTE, VK_VOL_DOWN, VK_VOL_UP = "mute", "volume_down", "volume_up"
VK_NEXT, VK_PREV, VK_PLAY_PAUSE = "next", "prev", "play_pause"


def copy_to_clipboard(text):
    try:
        import pyperclip
        pyperclip.copy(text)
        return True
    except Exception as e:
        log("clipboard error", e)
        return False


def open_path(target):
    plat.open_path(target)


def chime(kind="wake"):
    plat.beep(kind)


# --------------------------------------------------------------------------- voice output
class Speaker:
    """Windows built-in voice (SAPI). Queue of sentences, can be interrupted."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.q = queue.Queue()
        self.muted = False
        self._stop = threading.Event()
        self.speaking = False
        self.has_telugu = False
        self.suppress = False      # True while answering a phone request (stay quiet on the PC)
        self.piper = None          # Telugu neural voice
        self.en_voice = None       # English neural voice (e.g. Cori, British female)
        self.en_status = "loading"
        threading.Thread(target=self._load_piper, daemon=True, name="piper").start()
        threading.Thread(target=self._load_english, daemon=True, name="piper-en").start()
        threading.Thread(target=self._run, daemon=True, name="speaker").start()

    def _load_piper(self):
        """Free offline Telugu voice (Piper) if it was downloaded by install.bat."""
        try:
            models = sorted((APP_DIR / "voices").glob("te_IN-*.onnx"))
            if not models:
                return
            from piper import PiperVoice
            self.piper = PiperVoice.load(str(models[0]))
            self.has_telugu = True
            log("Telugu voice ready:", models[0].name)
        except Exception as e:
            log("Telugu voice not available:", e)

    VOICE_URL = "https://huggingface.co/rhasspy/piper-voices/resolve/main/{lang}/{loc}/{spk}/{q}/{loc}-{spk}-{q}.onnx"

    def _load_english(self, name=None):
        """Natural neural English voice (free, offline after one download of ~60 MB)."""
        try:
            if self.cfg.get("voice_engine", "neural") != "neural":
                self.en_status = "off"
                return
            name = name or self.cfg.get("neural_voice", "en_GB-cori")
            vdir = APP_DIR / "voices"
            vdir.mkdir(exist_ok=True)
            found = sorted(vdir.glob(f"{name}-*.onnx"))
            if not found:
                self.en_status = "downloading"
                loc, spk = name.split("-", 1)
                for q in ("medium", "high", "low"):
                    url = self.VOICE_URL.format(lang=loc[:2], loc=loc, spk=spk, q=q)
                    r = requests.get(url, timeout=(20, 600))
                    if r.status_code == 200 and len(r.content) > 1_000_000:
                        target = vdir / f"{name}-{q}.onnx"
                        (vdir / f"{name}-{q}.onnx.json").write_bytes(requests.get(url + ".json", timeout=60).content)
                        target.write_bytes(r.content)
                        found = [target]
                        log("Downloaded voice", target.name)
                        break
            if not found:
                self.en_status = "not found"
                return
            from piper import PiperVoice
            self.en_voice = PiperVoice.load(str(found[0]))
            self.en_status = "ready"
            log("English neural voice ready:", found[0].name)
        except Exception as e:
            self.en_status = f"error: {e}"
            log("Neural voice not available (using Windows voice):", e)

    def set_voice(self, engine=None, effect=None, speed=None, name=None):
        if engine is not None:
            self.cfg["voice_engine"] = engine
        if effect is not None:
            self.cfg["voice_effect"] = effect
        if speed is not None:
            self.cfg["voice_speed"] = speed
        if name is not None or (engine == "neural" and self.en_voice is None):
            self.en_voice = None
            if name:
                self.cfg["neural_voice"] = name
            threading.Thread(target=self._load_english, daemon=True).start()

    def _synth(self, model, text, path):
        import wave
        speed = float(self.cfg.get("voice_speed", 1.0) or 1.0)
        with wave.open(str(path), "wb") as wf:
            if hasattr(model, "synthesize_wav"):
                try:
                    from piper import SynthesisConfig
                    model.synthesize_wav(text, wf, syn_config=SynthesisConfig(length_scale=1.0 / speed))
                except Exception:
                    model.synthesize_wav(text, wf)
            else:
                try:
                    model.synthesize(text, wf, length_scale=1.0 / speed)
                except TypeError:
                    model.synthesize(text, wf)
        if self.cfg.get("voice_effect", "hud") == "hud":
            self._hud(path)

    @staticmethod
    def _hud(path):
        """Light 'suit assistant' sound: telephone-band filter, short slapback echo, gentle shimmer."""
        import wave
        try:
            with wave.open(str(path), "rb") as wf:
                sr, n, ch, sw = wf.getframerate(), wf.getnframes(), wf.getnchannels(), wf.getsampwidth()
                x = np.frombuffer(wf.readframes(n), dtype=np.int16).astype(np.float32) / 32768.0
            if ch != 1 or sw != 2 or not len(x):
                return
            from scipy.signal import butter, sosfilt
            sos = butter(2, [180, 7200], btype="bandpass", fs=sr, output="sos")
            y = sosfilt(sos, x) * 1.25 + x * 0.15
            out = y.copy()
            for ms, g in ((32, 0.22), (71, 0.10)):
                d = int(sr * ms / 1000)
                out[d:] += y[:-d] * g
            t = np.arange(len(out)) / sr
            out *= 1.0 + 0.025 * np.sin(2 * np.pi * 5.5 * t)
            pad = np.zeros(int(sr * 0.09), dtype=np.float32)
            out = np.concatenate([out, pad])
            peak = np.max(np.abs(out)) or 1.0
            out = np.clip(out / peak * 0.92, -1, 1)
            with wave.open(str(path), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(sr)
                wf.writeframes((out * 32767).astype(np.int16).tobytes())
        except Exception as e:
            log("voice effect skipped:", e)

    def _speak_piper(self, text, model=None):
        model = model or self.piper
        path = DATA_DIR / ("tts_te.wav" if model is self.piper else "tts_en.wav")
        self._synth(model, text, path)
        if self._stop.is_set():
            return
        plat.play_wav(path, self._stop)

    def say(self, text, wait=True, force=False):
        text = clean_for_speech(text)
        if not text or ((self.muted or self.suppress) and not force):
            return
        self.q.put(text)
        if wait:
            self.q.join()

    def wait(self):
        self.q.join()

    def stop(self):
        try:
            while True:
                self.q.get_nowait()
                self.q.task_done()
        except queue.Empty:
            pass
        self._stop.set()

    def _run(self):
        voice = main_voice = te_voice = None
        if not plat.IS_WIN:
            return self._run_mac()
        try:
            import pythoncom
            import win32com.client
            pythoncom.CoInitialize()
            voice = win32com.client.Dispatch("SAPI.SpVoice")
            want = (self.cfg.get("voice") or "").lower()
            if want:
                voices = voice.GetVoices()
                for i in range(voices.Count):
                    v = voices.Item(i)
                    if want in v.GetDescription().lower():
                        voice.Voice = v
                        break
            voice.Rate = int(self.cfg.get("voice_rate", 0))
            main_voice = voice.Voice
            voices = voice.GetVoices()
            for i in range(voices.Count):
                v = voices.Item(i)
                if "telugu" in v.GetDescription().lower():
                    te_voice = v
            self.has_telugu = self.has_telugu or te_voice is not None
        except Exception as e:
            log("Voice could not start:", e)
        while True:
            text = self.q.get()
            try:
                if voice is None:
                    continue
                self._stop.clear()
                if has_telugu(text) and self.piper is not None:
                    self.speaking = True
                    self._speak_piper(text)
                    continue
                if self.en_voice is not None and self.cfg.get("voice_engine", "neural") == "neural" \
                        and not has_telugu(text):
                    self.speaking = True
                    try:
                        self._speak_piper(text, self.en_voice)
                        continue
                    except Exception as e:
                        log("neural voice failed, using Windows voice:", e)
                if has_telugu(text):
                    if not te_voice:
                        text = re.sub(r"[\u0C00-\u0C7F]+[\u0C00-\u0C7F\s,.!?-]*", " ", text).strip()
                        if not re.search(r"\w", text):
                            continue
                    else:
                        voice.Voice = te_voice
                self.speaking = True
                voice.Speak(text, 1)  # async
                while not voice.WaitUntilDone(80):
                    if self._stop.is_set():
                        voice.Speak("", 3)  # purge
                        break
            except Exception as e:
                log("Voice error:", e)
            finally:
                self.speaking = False
                try:
                    if voice is not None and te_voice is not None:
                        voice.Voice = main_voice
                except Exception:
                    pass
                self.q.task_done()


def _run_mac(self):
    """Speaker loop on macOS: natural neural voice (Piper) or the built-in 'say'."""
    while True:
        text = self.q.get()
        try:
            self._stop.clear()
            self.speaking = True
            if has_telugu(text) and self.piper is not None:
                self._speak_piper(text)
            elif self.en_voice is not None and self.cfg.get("voice_engine", "neural") == "neural" \
                    and not has_telugu(text):
                self._speak_piper(text, self.en_voice)
            else:
                rate = int(175 * float(self.cfg.get("voice_speed", 1.0) or 1.0))
                plat.say_system(text, self._stop, self.cfg.get("voice") or None, rate)
        except Exception as e:
            log("Voice error:", e)
        finally:
            self.speaking = False
            self.q.task_done()


Speaker._run_mac = _run_mac


class SentenceStreamer:
    """Speak an AI answer sentence by sentence while it is still being written."""

    def __init__(self, speaker, alive):
        self.speaker, self.alive, self.buf = speaker, alive, ""

    def feed(self, piece):
        self.buf += piece
        cut = None
        for m in re.finditer(r"[.!?:](?=\s)|\n", self.buf):
            cut = m.end()
        if cut and cut >= 25:
            chunk, self.buf = self.buf[:cut], self.buf[cut:]
            if self.alive():
                self.speaker.say(chunk, wait=False)

    def flush(self):
        if self.buf.strip() and self.alive():
            self.speaker.say(self.buf, wait=False)
        self.buf = ""


# --------------------------------------------------------------------------- Ollama
class OllamaError(Exception):
    pass


class Ollama:
    def __init__(self, cfg):
        self.cfg = cfg
        self.url = cfg["ollama_url"].rstrip("/")

    def models(self):
        r = requests.get(self.url + "/api/tags", timeout=5)
        r.raise_for_status()
        return [m["name"] for m in r.json().get("models", [])]

    def has_model(self, name, names=None):
        names = names if names is not None else self.models()
        base = name if ":" in name else name + ":latest"
        return any(n == name or n == base for n in names)

    def chat(self, messages, model=None, on_piece=None, temperature=0.6, timeout=600, fmt=None):
        model = model or self.cfg["chat_model"]
        body = {"model": model, "messages": messages, "stream": bool(on_piece),
                "keep_alive": self.cfg.get("keep_model_loaded", "10m"),
                "options": {"temperature": temperature, "num_ctx": 4096}}
        if re.match(r"qwen3(?!-vl)", model):
            body["think"] = False
        if fmt:
            body["format"] = fmt
        r = requests.post(self.url + "/api/chat", json=body, stream=bool(on_piece), timeout=timeout)
        if r.status_code == 404:
            raise OllamaError(f"The model {model} is not downloaded. Run: ollama pull {model}")
        r.raise_for_status()
        if not on_piece:
            return strip_think(r.json()["message"]["content"])
        full = ""
        for line in r.iter_lines():
            if not line:
                continue
            d = json.loads(line)
            if d.get("error"):
                raise OllamaError(d["error"])
            piece = d.get("message", {}).get("content", "")
            if piece:
                full += piece
                on_piece(piece)
            if d.get("done"):
                break
        return strip_think(full)

    def embed(self, texts):
        model = self.cfg["embed_model"]
        out = []
        for i in range(0, len(texts), 16):
            r = requests.post(self.url + "/api/embed",
                              json={"model": model, "input": texts[i:i + 16], "keep_alive": "2m"},
                              timeout=600)
            if r.status_code == 404:
                raise OllamaError(f"The model {model} is not downloaded. Run: ollama pull {model}")
            r.raise_for_status()
            out.extend(r.json()["embeddings"])
        return out


# --------------------------------------------------------------------------- free online AI (Google Gemini)
class Gemini:
    URL = "https://generativelanguage.googleapis.com/v1beta/models/{m}:{op}"

    def __init__(self, models):
        self.models = models

    @staticmethod
    def convert(messages):
        system, contents = [], []
        for m in messages:
            if m["role"] == "system":
                system.append(m["content"])
                continue
            parts = []
            for img in m.get("images", []) or []:
                parts.append({"inline_data": {"mime_type": "image/jpeg", "data": img}})
            if m.get("content"):
                parts.append({"text": m["content"]})
            role = "model" if m["role"] == "assistant" else "user"
            if contents and contents[-1]["role"] == role:
                contents[-1]["parts"].extend(parts)
            else:
                contents.append({"role": role, "parts": parts})
        body = {"contents": contents}
        if system:
            body["systemInstruction"] = {"parts": [{"text": "\n".join(system)}]}
        return body

    def chat(self, key, messages, on_piece=None, temperature=0.6, fmt=None, timeout=60):
        body = self.convert(messages)
        cfg = {"temperature": temperature}
        if fmt == "json":
            cfg["responseMimeType"] = "application/json"
        body["generationConfig"] = cfg
        last = None
        for model in self.models:
            try:
                hdr = {"x-goog-api-key": key, "Content-Type": "application/json"}
                if on_piece:
                    r = requests.post(self.URL.format(m=model, op="streamGenerateContent") + "?alt=sse",
                                      json=body, headers=hdr, stream=True, timeout=timeout)
                    if r.status_code in (404, 400) and model != self.models[-1]:
                        last = OllamaError(f"{model}: {r.status_code}")
                        continue
                    r.raise_for_status()
                    full = ""
                    for line in r.iter_lines(decode_unicode=True):
                        if not line or not line.startswith("data:"):
                            continue
                        d = json.loads(line[5:])
                        for c in d.get("candidates", []):
                            for part in c.get("content", {}).get("parts", []):
                                t = part.get("text", "")
                                if t:
                                    full += t
                                    on_piece(t)
                    return full.strip(), model
                r = requests.post(self.URL.format(m=model, op="generateContent"), json=body, headers=hdr,
                                  timeout=timeout)
                if r.status_code in (404, 400) and model != self.models[-1]:
                    last = OllamaError(f"{model}: {r.status_code}")
                    continue
                r.raise_for_status()
                d = r.json()
                text = "".join(p.get("text", "") for c in d.get("candidates", [])
                               for p in c.get("content", {}).get("parts", []))
                return text.strip(), model
            except requests.HTTPError as e:
                last = e
                if e.response is not None and e.response.status_code == 429:
                    continue  # this model's free quota is used up: try the next one
                raise
        raise last or OllamaError("Gemini not available")


class ClaudeAPI:
    """Paid Anthropic API (pay per question). Used only if you add a key and choose it."""
    URL = "https://api.anthropic.com/v1/messages"
    PRICE_IN, PRICE_OUT = 0.10, 0.50  # USD per million tokens (Claude Haiku 5.5)

    def __init__(self, model):
        self.model = model

    @staticmethod
    def convert(messages):
        system, out = [], []
        for m in messages:
            if m["role"] == "system":
                system.append(m["content"])
                continue
            content = []
            for img in m.get("images", []) or []:
                content.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": img}})
            if m.get("content"):
                content.append({"type": "text", "text": m["content"]})
            role = "assistant" if m["role"] == "assistant" else "user"
            if out and out[-1]["role"] == role:
                out[-1]["content"].extend(content)
            else:
                out.append({"role": role, "content": content})
        if out and out[0]["role"] != "user":
            out.insert(0, {"role": "user", "content": [{"type": "text", "text": "(continuing)"}]})
        return "\n".join(system), out

    def chat(self, key, messages, on_piece=None, temperature=0.6, fmt=None, timeout=90):
        system, msgs = self.convert(messages)
        if fmt == "json":
            system += "\nReply with JSON only."
        body = {"model": self.model, "max_tokens": 1500, "messages": msgs, "temperature": temperature,
                "stream": bool(on_piece)}
        if system:
            body["system"] = system
        hdr = {"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"}
        r = requests.post(self.URL, json=body, headers=hdr, stream=bool(on_piece), timeout=timeout)
        r.raise_for_status()
        usage_in = usage_out = 0
        if not on_piece:
            d = r.json()
            u = d.get("usage", {})
            usage_in, usage_out = u.get("input_tokens", 0), u.get("output_tokens", 0)
            text = "".join(b.get("text", "") for b in d.get("content", []) if b.get("type") == "text")
        else:
            text = ""
            for line in r.iter_lines(decode_unicode=True):
                if not line or not line.startswith("data:"):
                    continue
                d = json.loads(line[5:])
                t = d.get("type")
                if t == "content_block_delta" and d.get("delta", {}).get("type") == "text_delta":
                    piece = d["delta"]["text"]
                    text += piece
                    on_piece(piece)
                elif t == "message_start":
                    usage_in = d.get("message", {}).get("usage", {}).get("input_tokens", 0)
                elif t == "message_delta":
                    usage_out = d.get("usage", {}).get("output_tokens", usage_out)
        cost = usage_in * self.PRICE_IN / 1e6 + usage_out * self.PRICE_OUT / 1e6
        return text.strip(), cost


PRIVATE_WORDS = re.compile(r"(₹|\brs\.?\b|\brupees?\b|\bamount\b|\bprice\b|\brate\b|\bcost\b|\bbudget\b|\bsalary\b|"
                           r"\bpayment\b|\bpaid\b|\bbalance\b|\bgst\b|\bbank\b|\baccount\b|\bupi\b|\binvoice\b|"
                           r"\bquotation\b|\bquote\b|\bcustomer\b|\bclient\b|\badvance\b|\bprofit\b|\bloan\b|"
                           r"\bpassword\b|\baadhaar\b|\bpan\b)", re.I)


# --------------------------------------------------------------------------- documents
DOC_EXTS = {".txt", ".md", ".csv", ".xlsx", ".xlsm", ".pdf", ".docx"}


def extract_text(p: Path):
    s = p.suffix.lower()
    try:
        if s in (".txt", ".md", ".csv"):
            return p.read_text(encoding="utf-8", errors="ignore")
        if s in (".xlsx", ".xlsm"):
            import openpyxl
            wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
            lines = []
            for ws in wb.worksheets:
                lines.append(f"[Sheet: {ws.title}]")
                for row in ws.iter_rows(values_only=True):
                    vals = [str(v).strip() for v in row if v is not None and str(v).strip()]
                    if vals:
                        lines.append(" | ".join(vals))
            wb.close()
            return "\n".join(lines)
        if s == ".pdf":
            from pypdf import PdfReader
            return "\n".join((pg.extract_text() or "") for pg in PdfReader(str(p)).pages)
        if s == ".docx":
            import docx
            d = docx.Document(str(p))
            lines = [para.text for para in d.paragraphs if para.text.strip()]
            for tb in d.tables:
                for row in tb.rows:
                    lines.append(" | ".join(c.text.strip() for c in row.cells))
            return "\n".join(lines)
    except Exception as e:
        log("Could not read", p, e)
    return ""


def chunk_text(name, text, size=900):
    chunks, cur = [], ""
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        while len(line) > size:
            chunks.append(line[:size])
            line = line[size - 100:]
        if len(cur) + len(line) > size and cur:
            chunks.append(cur)
            cur = cur[-150:] + "\n"
        cur += line + "\n"
    if cur.strip():
        chunks.append(cur)
    return [f"From file '{name}':\n{c}" for c in chunks]


class DocIndex:
    def __init__(self, cfg, ollama):
        self.folder = Path(os.path.expanduser(cfg["docs_folder"]))
        self.folder.mkdir(parents=True, exist_ok=True)
        self.ollama = ollama
        self.meta_path = DATA_DIR / "doc_index.json"
        self.vec_path = DATA_DIR / "doc_vectors.npy"
        self.lock = threading.Lock()
        self.files, self.chunks, self.vectors = {}, [], None
        try:
            meta = json.loads(self.meta_path.read_text(encoding="utf-8"))
            self.files, self.chunks = meta["files"], meta["chunks"]
            self.vectors = np.load(self.vec_path)
        except Exception:
            pass

    def scan(self):
        out = {}
        for p in self.folder.rglob("*"):
            if p.is_file() and p.suffix.lower() in DOC_EXTS and not p.name.startswith("~$"):
                out[str(p)] = round(p.stat().st_mtime, 1)
        return out

    def needs_update(self):
        return self.scan() != self.files

    def rebuild(self):
        with self.lock:
            files = self.scan()
            chunks = []
            for path in files:
                p = Path(path)
                text = extract_text(p)[:300000]
                for c in chunk_text(p.name, text):
                    chunks.append({"file": p.name, "text": c})
            vectors = None
            if chunks:
                v = np.array(self.ollama.embed([c["text"] for c in chunks]), dtype=np.float32)
                v /= (np.linalg.norm(v, axis=1, keepdims=True) + 1e-9)
                vectors = v
                np.save(self.vec_path, vectors)
            self.files, self.chunks, self.vectors = files, chunks, vectors
            self.meta_path.write_text(json.dumps({"files": files, "chunks": chunks}), encoding="utf-8")
            log(f"Document index: {len(files)} files, {len(chunks)} pieces")
            return len(files), len(chunks)

    def search(self, question, k=4):
        if self.vectors is None or not self.chunks:
            return []
        q = np.array(self.ollama.embed([question])[0], dtype=np.float32)
        q /= (np.linalg.norm(q) + 1e-9)
        sims = self.vectors @ q
        idx = np.argsort(-sims)[:k]
        return [self.chunks[i] for i in idx if sims[i] > 0.3]


# --------------------------------------------------------------------------- reminders
class Reminders:
    def __init__(self, on_due):
        self.on_due = on_due
        self.lock = threading.Lock()
        try:
            self.items = json.loads(REMINDERS_FILE.read_text(encoding="utf-8"))
        except Exception:
            self.items = []
        threading.Thread(target=self._loop, daemon=True, name="reminders").start()

    def _save(self):
        REMINDERS_FILE.write_text(json.dumps(self.items, indent=1), encoding="utf-8")

    def add(self, when, text, kind="reminder", duration=0):
        with self.lock:
            self.items.append({"when": when.isoformat(timespec="seconds"), "text": text, "done": False,
                               "kind": kind, "duration": duration})
            self._save()

    def upcoming(self, kinds=False):
        with self.lock:
            items = [(dt.datetime.fromisoformat(r["when"]), r["text"], r.get("kind", "reminder"))
                     for r in self.items if not r["done"]]
        items.sort(key=lambda x: x[0])
        return items if kinds else [(w, t) for w, t, k in items if k == "reminder"]

    def clear(self, kind="reminder"):
        with self.lock:
            n = 0
            for r in self.items:
                if not r["done"] and r.get("kind", "reminder") == kind:
                    r["done"] = True
                    n += 1
            self._save()
            return n

    def _loop(self):
        while True:
            now = dt.datetime.now()
            due = []
            with self.lock:
                for r in self.items:
                    if not r["done"] and dt.datetime.fromisoformat(r["when"]) <= now:
                        r["done"] = True
                        due.append(r)
                if due:
                    self.items = [r for r in self.items if not r["done"]
                                  or dt.datetime.fromisoformat(r["when"]) > now - dt.timedelta(days=7)]
                    self._save()
            for r in due:
                try:
                    self.on_due(r)
                except Exception as e:
                    log("reminder error", e)
            time.sleep(2)


# --------------------------------------------------------------------------- finding apps and folders
class Finder:
    SKIP = {"windows", "program files", "program files (x86)", "programdata", "appdata", "$recycle.bin",
            "system volume information", "node_modules", ".git", "__pycache__", "recovery"}

    def __init__(self, cfg):
        self.cfg = cfg
        self.shortcuts = {}
        self.folders = []  # (name_lower, path, depth)
        threading.Thread(target=self._refresh_loop, daemon=True, name="finder").start()

    def _refresh_loop(self):
        while True:
            try:
                self._scan()
            except Exception as e:
                log("finder scan error", e)
            time.sleep(1800)

    def _scan(self):
        sc = plat.app_index()
        self.shortcuts = sc
        found = []
        roots = self.cfg.get("search_folders") or self.auto_roots()
        for base in roots:
            b = Path(os.path.expanduser(base))
            if not b.exists():
                continue
            stack = [(b, 0)]
            while stack:
                d, depth = stack.pop()
                try:
                    for c in d.iterdir():
                        if c.is_dir() and not c.name.startswith(".") and c.name.lower() not in self.SKIP:
                            found.append((c.name.lower(), str(c), depth))
                            if depth < 2:
                                stack.append((c, depth + 1))
                except Exception:
                    pass
        self.folders = found
        log(f"Finder: {len(sc)} app shortcuts, {len(found)} folders")

    @staticmethod
    def auto_roots():
        return plat.search_roots()

    @staticmethod
    def _best(name, keys, cutoff=0.72):
        if name in keys:
            return name
        words = name.split()
        contains = [k for k in keys if all(w in k for w in words)]
        if contains:
            return min(contains, key=len)
        m = difflib.get_close_matches(name, keys, n=1, cutoff=cutoff)
        if m:
            return m[0]
        # word-by-word fuzzy match: "radison" finds "Radisson Vizag 2027"
        fuzzy = []
        for k in keys:
            kw = re.findall(r"[a-z0-9]+", k)
            if kw and all(any(w in x or difflib.SequenceMatcher(None, w, x).ratio() >= 0.8 for x in kw)
                          for w in words if len(w) > 2):
                fuzzy.append(k)
        return min(fuzzy, key=len) if fuzzy else None

    def find(self, target):
        """Return (kind, label, path) or None."""
        w = re.sub(r"\b(the|my|app|application|program|please|for me|now|website|site|in|on|from)\b", " ", target)
        w = re.sub(r"\b(desktop|documents|downloads)\b(?=.*\S)", " ", w) if re.search(r"\bfolder\b", target) else w
        want_folder = bool(re.search(r"\b(folder|directory)\b", w))
        w = re.sub(r"\b(folder|directory)\b", " ", w)
        w = re.sub(r"\s+", " ", w).strip(" .")
        if not w:
            return None
        cfg = self.cfg
        if not want_folder:
            k = self._best(w, list(cfg.get("apps", {})), 0.8)
            if k:
                return "app", k, cfg["apps"][k]
            k = self._best(w, list(cfg.get("websites", {})), 0.8)
            if k:
                return "website", k, cfg["websites"][k]
        k = self._best(w, list(cfg.get("folders", {})), 0.8)
        if k:
            return "folder", k, os.path.expanduser(cfg["folders"][k])
        if not want_folder and self.shortcuts:
            k = self._best(w, list(self.shortcuts))
            if k:
                return "app", k, self.shortcuts[k]
        if self.folders:
            names = [f[0] for f in self.folders]
            k = self._best(w, list(set(names)), 0.75)
            if k:
                cands = [f for f in self.folders if f[0] == k]
                cands.sort(key=lambda f: f[2])
                return "folder", Path(cands[0][1]).name, cands[0][1]
        if re.search(r"\.(com|in|org|net)\b", w):
            return "website", w, "https://" + w.replace(" ", "")
        return None


# --------------------------------------------------------------------------- the assistant
HELP_TEXT = ("I can chat, read your screen, open apps, folders and files, find any file on your drives, "
             "save customers and events, count down to events, make quotations in Excel, do exact GST maths, "
             "set reminders, timers and alarms, take notes and screenshots, copy text from the screen, "
             "fix or translate copied text, write WhatsApp replies in English or Telugu, "
             "check weather, news and your PC's health, and give you a morning briefing.")


class Job:
    def __init__(self, jid, audio=None, text=None, silent=False, chat_id=None, dictation=False, source=None):
        self.id, self.audio, self.text, self.silent, self.chat_id = jid, audio, text, silent, chat_id
        self.dictation = dictation
        self.source = source


class Jarvis(jarvis_control.Control, jarvis_more.More, jarvis_plus.Powers):
    def __init__(self, cfg):
        self.cfg = cfg
        self.speaker = Speaker(cfg)
        self.ollama = Ollama(cfg)
        self.docs = DocIndex(cfg, self.ollama)
        self.finder = Finder(cfg)
        self.reminders = Reminders(self._reminder_due)
        self.jobs = queue.Queue()
        self.job_id = 0
        self.state = "idle"          # idle | recording | busy
        self.paused = False
        self.quitting = False
        self.whisper = None
        self.tray = None
        self.history = []            # chat memory
        self.last_chat = 0.0
        self.last_answer = ""
        self.listener = None
        self.ui = None
        self.name = cfg.get("assistant_name", "Lalitha")
        self.customers = features.Customers(CUSTOMERS_FILE)
        self.events = features.Events(EVENTS_FILE)
        self.customers.purge_old()
        self.events.purge_old()
        roots = cfg.get("file_search_roots") or plat.search_roots()
        self.files = features.FileIndex(roots, DATA_DIR, log)
        try:
            self.saved = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            self.saved = {}
        self.lang = self.saved.get("lang", "en")
        self.sw_start = None
        self.gemini = Gemini(cfg.get("gemini_models") or ["gemini-3.5-flash-lite"])
        self.last_engine = "offline"
        self.cur_engine = None
        self.claude = ClaudeAPI(cfg.get("claude_model") or "claude-haiku-5-5")
        self.chats = chats.ChatStore(SHARED_DIR / "chats")
        cc = self.saved.get("current_chat")
        if not cc or not self.chats.get(cc):
            cc = self.chats.new()["id"]
        self.current_chat = cc
        self.active_chat = None
        self.memory = memmod.Memory(SHARED_DIR, self.ollama.embed, log)
        self.memory.purge_old()
        self.memory.index_chats(self.chats)
        self.last_activity = time.time()
        self.last_forgot = None
        if self.saved.get("privacy"):
            cfg["privacy"] = self.saved["privacy"]
        for k in ("voice_engine", "voice_effect", "voice_speed", "neural_voice"):
            if k in self.saved:
                cfg[k] = self.saved[k]
        self._online_cache = (0.0, False)
        try:
            import psutil  # noqa: F401
            self.has_psutil = True
        except ImportError:
            self.has_psutil = False
        features.load_price_list(PRICE_FILE)

    # ---------- output helpers
    CHAT_KINDS = ("you", "jarvis", "sys", "customers", "events", "files", "links", "stream_piece", "stream_end")

    def emit(self, kind, data=None):
        cid = getattr(self, "active_chat", None) or getattr(self, "current_chat", None)
        # 1) save into the conversation (never lost)
        if kind in self.CHAT_KINDS and cid and hasattr(self, "chats"):
            try:
                if kind == "stream_end":
                    if data:
                        self.chats.add_message(cid, "jarvis", data, self.cur_engine)
                elif kind == "jarvis":
                    self.chats.add_message(cid, "jarvis", data, self.cur_engine)
                elif kind == "events":
                    self.chats.add_message(cid, kind, [{k: v for k, v in e.items() if k != "d"} for e in data])
                elif kind == "sys":
                    if not str(data).startswith("Systems online"):
                        self.chats.add_message(cid, kind, data)
                elif kind != "stream_piece":
                    self.chats.add_message(cid, kind, data)
                if kind == "you":
                    self.emit("chats_changed")
            except Exception as e:
                log("chat save", e)
        # 2) show on the PC widget (only if that conversation is open there)
        if self.ui and (kind not in self.CHAT_KINDS or cid == self.current_chat):
            if kind == "jarvis":
                self.ui.post("jarvis_e", (data, self.cur_engine))
            elif kind == "stream_end":
                self.ui.post("stream_end_e", (data, self.cur_engine))
            else:
                self.ui.post(kind, data)
        # 3) phone
        ph = getattr(self, "phone", None)
        if ph is not None:
            try:
                if kind in ("you", "jarvis", "sys", "links"):
                    ph.feed.add(kind, data, cid, self.cur_engine if kind == "jarvis" else None)
                elif kind == "stream_end" and data:
                    ph.feed.add("jarvis", data, cid, self.cur_engine)
                elif kind == "customers":
                    ph.feed.add(kind, data, cid)
                elif kind == "events":
                    ph.feed.add(kind, [{k: v for k, v in e.items() if k != "d"} for e in data], cid)
                elif kind == "files":
                    ph.feed.add(kind, [{"name": Path(f).name,
                                        "link": ph.file_link(f)} for f in data], cid)
                elif kind == "chats_changed":
                    ph.feed.add("chats_changed", None, None)
                elif kind == "memory_changed":
                    ph.feed.add("memory_changed", None, None)
            except Exception as e:
                log("phone feed", e)

    # ---------- conversations
    def new_chat(self, folder_id=None):
        cur = self.chats.get(self.current_chat)
        if cur and not cur["messages"] and cur.get("folder_id") == folder_id:
            c = cur  # reuse the empty one
        else:
            c = self.chats.new(folder_id)
        self.open_chat(c["id"])
        return c

    def open_chat(self, cid):
        if not self.chats.get(cid):
            return False
        self.current_chat = cid
        self.saved["current_chat"] = cid
        self.save_state()
        if self.ui:
            self.ui.post("load_chat", cid)
        return True

    def widget_open(self):
        return bool(self.ui and self.ui.panel_visible)

    def notify(self, text, title=None):
        title = title or self.name
        log("NOTIFY", text)
        self.emit("sys", text)
        if self.widget_open():
            return
        try:
            if self.tray:
                self.tray.notify(text[:250], title)
        except Exception:
            pass

    def reply(self, text, job=None, copy=False):
        if job and job.id != self.job_id:
            return
        self.last_answer = text
        add_history(self.name, text)
        log(self.name + ":", text)
        self.emit("jarvis", text)
        if copy:
            copy_to_clipboard(text)
        if self.speaker.muted and not self.widget_open():
            try:
                if self.tray:
                    self.tray.notify(text[:250], self.name)
            except Exception:
                pass
        self.speaker.say(text, wait=False)

    def set_status(self, status):
        colors = {"idle": (37, 99, 235), "listening": (22, 163, 74), "thinking": (245, 158, 11),
                  "paused": (120, 120, 120)}
        if self.paused:
            status = "paused"
        self.emit("status", status)
        try:
            if self.tray:
                self.tray.icon = make_icon(colors.get(status, colors["idle"]))
                self.tray.title = f"{self.name} - {status}"
        except Exception:
            pass

    # ---------- reminders
    def _reminder_due(self, r):
        kind = r.get("kind", "reminder")
        if kind == "alarm":
            text = f"Alarm! It's {dt.datetime.now():%I:%M %p}.".replace(" 0", " ")
            title, rings = f"{self.name} alarm", 4
        elif kind == "timer":
            text = f"Your {self.duration_words(r.get('duration', 0))} timer is done" + \
                   (f": {r['text']}." if r.get("text") else ".")
            title, rings = f"{self.name} timer", 2
        else:
            text = f"Reminder: {r['text'] or 'you asked me to remind you now'}."
            title, rings = f"{self.name} reminder", 1
        self.notify(text, title)
        add_history(self.name, text)
        if hasattr(self, "log_alert"):
            self.log_alert(text)
            if kind == "reminder":
                self.echo_alert(text)
        for _ in range(rings):
            chime("reminder")
            time.sleep(1.2)
        self.speaker.say(text, wait=False)

    # ---------- speech to text
    def load_whisper(self):
        from faster_whisper import WhisperModel
        log("Loading speech model", self.cfg["whisper_model"])
        self.whisper = WhisperModel(self.cfg["whisper_model"], device="cpu", compute_type="int8",
                                    cpu_threads=max(2, (os.cpu_count() or 4) - 1))
        log("Speech model ready")

    def transcribe(self, audio):
        while self.whisper is None:
            time.sleep(0.2)
        try:
            hooked = self.transcribe_hook(audio) if hasattr(self, "translator") else None
        except Exception as e:
            log("multilingual listening", e)
            hooked = None
        if hooked is not None:
            return hooked
        a = audio.astype(np.float32) / 32768.0
        segments, _ = self.whisper.transcribe(
            a, language="en", beam_size=1, vad_filter=True, condition_on_previous_text=False,
            initial_prompt=("Jarvis, Lalitha Event Decors, Lalitha Naturals, Varnana, Haldi, Sangeet, "
                            "Radisson, WhatsApp, quotation, Gajuwaka, Kurmannapalem, Vizag, rupees."))
        return " ".join(s.text for s in segments).strip()

    # ---------- job handling
    def submit(self, audio=None, text=None, silent=False, chat_id=None, source=None):
        self.job_id += 1
        self.state = "busy"
        self.jobs.put(Job(self.job_id, audio, text, silent, chat_id, source=source))

    def submit_dictation(self, audio):
        self.jobs.put(Job(-1, audio, None, True, None, dictation=True))

    def worker(self):
        while True:
            job = self.jobs.get()
            if job.dictation:
                try:
                    self.dictation_chunk(self.transcribe(job.audio))
                except Exception as e:
                    log("dictation", e)
                continue
            self.set_status("thinking")
            self.speaker.suppress = job.silent
            self.active_chat = job.chat_id if (job.chat_id and self.chats.get(job.chat_id)) else self.current_chat
            self.last_activity = time.time()
            self.cur_engine = None
            try:
                if job.audio is not None and not self.voice_ok(job.audio):
                    log("Ignored: not the owner's voice")
                    self.emit("heard_nothing")
                    continue
                text = job.text if job.text is not None else self.transcribe(job.audio)
                if not text or len(re.sub(r"\W", "", text)) < 2:
                    chime("cancel")
                    self.emit("heard_nothing")
                else:
                    log("You:", text)
                    add_history("You", text)
                    self.emit("you", text)
                    self.handle(text, job)
            except OllamaError as e:
                self.reply(str(e), job)
            except requests.ConnectionError:
                self.reply("I can't reach Ollama. Please check that the Ollama app is running.", job)
            except requests.Timeout:
                self.reply("That took too long. Please try a shorter question.", job)
            except Exception as e:
                log("ERROR", e, traceback.format_exc())
                self.reply("Sorry, something went wrong. The details are in my log file.", job)
            finally:
                self.speaker.wait()
                self.speaker.suppress = False
                self.active_chat = None
                self.cur_engine = None
                if job.id == self.job_id and self.state == "busy":
                    self.state = "idle"
                    self.set_status("idle")
                    try:
                        self.after_voice_job(job)
                    except Exception as e:
                        log("follow-up", e)

    def handle(self, text, job):
        if hasattr(self, "pre_handle") and self.pre_handle(text, job):
            return
        intent, d = classify(text)
        log("intent:", intent, d)
        if hasattr(self, "sign_needed") and self.sign_needed(intent, d, job):
            return
        alive = lambda: job.id == self.job_id  # noqa: E731
        fn = getattr(self, "do_" + intent, None)
        if fn is None:
            return self.do_chat({"text": text}, job, alive)
        return fn(d, job, alive)

    # ---------- simple commands
    def do_empty(self, d, job, alive):
        chime("cancel")

    def do_stop(self, d, job, alive):
        self.speaker.stop()
        if getattr(self, "emergency", None):
            self.emergency["cancel"] = True
        self._alarm_stop = True
        self.agent_cancel = True
        chime("cancel")

    def do_pause(self, d, job, alive):
        self.reply("Okay, I'll stop listening. Click my icon near the clock to wake me up.", job)
        self.speaker.wait()
        self.paused = True
        self.set_status("paused")

    def do_help(self, d, job, alive):
        self.reply(HELP_TEXT, job)

    def do_time(self, d, job, alive):
        self.reply(f"It's {dt.datetime.now():%I:%M %p}.".replace(" 0", " "), job)

    def do_date(self, d, job, alive):
        n = dt.datetime.now()
        self.reply(f"Today is {n:%A}, {n.day} {n:%B %Y}.", job)

    def do_volume_up(self, d, job, alive):
        press_key(VK_VOL_UP, 5)
        self.reply("Volume up.", job)

    def do_volume_down(self, d, job, alive):
        press_key(VK_VOL_DOWN, 5)
        self.reply("Volume down.", job)

    def do_volume_set(self, d, job, alive):
        press_key(VK_VOL_DOWN, 50)
        press_key(VK_VOL_UP, round(d["level"] / 2))
        self.reply(f"Volume set to {d['level']} percent.", job)

    def do_volume_mute(self, d, job, alive):
        press_key(VK_MUTE)

    def do_media_next(self, d, job, alive):
        press_key(VK_NEXT)

    def do_media_prev(self, d, job, alive):
        press_key(VK_PREV)

    def do_media_pause(self, d, job, alive):
        press_key(VK_PLAY_PAUSE)

    def do_music(self, d, job, alive):
        folder = Path(os.path.expanduser(self.cfg.get("music_folder", "")))
        songs = [p for p in folder.rglob("*") if p.suffix.lower() in (".mp3", ".m4a", ".wav", ".wma", ".flac", ".aac")] \
            if folder.exists() else []
        if not songs:
            if hasattr(self, "do_youtube_play"):
                return self.do_youtube_play({"query": self.cfg.get("default_music", "telugu melody songs")}, job, alive)
            self.reply("I couldn't find any songs in your Music folder. Say 'open YouTube' instead.", job)
            return
        open_path(str(random.choice(songs)))
        self.reply("Playing music.", job)

    def do_lock(self, d, job, alive):
        self.reply("Locking the PC.", job)
        self.speaker.wait()
        plat.lock_screen()

    def do_shutdown(self, d, job, alive):
        when = d.get("when")
        now = dt.datetime.now()
        secs = 60 if not when else max(60, int((when - now).total_seconds()))
        plat.shutdown(secs)
        mins = round(secs / 60)
        self.reply(f"The PC will shut down in {mins} minute{'s' if mins != 1 else ''}. "
                   "Say 'cancel shutdown' to stop it.", job)

    def do_shutdown_cancel(self, d, job, alive):
        plat.cancel_shutdown()
        self.reply("Shutdown cancelled.", job)

    # ---------- notes and reminders
    def do_note_add(self, d, job, alive):
        with open(NOTES_FILE, "a", encoding="utf-8") as f:
            f.write(f"{dt.datetime.now():%Y-%m-%d %H:%M} | {d['text']}\n")
        self.reply("Noted.", job)

    def do_notes_open(self, d, job, alive):
        NOTES_FILE.touch()
        open_path(str(NOTES_FILE))
        self.reply("Opening your notes.", job)

    def do_notes_read(self, d, job, alive):
        if not NOTES_FILE.exists():
            self.reply("You have no notes yet. Say 'note' followed by what to write.", job)
            return
        lines = [ln.strip() for ln in NOTES_FILE.read_text(encoding="utf-8").splitlines() if "|" in ln]
        today = dt.datetime.now().strftime("%Y-%m-%d")
        todays = [ln.split("|", 1)[1].strip() for ln in lines if ln.startswith(today)]
        if todays:
            self.reply(f"Today's notes: " + ". ".join(todays[-8:]) + ".", job)
        elif lines:
            self.reply("No notes today. Your latest notes: " +
                       ". ".join(ln.split("|", 1)[1].strip() for ln in lines[-5:]) + ".", job)
        else:
            self.reply("You have no notes yet.", job)

    def do_reminder_add(self, d, job, alive):
        when = d.get("when")
        if not when:
            self.reply("When should I remind you? For example: remind me at 5 pm to call Ramesh.", job)
            return
        text = d.get("text") or ""
        self.reminders.add(when, text)
        self.reply(f"Okay, I'll remind you {say_when(when)}" + (f" to {text}." if text else "."), job)

    def do_reminders_list(self, d, job, alive):
        items = self.reminders.upcoming()
        if not items:
            self.reply("You have no reminders.", job)
            return
        parts = [f"{say_when(w)}, {t or 'reminder'}" for w, t in items[:6]]
        self.reply(f"You have {len(items)} reminder{'s' if len(items) > 1 else ''}: " + "; ".join(parts) + ".", job)

    def do_reminders_clear(self, d, job, alive):
        n = self.reminders.clear()
        self.reply(f"Cleared {n} reminder{'s' if n != 1 else ''}.", job)

    # ---------- open things
    def do_open(self, d, job, alive):
        target = d["target"]
        if re.search(r"\b(customers?|clients?|leads?)\b", target):
            self.emit("tab", "customers")
            self.emit("show")
            return self.reply("Here are your customers.", job)
        if re.search(r"\b(events?|calendar|bookings?)\b", target):
            self.emit("tab", "events")
            self.emit("show")
            return self.reply("Here are your events.", job)
        if re.search(r"\bprice ?list\b", target):
            open_path(str(PRICE_FILE))
            return self.reply("Opening your price list. Add one item per line: name, rate.", job)
        found = self.finder.find(target)
        if not found:
            return self.do_file_find({"query": target}, job, alive, open_first=True)
        kind, label, path = found
        try:
            open_path(path)
            self.reply(f"Opening {label}.", job)
        except Exception as e:
            log("open failed", path, e)
            self.reply(f"I found {label} but couldn't open it.", job)

    def do_open_url(self, d, job, alive):
        url = d["url"]
        if not url.startswith("http"):
            url = "https://" + url
        open_path(url)
        self.reply(f"Opening {d['url']}.", job)

    def do_image_file(self, d, job, alive):
        from PIL import Image
        p = Path(d["path"].replace("/", "\\") if os.name == "nt" else d["path"])
        if not p.exists():
            self.reply(f"I can't find the file {p.name}.", job)
            return
        self.speaker.say("Looking at the picture. This takes about a minute.", wait=False)
        img = Image.open(p)
        wants_text = bool(re.search(r"\b(read|text|copy|type)\b", d["question"].lower()))
        msgs = [{"role": "system", "content": f"You are {self.name}. Answer the question about this image briefly. "
                 "If asked to read it, give the important text exactly. Plain text, no markdown."},
                {"role": "user", "content": d["question"], "images": [self.img_b64(img, 896)]}]
        answer = self.llm(msgs, temperature=0.2, vision=True)
        if alive():
            self.reply(answer, job, copy=wants_text)

    def do_web_search(self, d, job, alive):
        from urllib.parse import quote_plus
        q = quote_plus(d["query"])
        if d["site"] == "youtube":
            url = f"https://www.youtube.com/results?search_query={q}"
        else:
            url = f"https://www.google.com/search?q={q}"
            if hasattr(self, "after_web_search"):
                self.after_web_search(d["query"])
        open_path(url)
        self.reply(f"Searching for {d['query']}.", job)

    # ---------- AI features
    def system_prompt(self):
        now = dt.datetime.now()
        lang = (" Always reply in Telugu, written in Telugu script, unless asked otherwise."
                if self.lang == "te" else "")
        return (f"You are {self.name}, a friendly female voice assistant running offline on "
                f"{self.cfg['your_name']}'s Windows PC. About the user: {self.cfg['about_me']} "
                f"Today is {now:%A %d %B %Y}, time {now:%I:%M %p}. "
                "Your replies are spoken aloud, so answer in 1 to 3 short sentences of plain text. "
                "No markdown, no bullet points, no emojis. Use Indian formats: rupees like ₹13,500, "
                "dates like 23 Oct. If you are not sure about something, say so honestly. "
                "IMPORTANT: in this chat you cannot read or change email, calendar, files, websites or other apps "
                "yourself. Never claim you did something (sent, added, booked, checked, saved) unless the result is "
                "shown to you. For a task inside another app or website, tell the user to say 'take control and' "
                "followed by the task - then you can do it on the screen. Otherwise tell the user the exact command to say, e.g. 'check my email', "
                "'what's on my calendar today', 'remind me at 5 pm to ...', 'add event ... on ...', "
                "'save customer ...'." + (self.persona_text() if hasattr(self, "persona_text") else "") + lang)

    def do_reset_chat(self, d, job, alive):
        if job.chat_id:  # from the phone: the phone opens its own new chat
            self.reply("Tap New on the phone to start a fresh chat.", job)
            return
        self.new_chat()
        self.active_chat = self.current_chat
        self.reply("Okay, new chat started. The old one is saved in Chats.", job)

    def do_open_chat(self, d, job, alive):
        res = self.chats.search(d["query"], limit=5)
        if not res:
            self.reply(f"I couldn't find a saved chat about {d['query']}.", job)
            return
        self.open_chat(res[0]["id"])
        self.emit("tab", "chat")
        self.emit("show")

    def do_repeat(self, d, job, alive):
        self.reply(self.last_answer or "I haven't said anything yet.", job)

    def do_copy_last(self, d, job, alive):
        if self.last_answer and copy_to_clipboard(self.last_answer):
            self.emit("sys", "Copied to clipboard")
            self.speaker.say("Copied.", wait=False)
        else:
            self.reply("There's nothing to copy yet.", job)

    def mem_opt(self, key):
        v = self.saved.get(key)
        return self.cfg.get(key, True) if v is None else v

    def do_chat(self, d, job, alive):
        cid = self.active_chat or self.current_chat
        history = self.chats.context(cid, 8)
        block, rec = "", []
        try:
            block, rec = self.memory.context_block(d["text"], cid, use_chats=self.mem_opt("memory_use_chats"))
        except Exception as e:
            log("memory recall", e)
        sysmsg = self.system_prompt() + ("\n\n" + block if block else "")
        msgs = [{"role": "system", "content": sysmsg}] + history + [{"role": "user", "content": d["text"]}]
        private = self.is_private(d["text"]) or (bool(block) and self.is_private(block))
        self.stream_answer(msgs, alive, private=private)
        if rec and alive():
            titles = []
            for p in rec:
                if p["title"] not in titles:
                    titles.append(p["title"])
            self.emit("sys", "Used earlier chats: " + "; ".join(t[:40] for t in titles[:3]))

    # ---------- memory commands
    def do_memory_add(self, d, job, alive):
        f = self.memory.add(d["text"], "you", self.active_chat or self.current_chat)
        self.emit("memory_changed")
        self.reply(f"I'll remember: {f['text']}." if f else "I didn't catch what to remember.", job)

    def do_memory_forget(self, d, job, alive):
        f = self.memory.find_for_forget(d["text"])
        if not f:
            self.reply("I don't have anything like that in my memory.", job)
            return
        self.memory.delete(f["id"])
        self.last_forgot = (f["id"], time.time())
        self.emit("memory_changed")
        self.reply(f"Forgotten: {f['text']}. Say 'undo' within a minute to bring it back.", job)

    def do_memory_undo(self, d, job, alive):
        if self.last_forgot and time.time() - self.last_forgot[1] < 90:
            f = self.memory.undo(self.last_forgot[0])
            self.last_forgot = None
            self.emit("memory_changed")
            self.reply(f"Restored: {f['text']}." if f else "Nothing to undo.", job)
        else:
            self.reply("There's nothing to undo right now.", job)

    def do_memory_list(self, d, job, alive):
        facts = self.memory.active()
        if not facts:
            self.reply("I don't remember any facts yet. Say: remember that marigold is 450 rupees a kg.", job)
            return
        self.emit("tab", "memory")
        self.emit("show")
        self.reply(f"I remember {len(facts)} thing{'s' if len(facts) != 1 else ''}. Latest: " +
                   "; ".join(f["text"] for f in facts[-5:]) + ".", job)

    def memory_loop(self):
        """Background: keep chat recall index fresh and learn facts from finished chats (when idle)."""
        time.sleep(120)
        while True:
            try:
                self.chats.refresh()
                self.memory.index_chats(self.chats)
                if self.state == "idle" and time.time() - self.last_activity > 120:
                    items = [(k, p["q"] + "\n" + p["a"]) for k, p in self.memory.pairs.items()]
                    self.memory._ensure(items, limit=48)
                    self.memory._ensure([("f:" + f["id"], f["text"]) for f in self.memory.active()], limit=48)
                    if self.memory.dirty:
                        self.memory.save_vecs()
                    if self.mem_opt("memory_learn"):
                        self.learn_once()
            except Exception as e:
                log("memory loop", e)
            time.sleep(240)

    def learn_once(self):
        done = self.saved.setdefault("mem_learned", {})
        for c in sorted(self.chats.chats.values(), key=lambda c: c.get("updated", "")):
            if c.get("deleted_at") or self.state != "idle":
                continue
            msgs = [m for m in c["messages"] if m["role"] in ("you", "jarvis")]
            start = done.get(c["id"], 0)
            new = msgs[start:]
            yous = [m for m in new if m["role"] == "you"]
            idle_min = 0
            try:
                idle_min = (dt.datetime.now() - dt.datetime.fromisoformat(c["updated"])).total_seconds() / 60
            except Exception:
                pass
            if not yous or (len(yous) < 3 and idle_min < 20):
                continue
            convo = "\n".join(("User: " if m["role"] == "you" else "Assistant: ") + str(m["data"])[:600]
                              for m in new[-16:])
            known = "\n".join("- " + f["text"] for f in self.memory.active()[-40:]) or "(nothing yet)"
            raw = self.ollama.chat([{"role": "user", "content": memmod.Memory.extraction_prompt(convo, known)}],
                                   temperature=0.1, fmt="json")
            try:
                facts = json.loads(raw).get("facts", [])
            except Exception:
                facts = []
            added = 0
            for ftxt in facts[:8]:
                ftxt = str(ftxt).strip()
                if 5 < len(ftxt) < 200 and not re.search(r"(?:\d[\s-]?){12,}|password|otp|pin\b", ftxt, re.I):
                    if self.memory.add(ftxt, "auto", c["id"]):
                        added += 1
            done[c["id"]] = len(msgs)
            self.save_state()
            if added:
                log(f"Learned {added} fact(s) from chat '{c['title']}'")
                self.emit("memory_changed")
            return  # one chat per round keeps the PC responsive

    # ---------- choosing the brain: free online Gemini when possible, offline otherwise
    def is_private(self, text):
        if self.cfg.get("privacy", "smart") == "off":
            return False
        t = text or ""
        if PRIVATE_WORDS.search(t) or re.search(r"(?:\d[\s-]?){10}", t):
            return True
        low = t.lower()
        for c in self.customers.active():
            for w in re.findall(r"[a-z]{4,}", (c.get("name") or "").lower()):
                if re.search(r"\b" + w + r"\b", low):
                    return True
        return False

    def online_ready(self):
        if not self.cfg.get("online_ai", True) or self.cfg.get("privacy") == "strict":
            return None
        if self.saved.get("online_ai_off"):
            return None
        key = features.secret_get("gemini_api_key")
        if not key:
            return None
        today = dt.date.today().isoformat()
        if self.saved.get("gemini_day") == today and \
                self.saved.get("gemini_count", 0) >= int(self.cfg.get("gemini_daily_limit", 450)):
            return None
        t, ok = self._online_cache
        if time.time() - t > 60:
            ok = features.internet_ok(1.5)
            self._online_cache = (time.time(), ok)
        return key if ok else None

    def llm(self, msgs, on_piece=None, temperature=0.6, private=False, vision=False, fmt=None):
        """Ask the AI. Uses free Gemini when online (and allowed), else the offline model."""
        ckey = None if private else self.claude_ready()
        if ckey:
            try:
                text, cost = self.claude.chat(ckey, msgs, on_piece=on_piece, temperature=temperature, fmt=fmt)
                month = dt.date.today().strftime("%Y-%m")
                if self.saved.get("claude_month") != month:
                    self.saved["claude_month"], self.saved["claude_spent"] = month, 0.0
                self.saved["claude_spent"] = round(self.saved.get("claude_spent", 0.0) + cost, 6)
                self.save_state()
                self.last_engine = self.cur_engine = "claude"
                log(f"answered by Claude API, cost ${cost:.5f}, month ${self.saved['claude_spent']:.4f}")
                return text
            except Exception as e:
                log("Claude API failed, trying next:", e)
                if on_piece:
                    self.emit("stream_end", "")
        key = None if private else self.online_ready()
        if key and self.brain() in ("auto", "gemini", "claude"):
            try:
                text, model = self.gemini.chat(key, msgs, on_piece=on_piece, temperature=temperature, fmt=fmt)
                today = dt.date.today().isoformat()
                if self.saved.get("gemini_day") != today:
                    self.saved["gemini_day"], self.saved["gemini_count"] = today, 0
                self.saved["gemini_count"] = self.saved.get("gemini_count", 0) + 1
                self.save_state()
                self.last_engine = self.cur_engine = "online"
                log("answered online by", model)
                return text
            except Exception as e:
                log("Online AI failed, using offline:", e)
                if "429" in str(e):
                    self.saved["gemini_day"] = dt.date.today().isoformat()
                    self.saved["gemini_count"] = 10 ** 6
                    self.save_state()
                if on_piece:
                    self.emit("stream_end", "")
        self.last_engine = self.cur_engine = "offline"
        model = self.cfg["vision_model"] if vision else None
        return self.ollama.chat(msgs, model=model, on_piece=on_piece, temperature=temperature, fmt=fmt)

    def set_voice(self, **kw):
        mapping = {"engine": "voice_engine", "effect": "voice_effect", "speed": "voice_speed", "name": "neural_voice"}
        for k, v in kw.items():
            if v is not None:
                self.saved[mapping[k]] = v
        self.save_state()
        self.speaker.set_voice(**kw)

    def set_privacy(self, mode):
        self.cfg["privacy"] = mode
        self.saved["privacy"] = mode
        self.save_state()

    def brain(self):
        return self.saved.get("online_brain") or self.cfg.get("online_brain", "auto")

    def claude_ready(self):
        """Paid Claude API: only when a key exists, brain = claude/auto, online, and under the monthly cap."""
        if self.brain() not in ("claude", "auto") or self.saved.get("online_ai_off") or \
                self.cfg.get("privacy") == "strict":
            return None
        key = features.secret_get("claude_api_key")
        if not key:
            return None
        month = dt.date.today().strftime("%Y-%m")
        spent = self.saved.get("claude_spent", 0.0) if self.saved.get("claude_month") == month else 0.0
        if spent >= float(self.cfg.get("claude_monthly_limit_usd", 2.0)):
            return None
        t, ok = self._online_cache
        if time.time() - t > 60:
            ok = features.internet_ok(1.5)
            self._online_cache = (time.time(), ok)
        return key if ok else None

    def set_brain(self, b):
        self.saved["online_brain"] = b
        self.saved["online_ai_off"] = (b == "offline")
        self.save_state()

    def do_ask_claude(self, d, job, alive):
        """Hand a question to the Claude app, with recent chat context."""
        from urllib.parse import quote
        ctx = self.chats.context(self.active_chat or self.current_chat, 6)
        lines = []
        if ctx:
            lines.append("Context from my Lalitha assistant chat:")
            for m in ctx:
                lines.append(("Me: " if m["role"] == "user" else "Lalitha: ") + m["content"][:600])
            lines.append("")
        lines.append(d["question"])
        text = "\n".join(lines)[:6000]
        copy_to_clipboard(text)
        if job.silent:  # from the phone: give a link the phone can open
            self.emit("links", [("Open in Claude", "https://claude.ai/new?q=" + quote(text))])
            self.reply("Tap Open in Claude. Your question is filled in; press send there.", job)
            return
        try:
            open_path("claude://claude.ai/new?q=" + quote(text))
        except Exception:
            open_path("https://claude.ai/new?q=" + quote(text))
        self.reply("I've opened Claude with your question filled in. Check it and press send.", job)

    def do_ai_mode(self, d, job, alive):
        mode = d["mode"]
        if mode == "offline":
            self.saved["online_ai_off"] = True
            msg = "Okay, I'll stay fully offline."
        else:
            self.saved["online_ai_off"] = False
            if self.saved.get("online_brain") == "offline":
                self.saved["online_brain"] = "auto"
            msg = ("Online AI on. I'll use free Google Gemini when the internet is on."
                   if features.secret_get("gemini_api_key") else
                   "Online AI on, but I need your free Gemini key first. Fill in the form in the chat panel.")
            if not features.secret_get("gemini_api_key"):
                self.emit("connect_gemini")
        self.save_state()
        self.reply(msg, job)

    def stream_answer(self, msgs, alive, temperature=0.6, private=False):
        """Ask the AI; speak and show the answer sentence by sentence as it is written."""
        streamer = SentenceStreamer(self.speaker, alive)

        def on_piece(piece):
            if not alive():
                return
            self.emit("stream_piece", piece)
            if not self.speaker.muted:
                streamer.feed(piece)

        try:
            answer = self.llm(msgs, on_piece=on_piece, temperature=temperature, private=private)
        except Exception:
            self.emit("stream_end", "")
            raise
        streamer.flush()
        if alive():
            self.emit("stream_end", answer)
            if has_telugu(answer) and not self.speaker.has_telugu and not self.speaker.muted:
                self.speaker.say("I've written the answer in Telugu on the screen.", wait=False)
            self.last_answer = answer
            add_history(self.name, answer)
            log(self.name + ":", answer)
            if self.speaker.muted and not self.widget_open():
                try:
                    if self.tray:
                        self.tray.notify(answer[:250], self.name)
                except Exception:
                    pass
        else:
            self.emit("stream_end", "")
        return answer

    def do_whatsapp(self, d, job, alive):
        body = re.sub(r"(?i)^.*?\b(whats ?app|reply|message|msg)\b[^:]*:?", "", d["request"]).strip(" .:")
        if len(body) < 3 and not re.search(r"\b(asking|about|saying|to say|confirm|thank|that|regarding)\b",
                                           d["request"].lower()):
            self.reply("What should the message say? For example: WhatsApp reply to a customer asking for "
                       "Haldi rates, or: WhatsApp message thanking Ravi for the booking.", job)
            return
        self.speaker.say("Writing it.", wait=False)
        prompt = (f"Write a WhatsApp message for this request: \"{d['request']}\".\n"
                  f"The message is written BY {self.cfg['your_name']} and sent TO the customer or person named "
                  f"in the request (never address {self.cfg['your_name']} himself). "
                  f"About the sender: {self.cfg['about_me']}\n"
                  "Make it warm, polite and short (2 to 5 lines), in " +
                  ("Telugu (Telugu script). " if (self.lang == "te" or "telugu" in d["request"].lower()) else "simple English. ") +
                  "You may use one or two suitable emojis. Write only the message, nothing else.")
        msg = self.llm([{"role": "user", "content": prompt}], temperature=0.7, private=self.is_private(d["request"]))
        msg = msg.strip().strip('"')
        if not alive():
            return
        copy_to_clipboard(msg)
        with open(DRAFTS_FILE, "a", encoding="utf-8") as f:
            f.write(f"--- {dt.datetime.now():%d %b %Y %I:%M %p} ---\n{msg}\n\n")
        self.last_answer = msg
        add_history(self.name, "[WhatsApp draft copied] " + msg)
        self.emit("jarvis", msg)
        self.emit("sys", "Copied - paste it in WhatsApp (Ctrl+V)")
        if not self.widget_open():
            try:
                if self.tray:
                    self.tray.notify(msg[:250], "WhatsApp reply copied - paste it")
            except Exception:
                pass
        if has_telugu(msg) and not self.speaker.has_telugu:
            self.speaker.say("I've copied the Telugu message. Just paste it in WhatsApp.", wait=False)
        else:
            self.speaker.say("I've copied the message. Just paste it in WhatsApp. It says: " + msg, wait=False)

    def do_screen(self, d, job, alive):
        b64 = self.img_b64(self.grab_screen(), 896)
        if self.online_ready():
            self.speaker.say("Looking.", wait=False)
        else:
            self.speaker.say("Looking at your screen. This takes about a minute.", wait=False)
            self.emit("sys", "Reading the screen with the offline AI - about 1 minute on this PC...")
        q = d["question"]
        wants_text = bool(re.search(r"\b(read|copy|text|write down|type)\b", q.lower()))
        msgs = [
            {"role": "system", "content": f"You are {self.name}. You are given a screenshot of the user's screen. "
             "Answer their request about it. Be brief and clear because the answer is spoken aloud. "
             "If they ask you to read something, give the important text exactly. Plain text, no markdown."},
            {"role": "user", "content": q, "images": [b64]}]
        answer = self.llm(msgs, temperature=0.2, vision=True)
        if not alive():
            return
        self.reply(answer, job, copy=wants_text)
        if wants_text:
            self.notify("Copied what I read to the clipboard.")

    def do_docs_update(self, d, job, alive):
        self.speaker.say("Reading your documents. This may take a minute.", wait=False)
        nf, nc = self.docs.rebuild()
        if nf == 0:
            self.reply(f"Your {self.docs.folder.name} folder is empty. Put PDFs, Excel or Word files in "
                       f"Documents, {self.docs.folder.name}, and ask me again.", job)
        else:
            self.reply(f"Done. I've read {nf} file{'s' if nf != 1 else ''}.", job)

    def do_docs_ask(self, d, job, alive):
        if self.docs.needs_update():
            self.speaker.say("Let me read your latest files first.", wait=False)
            self.docs.rebuild()
        if not self.docs.chunks:
            self.reply(f"Your {self.docs.folder.name} folder is empty. Put your price lists, quotations or bills "
                       f"in Documents, {self.docs.folder.name}.", job)
            return
        hits = self.docs.search(d["question"])
        if not hits:
            self.reply("I couldn't find that in your documents.", job)
            return
        context = "\n\n".join(h["text"] for h in hits)
        msgs = [{"role": "system", "content": self.system_prompt() +
                 " Answer ONLY using the document extracts given. Mention which file the answer came from. "
                 "If the answer is not in them, say you couldn't find it."},
                {"role": "user", "content": f"Document extracts:\n{context}\n\nQuestion: {d['question']}"}]
        self.stream_answer(msgs, alive, temperature=0.2, private=True)

    # ================================================================ v2 skills
    # ---------- language
    def do_language(self, d, job, alive):
        self.lang = d["lang"]
        self.save_state()
        if self.lang == "te":
            msg = "Telugu mode on. I'll reply in Telugu."
            if not self.speaker.has_telugu:
                msg += " Windows has no Telugu voice installed, so Telugu answers will be shown on screen."
        else:
            msg = "Okay, back to English."
        self.reply(msg, job)

    # ---------- maths
    def do_calc(self, d, job, alive):
        self.reply(d["answer"], job)

    # ---------- briefing
    def briefing_text(self):
        now = dt.datetime.now()
        today = now.date()
        name = self.cfg.get("your_name", "")
        greet = "Good morning" if now.hour < 12 else ("Good afternoon" if now.hour < 17 else "Good evening")
        lines = [f"{greet} {name}. Today is {now:%A}, {now.day} {now:%B}."]
        if features.internet_ok(1.5):
            try:
                lines.append(features.weather(self.cfg))
            except Exception as e:
                log("weather failed", e)
        evs = self.events.all_upcoming(self.customers, days=7)
        todays = [e for e in evs if e["days"] == 0]
        if todays:
            lines.append("Today: " + "; ".join(e["title"] + (f" at {e['venue']}" if e.get("venue") else "")
                                                for e in todays) + ".")
        later = [e for e in evs if e["days"] > 0]
        if later:
            lines.append(f"Coming up this week: " + "; ".join(
                f"{e['title']} {features.friendly_date(e['d'])}" for e in later[:4]) + ".")
        if not evs:
            lines.append("No events in the next 7 days.")
        rem = [(w, t, k) for w, t, k in self.reminders.upcoming(kinds=True) if w.date() == today]
        if rem:
            lines.append("Reminders today: " + "; ".join(
                f"{w:%I:%M %p}".lstrip("0") + f" {t or k}" for w, t, k in rem[:5]) + ".")
        if features.internet_ok(1.5):
            for fn in (lambda: self.calendar_summary(today), lambda: self.mail_summary(3)):
                try:
                    x = fn()
                    if x:
                        lines.append(x)
                except Exception as e:
                    log("briefing google", e)
        new_leads = [c for c in self.customers.active()
                     if c.get("created", "") >= (now - dt.timedelta(days=1)).strftime("%Y-%m-%dT%H")]
        if new_leads:
            lines.append(f"{len(new_leads)} new enquir{'y' if len(new_leads) == 1 else 'ies'} since yesterday: "
                         + ", ".join(c["name"] for c in new_leads[:4]) + ".")
        _, info = features.system_status() if self.has_psutil else ("", {})
        for m, free, _p in info.get("disks", []):
            if free < 5:
                lines.append(f"Warning: drive {m} has only {free:.1f} GB free.")
        if self.cfg.get("briefing_news", True) and info.get("online", False):
            try:
                hs = features.news(limit=2)
                if hs:
                    lines.append("Top news: " + " | ".join(h["title"] for h in hs) + ".")
            except Exception:
                pass
        return " ".join(lines)

    def do_briefing(self, d, job, alive):
        self.speaker.say("Getting your briefing.", wait=False)
        self.reply(self.briefing_text(), job)
        self.saved["briefing_date"] = dt.date.today().isoformat()
        self.save_state()

    def briefing_loop(self):
        while True:
            time.sleep(30)
            try:
                hhmm = self.cfg.get("morning_briefing_time", "08:30")
                if not hhmm:
                    continue
                h, m = (int(x) for x in hhmm.split(":"))
                now = dt.datetime.now()
                due = now.replace(hour=h, minute=m, second=0, microsecond=0)
                if now >= due and now.hour < 12 and self.saved.get("briefing_date") != now.date().isoformat() \
                        and self.state_ok_for_auto():
                    self.saved["briefing_date"] = now.date().isoformat()
                    self.save_state()
                    chime("reminder")
                    self.submit(text="morning briefing")
            except Exception as e:
                log("briefing loop", e)

    def state_ok_for_auto(self):
        return self.state_name() == "idle" and not self.paused and self.whisper is not None

    def state_name(self):
        return self.state

    def save_state(self):
        self.saved["lang"] = self.lang
        try:
            STATE_FILE.write_text(json.dumps(self.saved), encoding="utf-8")
        except Exception:
            pass

    # ---------- stopwatch / timers / alarms
    def do_stopwatch(self, d, job, alive):
        a = d["action"]
        if a == "start":
            self.sw_start = time.time()
            self.reply("Stopwatch started.", job)
            return
        if not self.sw_start:
            self.reply("The stopwatch isn't running. Say 'start stopwatch'.", job)
            return
        secs = int(time.time() - self.sw_start)
        h, rem = divmod(secs, 3600)
        m, s = divmod(rem, 60)
        txt = (f"{h} hour{'s' if h != 1 else ''} " if h else "") + f"{m} minute{'s' if m != 1 else ''} {s} seconds"
        if a == "stop":
            self.sw_start = None
            self.reply(f"Stopwatch stopped at {txt}.", job)
        else:
            self.reply(f"{txt} so far.", job)

    def do_timer(self, d, job, alive):
        secs = d.get("seconds") or 0
        if secs <= 0:
            self.reply("For how long? Say for example: set a timer for 10 minutes.", job)
            return
        when = dt.datetime.now() + dt.timedelta(seconds=secs)
        label = d.get("label") or ""
        self.reminders.add(when, label, kind="timer", duration=secs)
        self.reply(f"Timer set for {self.duration_words(secs)}" + (f" for {label}." if label else "."), job)

    @staticmethod
    def duration_words(secs):
        h, rem = divmod(int(secs), 3600)
        m, s = divmod(rem, 60)
        parts = []
        if h:
            parts.append(f"{h} hour{'s' if h != 1 else ''}")
        if m:
            parts.append(f"{m} minute{'s' if m != 1 else ''}")
        if s and not h:
            parts.append(f"{s} second{'s' if s != 1 else ''}")
        return " ".join(parts) or "0 seconds"

    def do_timer_left(self, d, job, alive):
        timers = [(w, t) for w, t, k in self.reminders.upcoming(kinds=True) if k == "timer"]
        if not timers:
            self.reply("No timer is running.", job)
            return
        w, t = timers[0]
        left = (w - dt.datetime.now()).total_seconds()
        self.reply(f"{self.duration_words(max(0, left))} left" + (f" on the {t} timer." if t else "."), job)

    def do_timer_cancel(self, d, job, alive):
        n = self.reminders.clear(kind="timer")
        self.reply(f"Cancelled {n} timer{'s' if n != 1 else ''}." if n else "No timer was running.", job)

    def do_alarm(self, d, job, alive):
        when = d.get("when")
        if not when:
            self.reply("What time? Say for example: set an alarm for 6 am.", job)
            return
        self.reminders.add(when, "", kind="alarm")
        self.reply(f"Alarm set for {say_when(when)}. Keep the PC on and the volume up.", job)

    def do_alarm_cancel(self, d, job, alive):
        n = self.reminders.clear(kind="alarm")
        self.reply(f"Cancelled {n} alarm{'s' if n != 1 else ''}." if n else "There are no alarms.", job)

    # ---------- system / weather / news
    def do_system(self, d, job, alive):
        text, _ = features.system_status()
        self.reply(text, job)

    def system_monitor(self):
        warned_batt = False
        warned_disk_day = None
        while True:
            time.sleep(120)
            if not self.has_psutil:
                continue
            try:
                import psutil
                b = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
                if b and not b.power_plugged and b.percent <= 20 and not warned_batt:
                    warned_batt = True
                    chime("error")
                    self.notify(f"Battery low: {int(b.percent)}%. Please plug in the charger.")
                    self.speaker.say(f"Battery is low, {int(b.percent)} percent. Please plug in the charger.", wait=False)
                if b and (b.power_plugged or b.percent > 30):
                    warned_batt = False
                today = dt.date.today()
                if warned_disk_day != today:
                    u = psutil.disk_usage(plat.system_drive())
                    if u.free < 5e9:
                        warned_disk_day = today
                        self.notify(f"Drive C has only {u.free / 1e9:.1f} GB free. Delete or move some files.")
            except Exception as e:
                log("monitor", e)

    def do_weather(self, d, job, alive):
        if not features.internet_ok():
            self.reply("I can't check the weather right now, there's no internet.", job)
            return
        try:
            self.reply(features.weather(self.cfg, d.get("when", "today")), job)
        except Exception as e:
            log("weather", e)
            self.reply("Sorry, the weather service didn't answer. Try again in a minute.", job)

    def do_news(self, d, job, alive):
        if not features.internet_ok():
            self.reply("I can't get the news right now, there's no internet.", job)
            return
        try:
            items = features.news(d.get("topic") or None, limit=6)
        except Exception as e:
            log("news", e)
            self.reply("Sorry, I couldn't load the news.", job)
            return
        if not items:
            self.reply("I didn't find any news on that.", job)
            return
        self.emit("links", [(f"{h['title']}" + (f" ({h['source']})" if h['source'] else ""), h["link"]) for h in items])
        head = f"News about {d['topic']}" if d.get("topic") else "Top headlines"
        self.last_answer = head + ": " + ". ".join(h["title"] for h in items)
        add_history(self.name, self.last_answer)
        self.speaker.say(head + ". " + ". ".join(h["title"] for h in items[:3]) + ".", wait=False)

    # ---------- customers
    def do_customer_add(self, d, job, alive):
        c = features.parse_customer(d["text"])
        existing = None
        if c["phone"]:
            existing = next((x for x in self.customers.active() if x.get("phone") == c["phone"]), None)
        if existing:
            changes = {k: v for k, v in c.items() if v and k not in ("status",)}
            changes["notes"] = (existing.get("notes", "") + "\n" + c["notes"]).strip()
            rec = self.customers.update(existing["id"], **changes)
            verb = "Updated"
        else:
            rec = self.customers.add(c)
            verb = "Saved"
        self.emit("data_changed")
        self.emit("customers", [rec])
        msg = f"{verb} {self.customers.describe(rec)}."
        if not rec.get("phone"):
            msg += " I didn't catch a phone number; you can add it in the Customers tab."
        self.reply(msg, job)

    def do_customer_find(self, d, job, alive):
        q = re.sub(r"\b(open|show|list|all|my|the|customers?|clients?|leads?|enquir(y|ies)|inquir(y|ies)|me|please)\b",
                   " ", d["query"]).strip()
        if not q:
            n = len(self.customers.active())
            self.emit("tab", "customers")
            self.emit("show")
            self.reply(f"You have {n} customer{'s' if n != 1 else ''} saved." if n else
                       "No customers yet. Say: save customer Ravi, 98765 43210, Haldi on 12 December.", job)
            return
        res = self.customers.search(d["query"])
        if not res:
            if not self.customers.active():
                self.reply("You have no customers saved yet. Say: save customer Ravi, 98765 43210, Haldi on 12 December.", job)
            else:
                self.do_chat({"text": d["query"]}, job, alive)
            return
        self.emit("customers", res)
        if len(res) == 1:
            self.reply(self.customers.describe(res[0]) + ".", job)
        else:
            self.reply(f"I found {len(res)}. " + "; ".join(self.customers.describe(c) for c in res[:3]) + ".", job)

    # ---------- events
    def do_event_add(self, d, job, alive):
        e = features.parse_event(d["text"])
        if not e["date"]:
            self.reply("What date is the event? Say for example: add event Radisson wedding on 23 February at Radisson Blu.", job)
            return
        rec = self.events.add(e)
        self.emit("data_changed")
        dd = dt.date.fromisoformat(rec["date"])
        n = (dd - dt.date.today()).days
        self.reply(f"Added {rec['title']} on {features.friendly_date(dd)}, {features.days_word(n)}.", job)

    def do_events_list(self, d, job, alive):
        evs = self.events.all_upcoming(self.customers, days=d.get("days", 60))
        if not evs:
            self.reply(f"No events in the next {d.get('days', 60)} days.", job)
            return
        self.emit("events", evs)
        self.reply(f"{len(evs)} upcoming: " + "; ".join(
            f"{e['title']} {features.friendly_date(e['d'])}" for e in evs[:4]) + ".", job)

    def do_event_countdown(self, d, job, alive):
        e = self.events.find(d["query"], self.customers)
        if not e:
            return self.do_chat({"text": d["query"]}, job, alive)
        n = e["days"]
        self.reply(f"{e['title']} is on {features.friendly_date(e['d'])} {e['d'].year if e['d'].year != dt.date.today().year else ''}"
                   .strip() + (f", {features.days_word(n)}." if n else ". That's today!"), job)

    # ---------- quotation & prices
    def do_quotation(self, d, job, alive):
        prices = features.load_price_list(PRICE_FILE)
        q = features.parse_quotation(d["text"], prices, self.cfg.get("gst_percent", 18))
        if q["customer"]:
            c = next(iter(self.customers.search(q["customer"], limit=1)), None)
            if c and c["name"].lower().startswith(q["customer"].lower().split()[0]):
                q["event"] = q["event"] or c.get("event", "")
                q["event_date"] = q["event_date"] or c.get("date", "")
        if not q["items"]:
            msg = ("Tell me the items with prices, for example: quotation for Ravi: haldi backdrop 15000, "
                   "marigold garland 20 at 450 each, with GST.")
            if q["unknown"]:
                msg = "I don't have prices for " + ", ".join(q["unknown"]) + ". " + msg
            self.reply(msg, job)
            return
        out_dir = Path(os.path.expanduser(self.cfg.get("quotations_folder", str(HOME / "Documents" / "Lalitha Quotations"))))
        path, qno, total = features.make_quotation_xlsx(q, self.cfg, out_dir, LOGO_FILE if LOGO_FILE.exists() else None)
        try:
            open_path(str(path))
        except Exception:
            pass
        self.emit("files", [str(path)])
        n = len(q["items"])
        msg = (f"Quotation {qno} for {q['customer'] or 'the customer'} is ready: {n} item{'s' if n != 1 else ''}, "
               f"total {features.inr(total)}" + (f" including {features.num(q['gst'])}% GST" if q["gst"] else "") +
               ". I've opened it in Excel.")
        if q["unknown"]:
            msg += " No price found for " + ", ".join(q["unknown"]) + "; add it to your price list."
        self.reply(msg, job)

    def do_price_set(self, d, job, alive):
        try:
            rate = float(re.sub(r"[^\d.]", "", features.normalize_amounts(d["rate"])))
        except ValueError:
            self.reply("I didn't catch the price.", job)
            return
        features.set_price(PRICE_FILE, d["item"], rate)
        self.reply(f"Saved: {d['item']} at {features.inr(rate)}.", job)

    def do_price_get(self, d, job, alive):
        prices = features.load_price_list(PRICE_FILE)
        rate, key = features.lookup_price(d["item"], prices)
        if rate is None:
            if self.docs.chunks:
                return self.do_docs_ask({"question": "price of " + d["item"]}, job, alive)
            self.reply(f"I don't have a price for {d['item']}. Say: set the price of {d['item']} to 500.", job)
            return
        self.reply(f"{key.title()}: {features.inr(rate)}.", job)

    # ---------- screen tools
    def grab_screen(self):
        import mss
        from PIL import Image
        if self.ui:  # hide the widget so she sees your screen, not herself
            ev = threading.Event()
            self.emit("hide_capture", ev)
            ev.wait(2)
        try:
            make = getattr(mss, "MSS", None) or mss.mss
            with make() as sct:
                shot = sct.grab(sct.monitors[1])
                return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
        finally:
            self.emit("restore")

    @staticmethod
    def img_b64(img, max_side=1400, quality=85):
        img = img.copy()
        img.thumbnail((max_side, max_side))
        buf = io.BytesIO()
        img.convert("RGB").save(buf, format="JPEG", quality=quality)
        return base64.b64encode(buf.getvalue()).decode()

    def do_screenshot(self, d, job, alive):
        img = self.grab_screen()
        folder = Path(os.path.expanduser(self.cfg.get("screenshots_folder", str(HOME / "Pictures" / "Lalitha Screenshots"))))
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"Screenshot_{dt.datetime.now():%Y-%m-%d_%H-%M-%S}.png"
        img.save(path)
        self.emit("files", [str(path)])
        self.reply("Screenshot saved in Pictures, Lalitha Screenshots.", job)

    def do_text_grab(self, d, job, alive):
        img = None
        if d["source"] == "clipboard":
            try:
                from PIL import ImageGrab
                img = ImageGrab.grabclipboard()
                if isinstance(img, list):  # copied files
                    from PIL import Image
                    img = Image.open(img[0]) if img else None
            except Exception:
                img = None
            if img is None:
                self.reply("There's no image in the clipboard. Copy a picture first, or ask me to grab text from the screen.", job)
                return
        else:
            img = self.grab_screen()
        self.speaker.say("Reading the text.", wait=False)
        msgs = [{"role": "user", "content": "Transcribe ALL the text in this image exactly as written, keeping the "
                 "line breaks and numbers. Output only the text, nothing else.",
                 "images": [self.img_b64(img, 1600, 90)]}]
        text = self.llm(msgs, temperature=0, vision=True)
        if not alive():
            return
        copy_to_clipboard(text)
        self.last_answer = text
        add_history(self.name, "[text grabbed] " + text)
        self.emit("jarvis", text)
        n = len([x for x in text.splitlines() if x.strip()])
        self.speaker.say(f"Done. I copied {n} line{'s' if n != 1 else ''} of text. Paste it anywhere.", wait=False)

    # ---------- clipboard helper
    def do_clipboard(self, d, job, alive):
        try:
            import pyperclip
            text = (pyperclip.paste() or "").strip()
        except Exception:
            text = ""
        if not text:
            if d["action"] in ("read", "custom", "explain"):
                return self.do_text_grab({"source": "clipboard"}, job, alive)
            self.reply("The clipboard is empty. Copy some text first (Ctrl+C), then ask me again.", job)
            return
        text = text[:6000]
        a = d["action"]
        if a == "read":
            self.reply(text[:800], job)
            return
        prompts = {
            "fix": "Correct the spelling and grammar of this text and make it clear and polite. Keep the same "
                   "language and meaning. Output only the corrected text.",
            "short": "Shorten this text to 2 or 3 short lines keeping the key points. Output only the result.",
            "translate": f"Translate this text to {d.get('lang') or 'English'}"
                         f"{' (Telugu script)' if d.get('lang') == 'telugu' else ''}. Output only the translation.",
            "reply": f"Write a short, warm, polite WhatsApp reply from {self.cfg['your_name']} to this message. "
                     f"About the sender of the reply: {self.cfg['about_me']} Output only the reply.",
            "explain": "Explain what this text means in simple English in 2 or 3 sentences.",
            "custom": f"Do this: \"{d.get('request', '')}\". Output only the result.",
        }
        self.speaker.say("Working on it.", wait=False)
        msgs = [{"role": "system", "content": "You are a careful writing assistant."},
                {"role": "user", "content": prompts[a] + "\n\nTEXT:\n" + text}]
        out = self.llm(msgs, temperature=0.3, private=self.is_private(text)).strip().strip('"')
        if not alive():
            return
        self.last_answer = out
        add_history(self.name, out)
        self.emit("jarvis", out)
        if a in ("explain",):
            self.speaker.say(out, wait=False)
            return
        copy_to_clipboard(out)
        self.emit("sys", "Copied - paste it with Ctrl+V")
        if has_telugu(out) and not self.speaker.has_telugu:
            self.speaker.say("Done, it's copied. The Telugu text is on screen.", wait=False)
        elif len(out) < 220:
            self.speaker.say("Done, it's copied. " + out, wait=False)
        else:
            self.speaker.say("Done, it's copied. Paste it anywhere.", wait=False)

    # ---------- files
    def do_file_find(self, d, job, alive, open_first=False):
        if not self.files.ready:
            self.reply("I'm still scanning your drives for files. Please try again in a few minutes.", job)
            return
        res = self.files.search(d["query"])
        if not res:
            self.reply(f"I couldn't find a file matching {d['query']}.", job)
            return
        self.emit("files", res)
        top = Path(res[0]).name
        if open_first:
            try:
                open_path(res[0])
                self.reply(f"Opening {top}.", job)
                return
            except Exception:
                pass
        more = f" and {len(res) - 1} more" if len(res) > 1 else ""
        self.reply(f"I found {top}{more}. Click Open in the chat to open it.", job)

    # ================================================================ v2.1 skills
    # ---------- phone access
    def do_phone_info(self, d, job, alive):
        ph = getattr(self, "phone", None)
        if not ph:
            self.reply("Phone access is off. Set phone_access to true in my settings.", job)
            return
        self.emit("phone_qr", {"url": ph.url, "pin": ph.pin})
        self.reply(f"On your iPhone, connect to the same Wi-Fi, open Safari and go to {ph.url} . "
                   f"The PIN is {' '.join(ph.pin)}. Then tap Share, Add to Home Screen.", job)
        ips = self.remote_ips() if hasattr(self, "remote_ips") else []
        if ips:
            self.emit("sys", f"Away from home (Tailscale on): http://{ips[0]}:8765")

    # ---------- backup
    def backup_dest(self):
        if self.cfg.get("backup_folder"):
            return Path(os.path.expanduser(self.cfg["backup_folder"])), "your backup folder"
        return features.find_cloud_backup_folder()

    def do_backup(self, d, job, alive):
        dest, where = self.backup_dest()
        path = features.make_backup(DATA_DIR, CONFIG_FILE, dest)
        self.saved["last_backup"] = dt.datetime.now().isoformat(timespec="seconds")
        self.save_state()
        self.emit("files", [str(path)])
        msg = f"Backup saved to {where}: {path.name}."
        if where.startswith("Documents"):
            msg += (" Google Drive for desktop isn't installed, so this copy is only on this PC. Install it "
                    "free from google.com/drive/download and I'll back up there automatically.")
        self.reply(msg, job)

    def do_restore_info(self, d, job, alive):
        dest, where = self.backup_dest()
        items = features.list_backups(dest)[:5]
        if not items:
            self.reply("There are no backups yet. Say: backup now.", job)
            return
        self.emit("restore_list", [str(x) for x in items])
        self.reply(f"Here are your latest backups in {where}. Pick one in the chat panel; I'll ask before replacing anything.", job)

    def restore_from(self, zip_path):
        dest, _ = self.backup_dest()
        features.restore_backup(zip_path, DATA_DIR, CONFIG_FILE, dest)
        self.customers = features.Customers(CUSTOMERS_FILE)
        self.events = features.Events(EVENTS_FILE)
        with self.reminders.lock:
            try:
                self.reminders.items = json.loads(REMINDERS_FILE.read_text(encoding="utf-8"))
            except Exception:
                pass
        log("Restored backup", zip_path)

    def backup_loop(self):
        time.sleep(90)
        while True:
            try:
                hours = float(self.cfg.get("backup_every_hours", 24) or 0)
                last = self.saved.get("last_backup")
                due = hours > 0 and (not last or dt.datetime.now() - dt.datetime.fromisoformat(last)
                                     > dt.timedelta(hours=hours))
                if due:
                    dest, where = self.backup_dest()
                    path = features.make_backup(DATA_DIR, CONFIG_FILE, dest)
                    self.saved["last_backup"] = dt.datetime.now().isoformat(timespec="seconds")
                    self.save_state()
                    log("Automatic backup:", path)
            except Exception as e:
                log("backup error", e)
            time.sleep(1800)

    # ---------- Gmail & Calendar
    def mail_summary(self, limit=5):
        addr, pw = features.secret_get("gmail_address"), features.secret_get("gmail_app_password")
        if not addr or not pw:
            return None
        n, mails = features.gmail_unread(addr, pw, limit)
        if not n:
            return "No unread emails."
        return f"{n} unread email{'s' if n != 1 else ''}. " + "; ".join(
            f"from {f}: {sub}" for f, sub in mails[:limit]) + "."

    def calendar_summary(self, day):
        url = features.secret_get("calendar_ics_url")
        if not url:
            return None
        evs = features.calendar_events(url, day)
        label = "today" if day == dt.date.today() else "tomorrow" if day == dt.date.today() + dt.timedelta(days=1) \
            else features.friendly_date(day)
        if not evs:
            return f"Nothing on your Google Calendar {label}."
        return f"Calendar {label}: " + "; ".join(f"{t} {title}" for t, title in evs[:8]) + "."

    def do_email(self, d, job, alive):
        if not features.internet_ok():
            return self.reply("I can't check email right now, there's no internet.", job)
        try:
            s = self.mail_summary()
        except Exception as e:
            log("gmail", e)
            if "Application-specific password" in str(e) or "AUTHENTICATIONFAILED" in str(e):
                self.emit("connect_google")
                return self.reply("Google won't accept your normal Gmail password here. It needs a special "
                                  "16-letter App Password: open myaccount.google.com/apppasswords, create one named "
                                  "Lalitha, and paste it in the App pass box. Your normal password stays the same.", job)
            return self.reply("Gmail refused the login. Please check the app password in Menu, Connect Gmail.", job)
        if s is None:
            self.emit("connect_google")
            return self.reply("Gmail isn't connected yet. Fill in the form in the chat panel.", job)
        self.reply(s, job)

    def do_calendar(self, d, job, alive):
        if not features.internet_ok():
            return self.reply("I can't read your calendar right now, there's no internet.", job)
        day = dt.date.today() + dt.timedelta(days=1 if d.get("when") == "tomorrow" else 0)
        try:
            s = self.calendar_summary(day)
        except Exception as e:
            log("calendar", e)
            return self.reply("I couldn't read your Google Calendar. Please check the secret address in Menu, Connect Gmail.", job)
        if s is None:
            self.emit("connect_google")
            return self.reply("Google Calendar isn't connected yet. Fill in the form in the chat panel.", job)
        self.reply(s, job)

    # ---------- multi-step agent
    AGENT_TOOLS = {
        "find_files": "search file names on the PC drives. input: words to search",
        "read_file": "read the text of a file (pdf, excel, word, txt). input: full file path",
        "calculate": "exact maths / GST. input: e.g. 18% GST on 25000",
        "customers": "search saved customers. input: name, event or phone (empty = recent)",
        "events": "list upcoming events. input: number of days, e.g. 30",
        "news": "latest news headlines (needs internet). input: topic or empty",
        "write_file": "save text to a file in Documents/Lalitha Agent. input: {\"name\": \"file.txt\", \"text\": \"...\"}",
    }

    def agent_tool(self, name, arg):
        if name == "find_files":
            return "\n".join(self.files.search(str(arg), limit=8)) or "no files found"
        if name == "read_file":
            p = Path(str(arg).strip().strip('"'))
            if not p.exists():
                return "file not found"
            return (extract_text(p) or "(no text could be read)")[:3000]
        if name == "calculate":
            return features.calculate(str(arg)) or "could not calculate that"
        if name == "customers":
            res = self.customers.search(str(arg or ""), limit=8)
            return "\n".join(self.customers.describe(c) for c in res) or "no customers found"
        if name == "events":
            try:
                n = int(re.sub(r"\D", "", str(arg)) or 30)
            except ValueError:
                n = 30
            evs = self.events.all_upcoming(self.customers, days=n)
            return "\n".join(f"{e['title']} {features.friendly_date(e['d'])} {e.get('venue', '')}" for e in evs) or "no events"
        if name == "news":
            if not features.internet_ok():
                return "offline"
            return "\n".join(h["title"] for h in features.news(str(arg) or None, limit=6))
        if name == "write_file":
            if isinstance(arg, str):
                try:
                    arg = json.loads(arg)
                except Exception:
                    arg = {"name": "notes.txt", "text": arg}
            folder = HOME / "Documents" / "Lalitha Agent"
            folder.mkdir(parents=True, exist_ok=True)
            fname = re.sub(r"[^\w .-]", "", str(arg.get("name", "notes.txt"))) or "notes.txt"
            path = folder / fname
            path.write_text(str(arg.get("text", "")), encoding="utf-8")
            self.emit("files", [str(path)])
            return f"saved {path}"
        return "unknown tool"

    def do_agent(self, d, job, alive):
        task = d["task"]
        agent_private = self.is_private(task) or bool(re.search(r"\b(customers?|events?|bookings?|files?|documents?)\b",
                                                                task.lower()))
        fast = (not agent_private) and self.online_ready()
        self.speaker.say("Working on it step by step." + ("" if fast else " This can take a few minutes on this PC."),
                         wait=False)
        tools = "\n".join(f"- {k}: {v}" for k, v in self.AGENT_TOOLS.items())
        sysmsg = (f"You are {self.name}, an assistant that completes tasks step by step using tools.\n"
                  f"Tools:\n{tools}\n"
                  "Reply ONLY with JSON. To use a tool: {\"thought\": \"...\", \"tool\": \"name\", \"input\": \"...\"}. "
                  "When finished: {\"final\": \"short answer for the user\"}. Use at most 6 steps. "
                  "Use Indian rupee format like ₹13,500.")
        msgs = [{"role": "system", "content": sysmsg}, {"role": "user", "content": task}]
        for step in range(1, 7):
            if not alive():
                return
            raw = self.llm(msgs, temperature=0.2, fmt="json", private=agent_private)
            try:
                act = json.loads(raw)
            except Exception:
                act = {"final": raw}
            if act.get("final"):
                return self.reply(str(act["final"]), job)
            tool, arg = act.get("tool", ""), act.get("input", "")
            self.emit("sys", f"Step {step}: {act.get('thought', '')[:120]} -> {tool}")
            try:
                result = self.agent_tool(tool, arg)
            except Exception as e:
                result = f"error: {e}"
            msgs.append({"role": "assistant", "content": raw})
            msgs.append({"role": "user", "content": f"Tool result:\n{str(result)[:3000]}\nContinue. Reply with JSON."})
        msgs.append({"role": "user", "content": "Stop using tools now and give the final answer as JSON."})
        raw = self.llm(msgs, temperature=0.2, fmt="json", private=agent_private)
        try:
            final = json.loads(raw).get("final") or raw
        except Exception:
            final = raw
        self.reply(str(final), job)

    # ---------- startup
    def startup_checks(self):
        names = None
        for _ in range(30):
            try:
                names = self.ollama.models()
                break
            except Exception:
                time.sleep(4)
        if names is None:
            self.notify("I can't reach Ollama. Open the Ollama app, then restart me.")
            return
        missing = [m for m in {self.cfg["chat_model"], self.cfg["vision_model"], self.cfg["embed_model"]}
                   if not self.ollama.has_model(m, names)]
        if missing:
            self.notify("Missing AI models. In PowerShell run: " + " ; ".join(f"ollama pull {m}" for m in missing))
        try:
            if self.docs.needs_update() and self.ollama.has_model(self.cfg["embed_model"], names):
                self.docs.rebuild()
        except Exception as e:
            log("doc index error", e)

    def run(self):
        threading.Thread(target=self.worker, daemon=True, name="worker").start()
        threading.Thread(target=self.startup_checks, daemon=True, name="checks").start()

        def boot():
            try:
                self.load_whisper()
            except Exception as e:
                log("Speech model failed", e, traceback.format_exc())
                self.notify("Speech model failed to load. Run install.bat again.")
                return
            self.listener = Listener(self)
            threading.Thread(target=self.listener.run, daemon=True, name="listener").start()
            self.set_status("idle")
            wake = self.cfg.get("wake_phrase", "Hey Jarvis")
            self.emit("sys", f"Systems online. Say \"{wake}\" or type below.")
            if self.cfg.get("greet_on_start", True):
                line = (self.cfg.get("startup_line") or "{name} is ready.").format(
                    name=self.cfg.get("your_name", ""), assistant=self.name)
                for _ in range(40):  # wait up to ~10 s for the new voice to load
                    if self.speaker.en_status != "loading":
                        break
                    time.sleep(0.25)
                chime("wake")
                self.speaker.say(line, wait=False)
            threading.Thread(target=self.briefing_loop, daemon=True, name="briefing").start()
            threading.Thread(target=self.system_monitor, daemon=True, name="monitor").start()
            threading.Thread(target=self.backup_loop, daemon=True, name="backup").start()
            threading.Thread(target=self.memory_loop, daemon=True, name="memory").start()
            try:
                jarvis_plus.setup(log, DATA_DIR)
                self.plus_init()
            except Exception as e:
                log("JARVIS powers init", e, traceback.format_exc())
            try:
                jarvis_more.setup(log, DATA_DIR, APP_DIR, {
                    "classify": classify, "normalize": normalize, "extract_text": extract_text,
                    "copy_to_clipboard": copy_to_clipboard, "parse_time_phrase": parse_time_phrase,
                    "say_when": say_when, "open_path": open_path})
                self.more_init()
                self.control_init()
            except Exception as e:
                log("v3.1 powers init", e, traceback.format_exc())

        threading.Thread(target=boot, daemon=True, name="boot").start()
        self.phone = None
        if self.cfg.get("phone_access", True):
            try:
                from phone import PhoneServer
                ph = PhoneServer(self, APP_DIR, VERSION)
                ph.start()
                self.phone = ph
                log("Phone access:", ph.url, "PIN", ph.pin)
            except Exception as e:
                log("Phone access failed", e)
        self.alexa_link = None
        if self.cfg.get("alexa_skill", True):
            try:
                import alexa_link
                al = alexa_link.AlexaLink(self, log)
                al.start()
                self.alexa_link = al
                mp = APP_DIR / "alexa_skill_model.json"
                if not mp.exists():
                    mp.write_text(json.dumps(alexa_link.SKILL_MODEL, indent=2), encoding="utf-8")
            except Exception as e:
                log("Alexa link failed", e)
        ui = None
        if self.cfg.get("show_widget", True):
            try:
                from ui import JarvisUI
                ui = JarvisUI(self, DATA_DIR, VERSION)
                self.ui = ui
            except Exception as e:
                log("Widget failed to start", e, traceback.format_exc())
        if ui and not plat.IS_WIN:
            self.set_status("starting")
            ui.run()
        elif ui:
            run_tray(self, detached=True)
            self.set_status("starting")
            ui.run()
        else:
            run_tray(self)


# --------------------------------------------------------------------------- microphone + wake word
OWW_FILES = ["melspectrogram.onnx", "embedding_model.onnx", "hey_jarvis_v0.1.onnx"]
OWW_URL = "https://github.com/dscripka/openWakeWord/releases/download/v0.5.1/"


def oww_model_dir():
    import openwakeword
    d = Path(openwakeword.__file__).resolve().parent / "resources" / "models"
    d.mkdir(parents=True, exist_ok=True)
    return d


def ensure_wakeword_files(verbose=False):
    """Download only the 3 small files 'Hey Jarvis' needs (with retries)."""
    d = oww_model_dir()
    for name in OWW_FILES:
        target = d / name
        if target.exists() and target.stat().st_size > 10000:
            continue
        last = None
        for attempt in range(1, 6):
            try:
                if verbose:
                    print(f"     downloading {name} (try {attempt}) ...", flush=True)
                r = requests.get(OWW_URL + name, timeout=(30, 120))
                r.raise_for_status()
                tmp = target.with_suffix(".part")
                tmp.write_bytes(r.content)
                tmp.replace(target)
                last = None
                break
            except Exception as e:
                last = e
                time.sleep(3 * attempt)
        if last:
            raise RuntimeError(
                f"Could not download {name}: {last}\n"
                f"Open this link in Chrome:  {OWW_URL + name}\n"
                f"and save the file into:    {d}")
    return d / "hey_jarvis_v0.1.onnx"


class Listener:
    RATE, FRAME = 16000, 1280  # 80 ms frames

    def __init__(self, app: Jarvis):
        self.app = app
        cfg = app.cfg
        self.threshold = float(cfg.get("wake_threshold", 0.5))
        self.max_secs = float(cfg.get("listen_seconds_max", 12))
        self.silence = float(cfg.get("silence_seconds", 1.0))
        self.noise = deque(maxlen=150)
        self.last_wake = 0.0
        self.buf, self.start, self.heard, self.last_voice, self.voiced = [], 0.0, False, 0.0, 0
        self.oww = None
        self.level = 0.0
        self._req = False
        self._followup_req = False
        self.followup = False
        self.dictation = False
        self.raw, self.raw_until = None, 0
        self.mute_until = 0.0
        self._diag = [time.time(), 0.0, 0, 0.0]  # start, rms sum, frames, best score

    def request(self, followup=False):
        """Start listening now (safe to call from any thread)."""
        self._followup_req = followup
        self._req = True

    def start_dictation(self):
        self.dictation = True
        self.dbuf, self.dvoiced, self.dheard, self.dlast = [], 0, False, time.time()
        self.app.state = "dictation"
        self.app.set_status("listening")
        chime("wake")

    def stop_dictation(self):
        self.dictation = False
        if self.app.state == "dictation":
            self.app.state = "idle"
            self.app.set_status("idle")

    def record_raw(self, seconds):
        """Record N seconds straight from the mic (used to learn your voice)."""
        self.raw = []
        self.raw_until = time.time() + seconds
        chime("wake")
        while time.time() < self.raw_until + 0.5:
            time.sleep(0.1)
        audio = np.concatenate(self.raw) if self.raw else np.zeros(16000, dtype=np.int16)
        self.raw, self.raw_until = None, 0
        chime("cancel")
        return audio

    def load_wakeword(self):
        from openwakeword.model import Model
        path = ensure_wakeword_files()
        custom = self.app.cfg.get("wake_model") or ""
        if not custom:
            found = sorted((APP_DIR / "wake").glob("*.onnx")) if (APP_DIR / "wake").exists() else []
            if found:
                custom = str(found[0])
                name = found[0].stem.split("_v")[0].replace("_", " ").title()
                self.app.cfg["wake_phrase"] = name
        if custom and Path(custom).exists():
            path = Path(custom)
            log("Using custom wake word", path)
        self.oww = Model(wakeword_models=[str(path)], inference_framework="onnx")

    def start_recording(self, followup=False):
        if self.app.paused and not followup:
            self.app.paused = False
        self.followup = followup
        if not followup:
            self.app.speaker.stop()
            chime("wake")
        self.buf, self.start, self.heard, self.voiced = [], time.time(), False, 0
        self.last_wake = time.time()
        self.app.state = "recording"
        self.app.set_status("listening")
        if self.oww:
            self.oww.reset()

    def finish(self):
        if self.followup and self.voiced < 4:   # nobody spoke after the answer: quietly stop listening
            self.followup = False
            self.app.state = "idle"
            self.app.set_status("idle")
            return
        # Noisy room: even if the loudness check heard nothing clear, let the speech model decide.
        if self.voiced >= 3 or (self.buf and len(self.buf) * self.FRAME / self.RATE >= 2.0):
            audio = np.concatenate(self.buf)
            log(f"Heard {len(audio) / self.RATE:.1f}s after wake (voiced frames {self.voiced})")
            self.app.submit(audio=audio)
        else:
            chime("cancel")
            self.app.state = "idle"
            self.app.set_status("idle")

    def process(self, frame):
        if getattr(self.app, "call_rec", None) is not None:
            self.app.call_frame(frame)
        if getattr(self.app, "_audio_live", False):
            self.app.feed_audio(frame)
        rms = float(np.sqrt(np.mean(frame.astype(np.float32) ** 2)))
        self.level = min(1.0, rms / 2500.0)
        app = self.app
        if self.raw is not None and time.time() < self.raw_until:
            self.raw.append(frame)
            return
        if self._req:
            self._req = False
            self.start_recording(followup=self._followup_req)
            return
        if self.dictation:
            now = time.time()
            floor = float(np.percentile(self.noise, 20)) if len(self.noise) >= 10 else 150.0
            self.dbuf.append(frame)
            if rms > max(floor * 1.6, 250.0):
                self.dheard, self.dlast = True, now
                self.dvoiced += 1
            seg = len(self.dbuf) * self.FRAME / self.RATE
            if (self.dheard and now - self.dlast > 0.8 and self.dvoiced >= 3) or seg > 15:
                if self.dvoiced >= 3:
                    app.submit_dictation(np.concatenate(self.dbuf))
                self.dbuf, self.dvoiced, self.dheard = [], 0, False
            elif not self.dheard and seg > 3:
                self.dbuf = self.dbuf[-10:]
            return
        if app.state in ("idle", "busy"):
            if app.paused or time.time() < self.mute_until:
                return
            if app.state == "idle" and not app.speaker.speaking:
                self.noise.append(rms)
            scores = self.oww.predict(frame)
            best = max(scores.values()) if scores else 0.0
            dg = self._diag
            dg[1] += rms
            dg[2] += 1
            dg[3] = max(dg[3], best)
            if time.time() - dg[0] > 60:
                log(f"Mic check: average level {dg[1] / max(1, dg[2]):.0f}, best wake score {dg[3]:.2f} "
                    f"(needs {self.threshold})")
                self._diag = [time.time(), 0.0, 0, 0.0]
            if scores and max(scores.values()) >= self.threshold and time.time() - self.last_wake > 1.5:
                log("Wake word heard", round(max(scores.values()), 2))
                self.start_recording()
        elif app.state == "recording":
            now = time.time()
            self.buf.append(frame)
            elapsed = now - self.start
            # background level = quiet moments of the room (works with fans / TV / loud mics)
            floor = float(np.percentile(self.noise, 20)) if len(self.noise) >= 10 else 150.0
            if elapsed > 0.35 and rms > max(floor * 1.6, 250.0):
                self.heard, self.last_voice = True, now
                self.voiced += 1
            if (self.heard and now - self.last_voice > self.silence and self.voiced >= 3) \
                    or elapsed > self.max_secs or (not self.heard and elapsed > (5 if self.followup else 6)):
                self.finish()

    def run(self):
        import sounddevice as sd
        try:
            self.load_wakeword()
        except Exception as e:
            log("Wake word failed", e, traceback.format_exc())
            self.app.notify("Wake word model failed to load. Run install.bat again.")
            return
        log("Listening for", self.app.cfg.get("wake_phrase", "Hey Jarvis"))
        while not self.app.quitting:
            try:
                with sd.InputStream(samplerate=self.RATE, channels=1, dtype="int16",
                                    blocksize=self.FRAME, device=self.app.cfg.get("mic_device")) as stream:
                    while not self.app.quitting:
                        data, _ = stream.read(self.FRAME)
                        self.process(data[:, 0].copy())
            except Exception as e:
                log("Microphone error", e)
                self.app.notify("I can't use the microphone. Check that one is connected.")
                time.sleep(10)


# --------------------------------------------------------------------------- tray icon
_logo_cache = {}


def logo_disc(size):
    """Round-cropped logo (or None)."""
    if not LOGO_FILE.exists():
        return None
    if size in _logo_cache:
        return _logo_cache[size]
    try:
        from PIL import Image, ImageDraw, ImageOps
        src = Image.open(LOGO_FILE).convert("RGBA")
        bg = Image.new("RGBA", src.size, (255, 255, 255, 255))
        bg.alpha_composite(src)
        img = ImageOps.fit(bg, (size * 4, size * 4), Image.LANCZOS)
        mask = Image.new("L", img.size, 0)
        ImageDraw.Draw(mask).ellipse((0, 0, img.size[0] - 1, img.size[1] - 1), fill=255)
        img.putalpha(mask)
        img = img.resize((size, size), Image.LANCZOS)
        _logo_cache[size] = img
        return img
    except Exception as e:
        log("logo error", e)
        return None


def make_icon(color=(37, 99, 235), size=64):
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    lg = logo_disc(size - 12)
    if lg is not None:
        d.ellipse((1, 1, size - 1, size - 1), fill=color + (255,))
        img.alpha_composite(lg, (6, 6))
        return img
    d.ellipse((2, 2, size - 2, size - 2), fill=(15, 23, 42, 255))
    d.ellipse((8, 8, size - 8, size - 8), outline=color + (255,), width=5)
    c = size // 2
    d.ellipse((c - 9, c - 9, c + 9, c + 9), fill=color + (255,))
    return img


def run_tray(app: Jarvis, detached=False):
    import pystray
    from pystray import MenuItem as Item

    def talk(icon, item):
        if app.listener:
            app.listener.request()

    def toggle_pause(icon, item):
        app.paused = not app.paused
        app.set_status("paused" if app.paused else "idle")

    def toggle_mute(icon, item):
        app.speaker.muted = not app.speaker.muted
        if app.speaker.muted:
            app.speaker.stop()

    def opener(path):
        def _o(icon, item):
            p = Path(path)
            if p.suffix and not p.exists():
                p.touch()
            elif not p.suffix:
                p.mkdir(parents=True, exist_ok=True)
            open_path(str(p))
        return _o

    def update_docs(icon, item):
        app.submit(text="update my documents")

    def quit_app(icon, item):
        app.quitting = True
        icon.stop()
        os._exit(0)

    menu = pystray.Menu(
        Item("Talk now", talk, default=not detached),
        Item("Show chat widget", lambda i, _: app.emit("show"), default=detached, visible=detached),
        Item("Pause listening", toggle_pause, checked=lambda i: app.paused),
        Item("Mute my voice", toggle_mute, checked=lambda i: app.speaker.muted),
        pystray.Menu.SEPARATOR,
        Item("Open notes", opener(NOTES_FILE)),
        Item("Open chat history", opener(HISTORY_FILE)),
        Item("Open WhatsApp drafts", opener(DRAFTS_FILE)),
        Item("Customers", lambda i, _: (app.emit("tab", "customers"), app.emit("show")), visible=detached),
        Item("Events", lambda i, _: (app.emit("tab", "events"), app.emit("show")), visible=detached),
        Item("Open price list", opener(PRICE_FILE)),
        Item("Open quotations folder", opener(Path(os.path.expanduser(app.cfg.get("quotations_folder", ""))))),
        Item("Open docs folder", opener(app.docs.folder)),
        Item("Re-read documents", update_docs),
        pystray.Menu.SEPARATOR,
        Item("Phone access (address and PIN)", lambda i, _: app.submit(text="phone access")),
        Item("Backup now", lambda i, _: app.submit(text="backup now")),
        Item("Settings (config.json)", opener(CONFIG_FILE)),
        Item("Open log", opener(LOG_FILE)),
        Item(f"Version {VERSION}", None, enabled=False),
        Item(f"Quit {app.name}", quit_app),
    )
    app.tray = pystray.Icon(app.name, make_icon(), f"{app.name} - starting", menu)
    if detached:
        app.tray.run_detached()
    else:
        app.tray.run()


# --------------------------------------------------------------------------- main
def single_instance():
    if not plat.single_instance():
        log("Already running.")
        sys.exit(0)


def use_shared_folder(cfg):
    """Keep customers, events, chats, memory and notes in a synced folder shared by the PC and the Mac."""
    global CUSTOMERS_FILE, EVENTS_FILE, PRICE_FILE, NOTES_FILE, SHARED_DIR
    folder = (cfg.get("shared_folder") or "").strip()
    if not folder:
        SHARED_DIR = DATA_DIR
        return
    d = Path(os.path.expanduser(folder))
    d.mkdir(parents=True, exist_ok=True)
    import shutil
    for name in ("customers.json", "events.json", "price_list.csv", "notes.txt", "memory.json"):
        if (DATA_DIR / name).exists() and not (d / name).exists():
            shutil.copy2(DATA_DIR / name, d / name)
    if (DATA_DIR / "chats").exists() and not (d / "chats").exists():
        shutil.copytree(DATA_DIR / "chats", d / "chats")
    CUSTOMERS_FILE, EVENTS_FILE = d / "customers.json", d / "events.json"
    PRICE_FILE, NOTES_FILE = d / "price_list.csv", d / "notes.txt"
    SHARED_DIR = d
    log("Shared folder:", d)


SHARED_DIR = DATA_DIR


def main():
    log(f"===== Lalitha {VERSION} starting =====")
    single_instance()
    cfg = load_config()
    use_shared_folder(cfg)
    Jarvis(cfg).run()


if __name__ == "__main__":
    main()
