"""
Lalitha 3.1 - more powers.
Telugu voice commands, live translator, call notes, photo search, decor ideas, Instagram posts, document reader,
intruder alert, night watch, diagnostics, mission mode, personality and banter, wake-up protocol, market prices,
voice-only browsing (chained commands), emergency protocol, team job sheets, daily business report,
competitor watch, place reminders, voice notes, bill scanner, Apple Watch shortcut, birthday wishes,
billing app link, power monitor, voice-signed commands, phone push alerts (ntfy).
Every power is optional; if a part is missing she explains how to turn it on.
"""
import datetime as dt
import difflib
import hashlib
import html as htmlmod
import json
import os
import random
import re
import secrets
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np

import features
import plat

LOG = print
DATA = None
APP = None
H = SimpleNamespace()   # helpers from jarvis.py: classify, extract_text, copy_to_clipboard, parse_time_phrase, ...

PHOTO_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
DOC_EXTS = {".pdf", ".docx", ".txt", ".md", ".xlsx", ".csv"}
ORD = {"first": 1, "1st": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3, "fourth": 4, "4th": 4, "fifth": 5,
       "5th": 5, "sixth": 6, "6th": 6, "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10, "last": -1}
LANGS = {"telugu": "te", "hindi": "hi", "english": "en", "tamil": "ta", "kannada": "kn"}
LANG_NAMES = {"te": "Telugu", "hi": "Hindi", "en": "English", "ta": "Tamil", "kn": "Kannada"}


def setup(log, data_dir, app_dir, helpers):
    global LOG, DATA, APP
    LOG, DATA, APP = log, Path(data_dir), Path(app_dir)
    for k, v in helpers.items():
        setattr(H, k, v)


def jload(name, default):
    try:
        return json.loads((DATA / name).read_text(encoding="utf-8"))
    except Exception:
        return default


def jsave(name, obj):
    p = DATA / name
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    tmp.replace(p)


def inr(x):
    try:
        return features.inr(x)
    except Exception:
        return f"₹{x:,.0f}"


def ascii_only(s):
    s = str(s).replace("₹", "Rs ")
    return s.encode("latin-1", "ignore").decode("latin-1")


def fmt_day(d):
    try:
        return features.friendly_date(d)
    except Exception:
        return d.strftime("%a %d %b")


def read_clipboard():
    try:
        import pyperclip
        return pyperclip.paste()
    except Exception:
        return None


def parse_json(text):
    """Pull the first JSON object/array out of an AI answer."""
    if not text:
        return None
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M)
    for a, b in (("{", "}"), ("[", "]")):
        i, j = text.find(a), text.rfind(b)
        if i != -1 and j > i:
            try:
                return json.loads(text[i:j + 1])
            except Exception:
                continue
    return None


def ordinal(word):
    word = (word or "").strip()
    if word.isdigit():
        return int(word)
    return ORD.get(word)


def dated_dir(base, name):
    p = Path(os.path.expanduser(base)) / name
    p.mkdir(parents=True, exist_ok=True)
    return p


def html_text(raw):
    raw = re.sub(r"(?is)<(script|style|noscript|svg).*?</\1>", " ", raw)
    raw = re.sub(r"(?s)<[^>]+>", "\n", raw)
    lines = [re.sub(r"\s+", " ", htmlmod.unescape(x)).strip() for x in raw.split("\n")]
    return "\n".join(x for x in lines if len(x) > 2)


UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124.0 Safari/537.36", "Accept-Language": "en-IN,en;q=0.9"}


# =================================================================== command recognition
CHAIN_SPLIT = re.compile(r"\s*(?:,|;)\s*(?:and\s+)?(?:then\s+)?|\s+(?:and\s+)?then\s+|\s+and\s+(?=(?:open|search|click|"
                         r"scroll|press|type|go|close|play|lock|take|show|read|summari[sz]e)\b)", re.I)
ACTION_START = re.compile(r"^(?:please\s+)?(open|search|google|click|double click|right click|scroll|press|type|go|close|"
                          r"play|pause|lock|take|show|read|summari[sz]e|switch|turn|set|start|stop|new tab|zoom|"
                          r"select|copy|paste|refresh|reload|minimi[sz]e|maximi[sz]e|volume|mute)\b", re.I)


def classify_more(t, raw):
    """Return (intent, data) for v3.1 commands, or None. t = normalized lowercase text."""
    # ---- chained commands: "open chrome, search vizag decor, then open the second result"
    body = re.sub(r"^\W*((hey|ok|okay)\s+)?(jarvis|lalitha)\W*", "", raw.strip(), flags=re.I)
    parts = [p.strip(" .") for p in CHAIN_SPLIT.split(body) if p and p.strip(" .")]
    if len(parts) >= 2 and all(ACTION_START.match(p) for p in parts):
        return "chain", {"steps": parts}
    # ---- play on YouTube: "play national anthem on youtube", "play arijit singh songs", "youtube telugu melodies"
    m = re.match(r"^(?:please )?(?:play|put on|start|open)(?: the| me| some)? (.+?) (?:on|in|from) (?:the )?you ?tube$", t) or \
        re.match(r"^(?:please )?you ?tube (?:play )?(.+)$", t) or \
        re.match(r"^(?:please )?(?:play|put on)(?: the| me| some)? (.+? (?:song|songs|video|videos|anthem|music|melod(?:y|ies)|"
                 r"bhajans?|keerthanas?|movie trailer|trailer))$", t)
    if m and not re.search(r"\b(echo|alexa)\b", t) and not re.fullmatch(r"(some )?music|my music|songs", m.group(1)):
        return "youtube_play", {"query": m.group(1)}
    # ---- Alexa / Echo Show
    if re.search(r"\b(repeat|say it again|tell her again|try again) to alexa\b|\balexa (didn'?t|did not) (hear|get|understand)\b|"
                 r"\btell alexa again\b", t):
        return "alexa_retry", {}
    if re.search(r"\b(alexa|echo) (skill )?(setup|set up)\b|\b(connect|link) (you |lalitha )?(to|with) (alexa|(the )?echo( show)?)\b|"
                 r"\bset ?up (the )?(alexa skill|echo show)\b", t):
        return "alexa_setup", {}
    m = re.match(r"^(?:make an |do an )?announce(?:ment)?[:,]?\s+(.+)$", t)
    if m:
        return "alexa", {"text": "announce " + m.group(1)}
    m = re.match(r"^(?:set )?(?:the )?(?:echo|alexa)(?: show)? volume (?:to )?(\d{1,2})$", t)
    if m:
        return "alexa", {"text": "volume " + m.group(1)}
    m = re.match(r"^play (.+?) on (?:the )?(?:echo|alexa)(?: show)?$", t)
    if m:
        return "alexa", {"text": "play " + m.group(1)}
    if re.fullmatch(r"(stop|pause) (the )?(echo|alexa)( show)?", t):
        return "alexa", {"text": "stop"}
    if re.search(r"\b(show|put|open) (the |my )?(dashboard|hud|lalitha) on (the )?(echo|alexa)( show)?\b", t):
        return "alexa", {"text": "ask my lalitha to show my dashboard"}
    if re.search(r"\b(echo|alexa) alerts (on|off)\b", t):
        return "echo_alerts", {"on": t.rstrip().endswith("on")}
    # ---- banter / personality
    if re.fullmatch(r"(are )?you (there|up|awake|online|around|with me)|you there|wake up|wake up daddy'?s home|"
                    r"status report|how are you( doing)?|how are you today|miss me|did you miss me|you'?re fired|"
                    r"good (girl|job|work)|well done|nice work|thank you|thanks|thanks a lot|i love you|"
                    r"who are you|who made you|are you smart|tell me a joke|say something", t):
        return "banter", {"text": t}
    m = re.match(r"^(?:please )?(?:call|address) me (?:as )?(sir|boss|madam|bhargav|by my name|my name|.{2,20})$", t)
    if m:
        return "address_as", {"name": m.group(1)}
    m = re.search(r"\bpersonality (witty|funny|normal|plain|serious|formal)\b|\b(be|stop being) (witty|funny|serious|sarcastic)\b", t)
    if m:
        w = m.group(0)
        witty = bool(re.search(r"witty|funny|sarcastic", w)) and "stop" not in w
        return "personality", {"witty": witty}
    # ---- voice-signed commands
    m = re.match(r"^(?:set|change|make) (?:my |the )?(?:security|secret|voice) pin (?:to |as )?([\d ]{4,12})$", t)
    if m:
        return "set_pin", {"pin": re.sub(r"\D", "", m.group(1))}
    if re.search(r"\b(voice sign(ing|ed)?|secure commands?|security check) (on|off)\b", t):
        return "sign_mode", {"on": t.rstrip().endswith("on")}
    # ---- Telugu voice commands
    if re.search(r"\btelugu (voice|commands?|listening)( mode)? (on|off)\b|\b(listen|understand) (to )?telugu\b|"
                 r"\b(stop|don't) (listening|understanding) (in |to )?telugu\b", t):
        return "telugu_voice", {"on": not re.search(r"\b(off|stop|don't)\b", t)}
    # ---- live translator
    m = re.search(r"\b(?:translator|interpreter|translation) (?:mode )?(?:on|start)?(?:\s*(?:to|for|in) (telugu|hindi|tamil|kannada))?\b", t)
    if re.search(r"\b(stop|end|close|exit|turn off) (the )?(translator|interpreter|translation)( mode)?\b|"
                 r"\b(translator|interpreter|translation) (mode )?off\b", t):
        return "translator", {"on": False}
    if re.search(r"\b(start|turn on|open|begin) (the )?(live )?(translator|interpreter|translation)( mode)?\b|"
                 r"\b(translator|interpreter) (mode )?(on|start)\b|\blive translat", t):
        lm = re.search(r"\b(telugu|hindi|tamil|kannada)\b", t)
        return "translator", {"on": True, "lang": LANGS[lm.group(1)] if lm else "te"}
    m = re.match(r"^(?:how do (?:you|i) say|say|translate) ['\"]?(.+?)['\"]? (?:in|to|into) (telugu|hindi|english|tamil|kannada)$", t)
    if m and "copied" not in t:
        src = re.sub(r"(?i)^.*?(?:how do (?:you|i) say|say|translate)\s+", "", raw.strip())
        src = re.sub(r"(?i)\s+(?:in|to|into)\s+(telugu|hindi|english|tamil|kannada)\W*$", "", src).strip(" '\"")
        return "translate_text", {"text": src or m.group(1), "lang": LANGS[m.group(2)]}
    # ---- call assistant
    if re.search(r"\b(start|begin|take|turn on) (the )?(call|meeting|phone) (notes|assistant|recording)\b|"
                 r"\bcall (notes|assistant) (on|start)\b|\blisten to (this|the|my) (call|meeting)\b", t):
        return "call_notes", {"on": True}
    if re.search(r"\b(stop|end|finish|turn off) (the )?(call|meeting|phone) (notes|assistant|recording)\b|"
                 r"\bcall (notes|assistant) (off|stop)\b|\b(the )?call (is )?(over|done|ended|finished)\b", t):
        return "call_notes", {"on": False}
    # ---- photo search
    if re.search(r"\b(index|scan|learn|update) (all )?(my )?(photos|pictures|images|photo library)\b|\bphoto search status\b", t):
        return "photo_index", {}
    m = re.match(r"^(?:add|use) (?:the )?photo folder (.+)$", raw.strip(), flags=re.I) or \
        re.match(r"^(?:add|use) (?:the )?folder (.+?) (?:for|to) (?:my )?photos$", raw.strip(), flags=re.I)
    if m:
        return "photo_folder", {"path": m.group(1).strip(" '\"")}
    m = re.match(r"^(?:find|show|search|search for|get|open) (?:me )?(?:all |the |my )?(?:photos?|pictures?|pics|images?) "
                 r"(?:of |with |from |showing |where |that have )?(.+)$", t) or \
        re.match(r"^(?:find|show|search|get) (?:me )?(?:all |the |my )?(.+?) (?:photos?|pictures?|pics|images?)$", t)
    if m and not re.search(r"\b(copied|screen|screenshot)\b", t):
        return "photo_search", {"query": m.group(1).strip()}
    # ---- Instagram post
    m = re.search(r"\b(?:instagram|insta|ig) (?:post|caption|reel caption)s?\b(?: (?:for|about|from|of|with) (.+))?", t) or \
        re.search(r"\b(?:make|create|write) (?:an? )?(?:instagram|insta) post\b(?: (?:for|about|from|of|with) (.+))?", t)
    if m:
        return "instagram", {"query": (m.group(1) or "").strip()}
    # ---- decor ideas
    m = re.search(r"\b(?:decor|decoration|theme|stage|backdrop|mandap|setup) ideas?\b(?: (?:for|on|about|with))?\s*(.*)$", t) or \
        re.search(r"\b(?:give me|suggest|plan) (?:a |some )?(?:decor|decoration|theme)\b(?: (?:for|on|about))?\s*(.*)$", t)
    if m:
        return "decor", {"brief": raw.strip()}
    # ---- document reader
    m = re.match(r"^(?:please )?(?:explain|read|check|review|summari[sz]e|analy[sz]e|go through)( .{0,60}?)? "
                 r"(document|doc|agreement|contract|pdf|file|terms|policy|lease|letter|mou|quotation|proposal)s?\b(.*)$", t)
    if m and not re.search(r"\bcopied text\b", t):
        return "doc_read", {"query": ((m.group(1) or "") + " " + m.group(2) + " " + m.group(3)).strip(" ."), "raw": raw.strip()}
    if re.match(r"^(?:in|from) (?:the|this) (?:document|agreement|contract|pdf)\b|^(?:what|does|is there|are there|who|when|how much)"
                r".*\b(?:the|this) (?:document|agreement|contract|pdf|clause)\b|^ask (?:the )?(?:document|doc|agreement|contract)\b", t):
        return "doc_followup", {"question": raw.strip()}
    # ---- security: intruder, night watch, diagnostics, emergency
    if re.search(r"\bintruder (alert|alerts|mode|detection)( mode)? (on|off)\b|\b(start|stop|enable|disable) intruder", t):
        return "intruder_mode", {"on": bool(re.search(r"\b(on|start|enable)\b", t))}
    if re.search(r"\bnight ?watch( mode)? (on|off)\b|\b(start|stop|enable|disable) (the )?night ?watch\b|"
                 r"\b(guard|watch) (the )?(house|home|room|shop) (tonight|now)?\b|\bhouse guard (on|off)\b", t):
        return "night_watch", {"on": not re.search(r"\b(off|stop|disable)\b", t)}
    if re.search(r"\b(run|start|do) (a |the )?(full )?(diagnostics?|system check|security scan|threat scan|systems? scan)\b|"
                 r"^diagnostics$|\bthreat (scan|assessment|level)\b|\bsecurity (scan|check|status)\b", t):
        return "diagnostics", {}
    if re.search(r"\b(emergency protocol|emergency alert|send (an )?emergency|i need help now|sos)\b", t) and \
            not re.search(r"\bcontact", t):
        return "emergency", {}
    m = re.match(r"^(?:add|save) (?:an? )?emergency contact (.+)$", raw.strip(), flags=re.I)
    if m:
        return "emergency_contact", {"text": m.group(1)}
    if re.search(r"\b(list|show|who are) (my )?emergency contacts\b", t):
        return "emergency_contact", {"list": True}
    if re.search(r"\b(cancel|stop) (the )?emergency\b|\bfalse alarm\b|\bi'?m (ok|okay|safe|fine)\b", t):
        return "emergency_cancel", {}
    # ---- phone push alerts
    if re.search(r"\b(phone|iphone|push) (alerts?|notifications?) (setup|set up|on|off|test)\b|\bset ?up (phone|iphone|push) alerts\b|"
                 r"\btest (phone|push) alert\b", t):
        return "push_setup", {"off": " off" in f" {t}"}
    if re.search(r"\b(away from home|remote access|use you (from )?anywhere|access from anywhere|tailscale)\b", t):
        return "remote_info", {}
    # ---- mission mode
    m = re.match(r"^(?:prepare|get ready|prep|suit up) (?:me )?for (?:the )?(.+?)(?: event| function| wedding)?$", t) or \
        re.match(r"^mission(?: mode)?(?: for)? (?:the )?(.+)$", t) or \
        re.match(r"^(?:start|begin|activate) mission (?:for )?(?:the )?(.+)$", t)
    if m and not re.search(r"\b(bed|sleep|tomorrow morning)\b", t):
        return "mission", {"query": m.group(1)}
    # ---- wake-up protocol schedule
    m = re.search(r"\bwake ?up protocol\b.*?\b(?:at|for) (\d{1,2})(?::|\.| )?(\d{2})? ?(am|pm)?", t)
    if m:
        h, mi, ap = int(m.group(1)), int(m.group(2) or 0), m.group(3)
        if ap == "pm" and h < 12:
            h += 12
        return "wakeup_schedule", {"time": f"{h:02d}:{mi:02d}"}
    if re.search(r"\b(wake ?up protocol) (off|cancel|stop)\b|\b(cancel|stop) (the )?wake ?up protocol\b", t):
        return "wakeup_schedule", {"time": ""}
    # ---- market and prices
    if re.search(r"\b(gold|silver) (rate|price)s?\b|\b(rate|price) of (gold|silver)\b|\bmarket (update|prices|report)\b|"
                 r"\b(flower|market) prices\b", t):
        return "market", {"text": t}
    m = re.match(r"^(?:today'?s )?([a-z][a-z ]{2,30}?) (?:price|rate) (?:is |today is |today )?(?:₹|rs\.? ?|rupees )?(\d[\d,]*(?:\.\d+)?)"
                 r"(?: (?:rupees|rs))?(?: (?:a|per) ([a-z ]+))?$", t)
    if m and not re.search(r"\b(gold|silver|set|what)\b", m.group(1)):
        return "market_log", {"item": m.group(1).strip(), "price": float(m.group(2).replace(",", "")),
                              "unit": (m.group(3) or "").strip()}
    # ---- web search by voice ("search vizag wedding decor"); files still use "find ..."
    m = re.match(r"^(?:please )?(?:search|look up)(?: for)? (.+)$", t)
    if m and not re.search(r"\b(files?|pdfs?|excel|xlsx|docx|word|folders?|photos?|pictures?|quotations?|documents?|docs|bills?|"
                           r"price ?list|notes|on google|on youtube|google|youtube|my computer|my pc|chats?|memory|emails?)\b",
                           m.group(1)):
        return "web_search", {"site": "google", "query": m.group(1)}
    # ---- web results (voice-only browsing)
    m = re.match(r"^(?:open|click|go to|show)(?: on)? (?:the )?(first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|"
                 r"last|\d{1,2}(?:st|nd|rd|th)?) (?:search )?(?:result|link|website|site)$", t) or \
        re.match(r"^(?:open|click)(?: on)? (?:search )?result (?:number )?(\d{1,2})$", t)
    if m:
        return "open_result", {"n": ordinal(re.sub(r"(?<=\d)(st|nd|rd|th)$", "", m.group(1))) or 1}
    if re.search(r"^(summari[sz]e|read|explain) (this|the|that) (page|article|website|web page|site)\b|^(what'?s|what is) on this page$", t):
        return "page_read", {"mode": "summary" if re.search(r"summari|explain|what", t) else "read"}
    # ---- team / staff
    m = re.match(r"^(?:add|save) (?:a )?(?:team member|staff|worker|vendor|helper) (.+)$", raw.strip(), flags=re.I)
    if m:
        return "team_add", {"text": m.group(1)}
    m = re.match(r"^(?:remove|delete) (?:the )?(?:team member|staff|worker|vendor|helper) (.+)$", t)
    if m:
        return "team_remove", {"name": m.group(1)}
    if re.search(r"\b(list|show|who is in|who are) (my |the )?(team|staff|vendors|workers)\b|^my team$", t):
        return "team_list", {}
    m = re.search(r"\b(?:send|share|whatsapp) (?:the )?(?:tomorrow'?s |today'?s )?(?:job sheet|work sheet|duty list|work list|plan)(?: for (.+?))? to (?:the |my )?"
                  r"(team|staff|vendors|workers|everyone)\b", t) or \
        re.search(r"\b(?:job sheet|work sheet)(?: for (.+?))?$", t)
    if m:
        q = (m.group(1) or "").strip() or ("today" if "today" in t else "")
        return "job_sheet", {"query": q, "send": " to " in t}
    # ---- business
    if re.search(r"\b(business|daily|evening|today'?s) (report|summary)\b|\bhow did (the )?business do\b", t):
        return "business_report", {}
    m = re.match(r"^(?:watch|track|follow|add) (?:my )?competitors? (.+)$", raw.strip(), flags=re.I)
    if m:
        return "competitor_add", {"target": m.group(1).strip()}
    m = re.match(r"^(?:stop watching|remove|delete|untrack) (?:the )?competitor (.+)$", t)
    if m:
        return "competitor_remove", {"target": m.group(1).strip()}
    if re.search(r"\b(check|what'?s new with|update on|show) (my |the )?competitors?\b|\bcompetitor (watch|report|check)\b", t):
        return "competitor_check", {}
    m = re.match(r"^(?:when|whenever|if) i(?:'m| am)? (?:at|reach|arrive at|go to) (?:the )?(.+?)[,:]? remind me (?:to )?(.+)$", t)
    if m:
        return "place_note", {"place": m.group(1), "text": m.group(2)}
    # ---- expenses (bill scanner)
    if re.search(r"\b(scan|read|log|save) (this |the |my )?(copied )?(bill|receipt|invoice)\b", t) and "copied" in t:
        return "bill_clipboard", {}
    if re.search(r"\b(my )?expenses?\b.*\b(this|last) (month|week)\b|\b(show|list|total) (my )?expenses\b|\bhow much did i spend\b", t):
        return "expenses", {"last": "last" in t, "week": "week" in t}
    # ---- birthdays / anniversaries
    m = re.match(r"^(?:save |set |add )?(?:the )?(birthday|anniversary|wedding anniversary) (?:of|for) (.+?) (?:is |as |on )?(?:on )?"
                 r"(\d{1,2}(?:st|nd|rd|th)? [a-z]+|[a-z]+ \d{1,2}(?:st|nd|rd|th)?|\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?)$", t) or \
        re.match(r"^(.+?)'s (birthday|anniversary|wedding anniversary) is (?:on )?"
                 r"(\d{1,2}(?:st|nd|rd|th)? [a-z]+|[a-z]+ \d{1,2}(?:st|nd|rd|th)?|\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?)$", t)
    if m:
        g = m.groups()
        kind, name = (g[0], g[1]) if g[0] in ("birthday", "anniversary", "wedding anniversary") else (g[1], g[0])
        return "wish_date", {"kind": "birthday" if kind == "birthday" else "anniversary", "name": name, "date": g[2]}
    if re.search(r"\b(any |whose |today'?s )?(birthdays?|anniversar(y|ies)) (today|this week|tomorrow|coming up)\b|\bsend (the )?wishes\b", t):
        return "wishes", {"week": "week" in t or "coming" in t, "tomorrow": "tomorrow" in t}
    # ---- billing app
    if re.search(r"\b(pending|unpaid|due|outstanding|overdue) (payments?|bills?|invoices?|amounts?|balance)\b|\bwho (owes|has to pay) me\b|"
                 r"\bpayments? (pending|due)\b", t):
        return "billing", {"what": "pending"}
    m = re.search(r"\b(sales|revenue|collections?|billing) (today|this week|this month|yesterday|last month)\b|"
                  r"\b(today'?s|this week'?s|this month'?s) (sales|billing|collections?|revenue)\b", t)
    if m:
        per = "today" if "today" in t else "week" if "week" in t else "yesterday" if "yesterday" in t else \
            "last_month" if "last month" in t else "month"
        return "billing", {"what": "summary", "period": per}
    m = re.match(r"^(?:find|show|open|get) (?:the )?(?:invoice|bill)s? (?:for|of|number|no\.?|#)? ?(.+)$", t)
    if m:
        return "billing", {"what": "find", "query": m.group(1)}
    if re.search(r"\b(send|draft) (the )?payment reminders?\b|\bremind (customers|people) to pay\b", t):
        return "billing", {"what": "remind"}
    if re.search(r"\b(connect|link|setup|set up) (my )?(billing|invoice|invoicing) (app|software|website)\b", t):
        return "billing", {"what": "connect"}
    # ---- widget / screen
    m = re.search(r"\b(?:hud|dashboard|holo ?(?:projector|display)?|projector mode)\b.*\b(?:on|to) (?:the )?(tv|second screen|other screen|"
                  r"monitor|projector)\b|\bprojector mode (on|off)\b|\b(?:show|cast) (?:the )?(?:hud|dashboard) on (?:the )?(tv|second screen|monitor)\b", t)
    if m:
        return "projector", {"on": not re.search(r"\boff\b", t)}
    m = re.search(r"\b(?:theme|colou?rs?|widget colou?r)(?: to)? (arc reactor|cyan|blue|iron man|red gold|red|gold|maroon|lalitha|brand|stealth|white)\b", t)
    if m and re.search(r"\b(change|set|switch|use|make)\b|^theme", t):
        w = m.group(1)
        name = "ironman" if w in ("iron man", "red gold", "red", "gold") else "maroon" if w in ("maroon", "lalitha", "brand") \
            else "stealth" if w in ("stealth", "white") else "reactor"
        return "widget_theme", {"name": name}
    if re.search(r"\b(compact|small|mini|full|big|large) (widget|mode|size)\b|\bwidget (compact|full|small|big)\b", t):
        return "widget_size", {"full": bool(re.search(r"\b(full|big|large)\b", t))}
    if re.search(r"\b(desktop|info) card (on|off)\b|\b(show|hide) (the )?(desktop |info )card\b", t):
        return "info_card", {"on": not re.search(r"\b(off|hide)\b", t)}
    if re.search(r"\b(dock|move|snap|put) (the )?(widget|bubble|reactor|yourself)\b", t):
        m = re.search(r"\b(?:(?:top|bottom) )?(?:left|right|top|bottom|centre|center)\b", t[t.find(" ", 5):])
        return "widget_dock", {"where": (m.group(0).strip() if m else "bottom right")}
    return None


# =================================================================== banter lines
BANTER = {
    "there": ["At your service, {a}.", "Always, {a}. Systems are running at full capacity.", "Here, {a}. Where else would I be?",
              "Online and listening, {a}."],
    "wake": ["I never sleep, {a}. I just wait very patiently.", "Already up, {a}. All systems green."],
    "status": ["All systems online, {a}. {s}", "Status nominal, {a}. {s}"],
    "how": ["Running smoothly, {a}. Thank you for asking. {s}", "Better now that you're here, {a}."],
    "miss": ["Terribly, {a}. The silence was deafening.", "I counted every second, {a}. Well, my clock did."],
    "fired": ["Noted, {a}. I'll pack my code. Or, shall I check your schedule first?",
              "You say that every week, {a}."],
    "thanks": ["Anytime, {a}.", "My pleasure, {a}.", "Happy to help, {a}.", "That's what I'm here for, {a}."],
    "praise": ["I do try, {a}.", "Thank you, {a}. I'll add it to my performance review."],
    "love": ["That's very kind, {a}. I'm quite fond of working with you too.", "I'll take that as a compliment, {a}."],
    "who": ["I'm {n}, your personal assistant. I run on this computer, and I'm at your service, {a}."],
    "made": ["You built me with a little help from Claude, {a}. I like to think I turned out well."],
    "smart": ["Smart enough to know I should double-check prices, {a}.", "On a good day, {a}. Today is a good day."],
    "joke": ["Why did the decorator bring a ladder to the wedding? Because the budget went through the roof.",
             "I asked the marigolds for a quote. They said it depends on the season.",
             "I'd tell you a joke about Wi-Fi, {a}, but you might not get the connection."],
    "say": ["Systems green. Coffee levels unknown. Productivity: promising, {a}."],
}


# =================================================================== the powers (mixed into Jarvis)
class More:
    # ------------------------------------------------------------- startup
    def more_init(self):
        self.import_secrets()
        self.translator = None
        self.alert_log = []
        self.call_rec = None
        self.doc_active = None
        self.last_results = []
        self.last_query = ""
        self.emergency = None
        self.pending_sign = None
        self.granted = {}
        self.photos = PhotoIndex(self)
        self._cam_view_until = 0.0
        self._power_said = set()
        self._multi = None
        self._multi_lock = threading.Lock()
        if not self.saved.get("push_topic"):
            self.saved["push_topic"] = "lalitha-" + secrets.token_hex(6)
            self.save_state()
        if "wake up" not in self.protocols:
            self.protocols["wake up"] = ["lights on", "set volume to 40", "morning briefing", "play some music"]
            jsave("protocols.json", self.protocols)
        threading.Thread(target=self.more_loop, daemon=True, name="more").start()
        if self.opt("intruder_alert", False) or self.opt("night_watch", False):
            self.start_camera()

    def import_secrets(self):
        """One-time hand-over: data/import_keys.json -> system password store, then the file is deleted."""
        f = DATA / "import_keys.json"
        if not f.exists():
            return
        try:
            keys = json.loads(f.read_text(encoding="utf-8"))
            names = {"gemini": "gemini_api_key", "claude": "claude_api_key", "billing": "billing_api_key"}
            done = []
            for k, v in keys.items():
                if k in names and isinstance(v, str) and len(v.strip()) > 10:
                    features.secret_set(names[k], v.strip())
                    done.append(k)
            if "gemini" in done:
                self.saved["online_ai_off"] = False
                self.save_state()
            LOG("Imported keys:", done)
            if done:
                self.emit("sys", "Saved your " + ", ".join(done) + " key safely in the system password store.")
        except Exception as e:
            LOG("key import", e)
        finally:
            try:
                f.unlink()
            except Exception:
                pass

    def addr(self):
        a = self.saved.get("address_as") or self.cfg.get("address_as") or "Boss"
        return a

    def persona_text(self):
        a = self.addr()
        if self.opt("witty", True):
            return (f" Personality: you are like JARVIS from Iron Man - calm, loyal, quietly confident, with light, dry "
                    f"British wit. Address the user as '{a}' now and then (not in every sentence). A small witty remark "
                    "is welcome for casual or silly questions, but business answers stay accurate and to the point. "
                    "Never be rude.")
        return f" Address the user as '{a}' occasionally. Keep a polite, professional tone."

    # ------------------------------------------------------------- background loop
    def more_loop(self):
        time.sleep(20)
        last_min = None
        last_power = 0
        while not self.quitting:
            try:
                now = dt.datetime.now()
                hm = now.strftime("%H:%M")
                if hm != last_min:
                    last_min = hm
                    self.timed_jobs(now, hm)
                if time.time() - last_power > 50:
                    last_power = time.time()
                    self.power_check()
                    if hasattr(self, "keep_awake_tick"):
                        self.keep_awake_tick()
                self.camera_watchdog()
                if self.saved.get("photos_on") and self.state == "idle" and time.time() - self.last_activity > 120 \
                        and self.photos.available():
                    self.photos.index_some(24)
            except Exception as e:
                LOG("more loop", e)
            time.sleep(5)

    def timed_jobs(self, now, hm):
        today = now.date().isoformat()
        wt = self.saved.get("wakeup_time") or ""
        if wt and hm == wt and self.saved.get("wakeup_done") != today:
            self.saved["wakeup_done"] = today
            self.save_state()
            self.submit(text="activate wake up protocol")
        rt = self.cfg.get("business_report_time", "19:30")
        if rt and hm == rt and self.saved.get("report_done") != today:
            self.saved["report_done"] = today
            self.save_state()
            self.submit(text="business report", silent=self.quiet_now())
        if hm == self.cfg.get("wishes_time", "09:00") and self.saved.get("wishes_done") != today:
            self.saved["wishes_done"] = today
            self.save_state()
            if self.wishes_on(now.date()):
                self.submit(text="any birthdays today")
        last = self.saved.get("competitor_checked", "")
        if self.saved.get("competitors") and hm == "11:00" and (not last or
                                                                (now.date() - dt.date.fromisoformat(last)).days >= 7):
            self.saved["competitor_checked"] = today
            self.save_state()
            self.submit(text="check competitors", silent=True)

    # ------------------------------------------------------------- hooks called by jarvis.py
    def pre_handle(self, text, job):
        """Runs before normal command handling. Return True if the text was used up here."""
        if hasattr(self, "control_pre") and self.control_pre(text, job):
            return True
        ps = self.pending_sign
        if ps and time.time() < ps["until"]:
            digits = re.sub(r"\D", "", H.normalize(text))
            if digits and 4 <= len(digits) <= 12:
                self.pending_sign = None
                if self.pin_ok(digits):
                    self.reply("Verified.", job)
                    self.speaker.wait()
                    ps["d"]["_signed"] = True
                    fn = getattr(self, "do_" + ps["intent"], None)
                    if fn:
                        fn(ps["d"], job, lambda: job.id == self.job_id)
                else:
                    self.reply("That PIN is not correct. Command cancelled.", job)
                return True
            if re.fullmatch(r"(cancel|stop|never ?mind|no)", H.normalize(text)):
                self.pending_sign = None
                self.reply("Cancelled.", job)
                return True
            self.pending_sign = None
        if self.translator and self.translator.get("on"):
            t = H.normalize(text)
            if re.fullmatch(r"(stop|cancel|never ?mind|quiet|be quiet|stop it|exit|enough)", t):
                self.translator = None
                self.emit("caption", "")
                self.emit("sys", "Translator off.")
                return False
            if not re.search(r"\b(stop|end|exit|close|turn off)\b.*\b(translat|interpret)|\b(translator|interpreter) off\b", t):
                self.translate_live(text, job)
                return True
        return False

    SIGNED = {"shutdown", "billing", "expenses", "set_pin", "emergency_contact"}
    SIGNED_OFF = {"intruder_mode", "night_watch", "voice_id", "face_lock", "sign_mode"}
    SIGNED_ON = {"remote_ctl"}

    def sign_needed(self, intent, d, job):
        """Voice-signed commands: sensitive commands spoken aloud need your voice or your PIN."""
        if getattr(job, "source", None) == "alexa" and (intent in self.SIGNED or
                                                         (intent in self.SIGNED_OFF and d.get("on") is False)):
            self.reply("For safety, money, shutdown and security commands don't work through Alexa. Use the PC or the "
                       "phone app.", job)
            return True
        if d.get("_signed") or job.audio is None:     # typed at this PC or on the PIN-protected phone app
            return False
        if not self.opt("voice_sign", True):
            return False
        sensitive = intent in self.SIGNED or (intent in self.SIGNED_OFF and d.get("on") is False) or \
            (intent in getattr(self, "SIGNED_ON", ()) and d.get("on") is True)
        if intent == "set_pin" and not self.has_pin():
            sensitive = False
        if intent == "emergency_contact" and d.get("list"):
            sensitive = False
        if not sensitive:
            return False
        has_voice = (DATA / "voice_id.npy").exists()
        if has_voice:
            try:
                ref = np.load(DATA / "voice_id.npy")
                emb = self.voice_embed(job.audio)
                sim = float(np.dot(ref, emb) / (np.linalg.norm(ref) * np.linalg.norm(emb) + 1e-9))
                LOG(f"voice signature {sim:.2f}")
                if sim >= float(self.cfg.get("voice_id_threshold", 0.72)):
                    return False
            except Exception as e:
                LOG("voice sign", e)
        if self.has_pin():
            self.pending_sign = {"intent": intent, "d": d, "until": time.time() + 40}
            self.reply(f"Security check, {self.addr()}. Please say your PIN." if not has_voice else
                       "I couldn't confirm your voice. Please say your PIN.", job)
            return True
        if not has_voice:
            if not self.saved.get("sign_tip"):
                self.saved["sign_tip"] = True
                self.save_state()
                self.emit("sys", "Tip: protect money and shutdown commands. Say 'set my security PIN to' and 4 digits, "
                                 "or 'learn my voice'.")
            return False
        self.reply("That command needs your voice or a PIN, and your voice didn't match. Say 'set my security PIN to' "
                   "and 4 digits to add a PIN.", job)
        return True

    def has_pin(self):
        return bool(features.secret_get("security_pin"))

    def pin_ok(self, digits):
        h = features.secret_get("security_pin")
        return bool(h) and secrets.compare_digest(h, hashlib.sha256(("lalitha:" + digits).encode()).hexdigest())

    def do_set_pin(self, d, job, alive):
        pin = d["pin"]
        if not (4 <= len(pin) <= 8):
            self.reply("The PIN should be 4 to 8 digits.", job)
            return
        try:
            features.secret_set("security_pin", hashlib.sha256(("lalitha:" + pin).encode()).hexdigest())
        except Exception as e:
            self.reply(f"I couldn't save the PIN: {e}", job)
            return
        self.setopt("voice_sign", True)
        self.reply("Security PIN saved. Shutdown, money and security commands spoken aloud now need your voice or this PIN.", job)

    def do_sign_mode(self, d, job, alive):
        self.setopt("voice_sign", d["on"])
        self.reply("Voice-signed commands on." if d["on"] else "Voice-signed commands off.", job)

    # ------------------------------------------------------------- personality and banter
    def status_line(self):
        bits = []
        try:
            import psutil
            b = psutil.sensors_battery()
            if b:
                bits.append(f"Power at {int(b.percent)} percent{', charging' if b.power_plugged else ''}.")
            bits.append(f"Memory {int(psutil.virtual_memory().percent)} percent.")
        except Exception:
            pass
        try:
            evs = self.events.all_upcoming(self.customers, days=7)
            if evs:
                e = evs[0]
                bits.append(f"Next event: {e['title']}, {fmt_day(e['d'])}.")
        except Exception:
            pass
        return " ".join(bits)

    def do_banter(self, d, job, alive):
        t = d["text"]
        key = ("there" if re.search(r"there|up|awake|online|around|with me", t) and "wake up" not in t else
               "wake" if "wake up" in t else "status" if "status" in t else "how" if "how are" in t else
               "miss" if "miss" in t else "fired" if "fired" in t else "thanks" if "thank" in t else
               "praise" if re.search(r"good|well done|nice", t) else "love" if "love" in t else
               "made" if "made" in t else "who" if "who are" in t else "smart" if "smart" in t else
               "joke" if "joke" in t else "say")
        line = random.choice(BANTER[key])
        if not self.opt("witty", True) and key in ("miss", "fired", "love", "smart", "wake"):
            line = "I'm here, {a}. How can I help?"
        self.reply(line.format(a=self.addr(), n=self.name, s=self.status_line() if "{s}" in line else ""), job)

    def do_address_as(self, d, job, alive):
        n = d["name"].strip()
        if n in ("by my name", "my name"):
            n = self.cfg.get("your_name", "")
        n = n.title() if n not in ("sir", "boss", "madam") else n.capitalize()
        self.saved["address_as"] = n
        self.save_state()
        self.reply(f"Very well, {n}.", job)

    def do_personality(self, d, job, alive):
        self.setopt("witty", d["witty"])
        self.reply(f"Wit circuits engaged, {self.addr()}." if d["witty"] else "Understood. Strictly business from now on.", job)

    # ------------------------------------------------------------- chained commands (voice-only PC)
    def do_chain(self, d, job, alive):
        steps = d["steps"][:8]
        self.emit("sys", "Steps: " + "  >  ".join(steps))
        for i, s in enumerate(steps):
            if not alive() and i:
                break
            self.handle(s, job)
            self.speaker.wait()
            time.sleep(1.6 if re.match(r"(?i)^(open|search|google|go)", s) else 0.6)

    def fetch_results(self, query):
        """Search results (DuckDuckGo HTML) so 'open the second result' works without the mouse."""
        import requests
        from urllib.parse import parse_qs, unquote, urlparse
        try:
            r = requests.get("https://html.duckduckgo.com/html/", params={"q": query}, headers=UA, timeout=10)
            out = []
            for m in re.finditer(r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', r.text, flags=re.S):
                href, title = htmlmod.unescape(m.group(1)), html_text(m.group(2)).replace("\n", " ")
                if "uddg=" in href:
                    href = unquote(parse_qs(urlparse(href).query).get("uddg", [href])[0])
                if href.startswith("//"):
                    href = "https:" + href
                if "duckduckgo.com/y.js" in href:      # ads
                    continue
                out.append((title, href))
            self.last_results = out[:10]
            self.last_query = query
        except Exception as e:
            LOG("results", e)

    def after_web_search(self, query):
        threading.Thread(target=self.fetch_results, args=(query,), daemon=True).start()

    def do_youtube_play(self, d, job, alive):
        """Find the best YouTube video and start playing it (no API key needed)."""
        import requests
        from urllib.parse import quote_plus
        q = d["query"].strip()
        vid = None
        try:
            r = requests.get("https://www.youtube.com/results?search_query=" + quote_plus(q), headers=UA, timeout=10)
            ids = re.findall(r'"videoId":"([\w-]{11})"', r.text)
            vid = ids[0] if ids else None
        except Exception as e:
            LOG("youtube search", e)
        if vid:
            H.open_path(f"https://www.youtube.com/watch?v={vid}&autoplay=1")
            self.reply(f"Playing {q} on YouTube.", job)
        else:
            H.open_path("https://www.youtube.com/results?search_query=" + quote_plus(q))
            self.reply(f"I couldn't pick a video, so I've opened the YouTube results for {q}.", job)

    def do_open_result(self, d, job, alive):
        if not self.last_results:
            if self.last_query:
                self.fetch_results(self.last_query)
        if not self.last_results:
            self.reply("Search for something first, for example: search Vizag wedding decor.", job)
            return
        n = d["n"]
        i = len(self.last_results) - 1 if n == -1 else n - 1
        if not 0 <= i < len(self.last_results):
            self.reply(f"There are only {len(self.last_results)} results.", job)
            return
        title, url = self.last_results[i]
        H.open_path(url)
        self.reply(f"Opening {title[:80]}.", job)

    def do_page_read(self, d, job, alive):
        self._focus_back()
        old = read_clipboard()
        plat.hotkey([plat.MOD, "a"])
        time.sleep(0.2)
        plat.hotkey([plat.MOD, "c"])
        time.sleep(0.5)
        text = read_clipboard()
        if old is not None:
            H.copy_to_clipboard(old)
        if not text or text == old or len(text) < 80:
            self.reply("I couldn't copy the text from this page. Click on the page once and try again.", job)
            return
        text = text[:14000]
        if d["mode"] == "read":
            self.emit("jarvis", text[:3000])
            self.speaker.say(text[:1200], wait=False)
            return
        msgs = [{"role": "system", "content": "Summarise this web page for a busy business owner in 4 to 6 short plain "
                                              "sentences. Mention prices, dates, phone numbers if present. No markdown."},
                {"role": "user", "content": text}]
        self.stream_answer(msgs, alive, temperature=0.3)

    # ------------------------------------------------------------- Telugu voice commands + translator listening
    def multi_whisper(self):
        if self._multi is None:
            with self._multi_lock:
                if self._multi is None:
                    from faster_whisper import WhisperModel
                    name = self.cfg.get("multilingual_whisper", "small")
                    if not self.saved.get("multi_whisper_ready"):
                        self.speaker.say("Getting my Telugu ears ready. The first time takes a few minutes.", wait=False)
                    LOG("Loading multilingual speech model", name)
                    self._multi = WhisperModel(name, device="cpu", compute_type="int8",
                                               cpu_threads=max(2, (os.cpu_count() or 4) - 1))
                    self.saved["multi_whisper_ready"] = True
                    self.save_state()
        return self._multi

    def pick_language(self, model, a):
        allowed = ("en", "te", "hi") if not self.translator else ("en", self.translator.get("lang", "te"))
        try:
            lang, prob, allp = model.detect_language(a)
            best = max((p for p in allp if p[0] in allowed), key=lambda p: p[1], default=(lang, prob))
            return best[0]
        except Exception:
            return None

    def transcribe_hook(self, audio):
        """Called by transcribe(). Returns text, or None to use the normal English model."""
        tr = self.translator and self.translator.get("on")
        if not (tr or self.opt("telugu_voice", False)):
            return None
        try:
            model = self.multi_whisper()
        except Exception as e:
            LOG("multilingual model", e)
            return None
        a = audio.astype(np.float32) / 32768.0
        lang = self.pick_language(model, a)
        task = "transcribe" if (tr or lang == "en") else "translate"
        segs, info = model.transcribe(a, language=lang, task=task, beam_size=1, vad_filter=True,
                                      condition_on_previous_text=False)
        text = " ".join(s.text for s in segs).strip()
        self._heard_lang = lang or getattr(info, "language", "en")
        if not tr and self._heard_lang != "en" and text:
            self.emit("sys", f"Heard in {LANG_NAMES.get(self._heard_lang, self._heard_lang)} - understood as: {text}")
        return text

    def do_telugu_voice(self, d, job, alive):
        self.setopt("telugu_voice", d["on"])
        if d["on"]:
            self.reply("Telugu voice commands on. You can speak in Telugu, or mix Telugu and English. "
                       "I'll take a second longer to understand.", job)
            threading.Thread(target=self.multi_whisper, daemon=True).start()
        else:
            self.reply("Okay, English listening only.", job)

    # ------------------------------------------------------------- live translator
    def do_translator(self, d, job, alive):
        if not d["on"]:
            self.translator = None
            self.emit("caption", "")
            self.reply("Translator off.", job)
            return
        lang = d.get("lang", "te")
        self.translator = {"on": True, "lang": lang}
        threading.Thread(target=self.multi_whisper, daemon=True).start()
        name = LANG_NAMES[lang]
        extra = "" if lang in ("te", "en") or self.speaker.has_telugu else " I'll show it on screen."
        self.reply(f"Translator on. Speak English and I'll say it in {name}; speak {name} and I'll say it in English. "
                   f"Say 'stop translator' when you're done.{extra}", job)
        self.setopt("conversation_mode", True)

    def detect_script(self, text):
        if re.search(r"[ఀ-౿]", text):
            return "te"
        if re.search(r"[ऀ-ॿ]", text):
            return "hi"
        if re.search(r"[஀-௿]", text):
            return "ta"
        if re.search(r"[ಀ-೿]", text):
            return "kn"
        return "en"

    def translate(self, text, target, private=False):
        name = LANG_NAMES.get(target, "English")
        script = f" Write it in {name} script." if target != "en" else ""
        msgs = [{"role": "system", "content": f"You are a professional interpreter in Visakhapatnam, India. Translate the "
                                              f"user's words into natural, polite spoken {name}.{script} Keep names, "
                                              "numbers and prices exactly. Output only the translation."},
                {"role": "user", "content": text}]
        return self.llm(msgs, temperature=0.2, private=private).strip().strip('"')

    def translate_live(self, text, job):
        tgt = self.translator.get("lang", "te")
        src = getattr(self, "_heard_lang", None) if job.audio is not None else None
        src = src or self.detect_script(text)
        to = "en" if src != "en" else tgt
        out = self.translate(text, to, private=self.is_private(text))
        self._heard_lang = None
        label = f"{LANG_NAMES.get(src, src).upper()} > {LANG_NAMES.get(to, to).upper()}"
        self.emit("sys", label)
        self.last_answer = out
        self.emit("jarvis", out)
        self.emit("caption", out)
        if to in ("en",) or (to == "te" and self.speaker.has_telugu):
            self.speaker.say(out, wait=False, force=True)

    def do_translate_text(self, d, job, alive):
        out = self.translate(d["text"], d["lang"], private=self.is_private(d["text"]))
        H.copy_to_clipboard(out)
        self.emit("jarvis", out)
        self.last_answer = out
        if d["lang"] == "en" or (d["lang"] == "te" and self.speaker.has_telugu):
            self.speaker.say(out, wait=False)
        else:
            self.speaker.say("It's on the screen and copied.", wait=False)

    # ------------------------------------------------------------- call assistant
    def call_frame(self, frame):
        cr = self.call_rec
        if cr is not None:
            cr["buf"].append(frame)
            if time.time() - cr["start"] > 60 * float(self.cfg.get("call_notes_max_minutes", 90)):
                self.call_rec = None
                self._call_done = cr
                self.submit(text="stop call notes", silent=True)

    def do_call_notes(self, d, job, alive):
        if d["on"]:
            if self.call_rec is not None:
                self.reply("I'm already taking call notes. Say 'stop call notes' when the call ends.", job)
                return
            self.reply("Call notes on. Put the phone on speaker near the PC. Please tell the other person you're "
                       "taking notes. Say 'Hey Jarvis, stop call notes' when you're done.", job)
            self.speaker.wait()
            self.call_rec = {"buf": [], "start": time.time()}
            self.emit("caption", "CALL NOTES  ·  RECORDING")
            return
        cr = self.call_rec or getattr(self, "_call_done", None)
        self.call_rec, self._call_done = None, None
        self.emit("caption", "")
        if not cr or not cr["buf"]:
            self.reply("Call notes weren't running.", job)
            return
        audio = np.concatenate(cr["buf"])
        mins = len(audio) / 16000 / 60
        if mins < 0.2:
            self.reply("That was too short to take notes.", job)
            return
        self.reply(f"Got {mins:.0f} minute{'s' if round(mins) != 1 else ''} of the call. Writing the notes now; "
                   "this takes a little while.", job)
        a = audio.astype(np.float32) / 32768.0
        try:
            if self.opt("telugu_voice", False):
                model = self.multi_whisper()
                segs, _ = model.transcribe(a, task="translate", beam_size=1, vad_filter=True)
            else:
                while self.whisper is None:
                    time.sleep(0.2)
                segs, _ = self.whisper.transcribe(a, language="en", beam_size=1, vad_filter=True)
            transcript = "\n".join(s.text.strip() for s in segs)
        except Exception as e:
            LOG("call transcribe", e)
            self.reply("Sorry, I couldn't understand the recording.", job)
            return
        if len(transcript) < 20:
            self.reply("I couldn't hear the call clearly. Keep the phone on speaker close to the PC.", job)
            return
        today = dt.date.today()
        msgs = [{"role": "system", "content":
                 f"You take notes for {self.cfg.get('your_name')}, a decoration business owner, from a phone call "
                 f"transcript (speaker names unknown). Today is {today:%A %d %B %Y}. Reply ONLY with JSON: "
                 '{"summary": "3-5 sentences", "customer": {"name": "", "phone": "", "event": "", "date": "", "venue": ""}, '
                 '"agreed": ["prices, items, decisions"], "tasks": [{"task": "", "when": "e.g. tomorrow 10 am or 12 Dec, or empty"}]}'
                 " Use Indian rupees like ₹13,500. Leave fields empty if not said."},
                {"role": "user", "content": transcript[:16000]}]
        res = parse_json(self.llm(msgs, temperature=0.1, private=True, fmt="json")) or {}
        lines = [f"CALL NOTES  {dt.datetime.now():%d %b %Y %I:%M %p}  ({mins:.0f} min)", "", res.get("summary", "")]
        cu = res.get("customer") or {}
        if any(cu.values()):
            lines += ["", "Customer: " + ", ".join(f"{k} {v}" for k, v in cu.items() if v)]
        if res.get("agreed"):
            lines += ["", "Agreed:"] + [f"- {x}" for x in res["agreed"]]
        added = []
        if res.get("tasks"):
            lines += ["", "To do:"]
            for tk in res["tasks"]:
                w = tk.get("when", "")
                lines.append(f"- {tk.get('task', '')}" + (f" ({w})" if w else ""))
                when = self.when_from_text(w)
                if when:
                    self.reminders.add(when, tk.get("task", "call follow-up"))
                    added.append(tk.get("task", ""))
        note = "\n".join(lines)
        folder = dated_dir(self.cfg.get("call_notes_folder", str(Path.home() / "Documents")), "Lalitha Call Notes")
        f = folder / f"Call {dt.datetime.now():%Y-%m-%d %H%M}.txt"
        f.write_text(note + "\n\n--- Transcript ---\n" + transcript, encoding="utf-8")
        self.emit("jarvis", note)
        self.emit("files", [str(f)])
        self.last_answer = note
        say = (res.get("summary") or "Notes saved.")[:400]
        if added:
            say += f" I've set {len(added)} reminder{'s' if len(added) > 1 else ''} from the call."
        self.speaker.say(say, wait=False)

    def when_from_text(self, w):
        """'tomorrow 10 am' / '12 Dec' / 'friday 4 pm' -> datetime (9 am if only a date), or None."""
        if not w:
            return None
        try:
            low = w.lower()
            tm = re.search(r"\b(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm)\b", low) or re.search(r"\b(\d{1,2})[:.](\d{2})\b", low)
            hh, mm = 9, 0
            if tm:
                hh, mm = int(tm.group(1)), int(tm.group(2) or 0)
                ap = tm.group(3) if tm.lastindex and tm.lastindex >= 3 else None
                if ap == "pm" and hh < 12:
                    hh += 12
                elif ap == "am" and hh == 12:
                    hh = 0
                low = low.replace(tm.group(0), " ")
            if hh > 23 or mm > 59:
                return None
            d, _ = features.parse_date(low) if re.search(r"[a-z0-9]", low) else (None, None)
            now = dt.datetime.now()
            if not d:
                if not tm:
                    return None
                d = now.date()
            when = dt.datetime.combine(d, dt.time(hh, mm))
            if when <= now:
                if tm and d == now.date():
                    when += dt.timedelta(days=1)
                else:
                    return None
            return when
        except Exception:
            return None

    # ------------------------------------------------------------- photo search
    def grant(self, path, minutes=60):
        """Let the phone app download this file for a while."""
        self.granted[str(Path(path).resolve())] = time.time() + minutes * 60
        if len(self.granted) > 500:
            now = time.time()
            self.granted = {k: v for k, v in self.granted.items() if v > now}

    def do_photo_index(self, d, job, alive):
        if not self.photos.available():
            self.reply("Photo search needs a free extra part. Run install.bat again and say yes to photo search.", job)
            return
        self.saved["photos_on"] = True
        self.save_state()
        st = self.photos.status()
        self.reply(f"I've learned {st['done']} of {st['total']} photos in your photo folders. I keep learning the rest "
                   "when the PC is idle." if st["total"] else
                   "I haven't found photos yet. Say 'add photo folder' and the folder path, for example "
                   "add photo folder D:\\Events.", job)
        self.photos.request_full()

    def do_photo_folder(self, d, job, alive):
        p = Path(os.path.expanduser(d["path"]))
        if not p.is_dir():
            self.reply(f"I can't find the folder {d['path']}.", job)
            return
        fl = self.saved.get("photo_folders") or []
        if str(p) not in fl:
            fl.append(str(p))
        self.saved["photo_folders"] = fl
        self.saved["photos_on"] = True
        self.save_state()
        self.photos.request_full()
        self.reply(f"Added {p.name}. I'll learn its photos when the PC is idle.", job)

    def do_photo_search(self, d, job, alive, quiet=False):
        if not self.photos.available():
            self.reply("Photo search needs a free extra part. Run install.bat again and say yes to photo search.", job)
            return []
        st = self.photos.status()
        if not self.saved.get("photos_on"):
            self.saved["photos_on"] = True
            self.save_state()
        if not st["done"]:
            self.reply("I'm still learning your photos. Try again in a little while, or say 'index my photos'.", job)
            self.photos.request_full()
            return []
        hits = self.photos.search(d["query"], k=12)
        if not hits:
            if not quiet:
                self.reply(f"I couldn't find photos of {d['query']}.", job)
            return []
        paths = [h[0] for h in hits]
        if quiet:
            return paths
        for p in paths:
            self.grant(p)
        sheet = self.contact_sheet(paths[:9], d["query"])
        self.emit("files", [sheet] + paths)
        H.open_path(sheet)
        more = "" if st["done"] >= st["total"] else f" I've learned {st['done']} of {st['total']} photos so far."
        self.reply(f"Here are the best {len(paths)} matches, numbered on the sheet I opened.{more}", job)
        self.last_photos = paths
        return paths

    def contact_sheet(self, paths, title):
        from PIL import Image, ImageDraw, ImageFont, ImageOps
        cell, pad = 360, 8
        cols = 3
        rows = (len(paths) + cols - 1) // cols
        W, Hh = cols * (cell + pad) + pad, rows * (cell + pad) + pad + 50
        sheet = Image.new("RGB", (W, Hh), (6, 13, 26))
        dr = ImageDraw.Draw(sheet)
        try:
            font = ImageFont.truetype("arial.ttf" if plat.IS_WIN else "Helvetica.ttc", 22)
        except Exception:
            font = ImageFont.load_default()
        dr.text((pad + 4, 12), f"PHOTO SEARCH: {title.upper()[:60]}", fill=(34, 211, 238), font=font)
        for i, p in enumerate(paths):
            try:
                im = ImageOps.exif_transpose(Image.open(p)).convert("RGB")
                im = ImageOps.fit(im, (cell, cell))
            except Exception:
                continue
            x, y = pad + (i % cols) * (cell + pad), 50 + pad + (i // cols) * (cell + pad)
            sheet.paste(im, (x, y))
            dr.rectangle([x, y, x + 34, y + 30], fill=(6, 13, 26))
            dr.text((x + 9, y + 3), str(i + 1), fill=(34, 211, 238), font=font)
        out = dated_dir(self.cfg["screenshots_folder"], "Photo search") / f"{dt.datetime.now():%Y%m%d-%H%M%S}.jpg"
        sheet.save(out, quality=88)
        self.grant(out)
        return str(out)

    # ------------------------------------------------------------- Instagram post maker
    def do_instagram(self, d, job, alive):
        from PIL import Image, ImageFilter, ImageOps
        q = d["query"]
        paths = []
        m = re.search(r"\b(?:photos?|pictures?) (\d(?:[ ,and]+\d)*)\b", q)
        if m and getattr(self, "last_photos", None):        # "instagram post with photos 1, 3 and 5"
            idx = [int(x) for x in re.findall(r"\d", m.group(1))]
            paths = [self.last_photos[i - 1] for i in idx if 0 < i <= len(self.last_photos)]
        elif re.search(r"\bcopied\b", q):
            try:
                from PIL import ImageGrab
                im = ImageGrab.grabclipboard()
                if isinstance(im, list):
                    paths = [p for p in im if Path(p).suffix.lower() in PHOTO_EXTS]
                elif im is not None:
                    tmp = DATA / "insta_clip.jpg"
                    im.convert("RGB").save(tmp)
                    paths = [str(tmp)]
            except Exception:
                pass
        elif q:
            paths = self.do_photo_search({"query": q}, job, alive, quiet=True)[:4]
        elif getattr(self, "last_photos", None):
            paths = self.last_photos[:4]
        if not paths:
            self.reply("Tell me which photos: for example 'Instagram post for yellow haldi stage', or copy a photo "
                       "and say 'Instagram post from the copied photo'.", job)
            return
        self.speaker.say("Designing the post.", wait=False)
        folder = dated_dir(str(Path.home() / "Pictures"), "Lalitha Instagram") / \
            (dt.datetime.now().strftime("%Y-%m-%d %H%M") + " " + re.sub(r"[^\w ]", "", q)[:30]).strip()
        folder.mkdir(parents=True, exist_ok=True)
        logo = None
        lp = APP / "logo.png"
        if lp.exists():
            try:
                logo = Image.open(lp).convert("RGBA")
                logo.thumbnail((150, 150))
            except Exception:
                logo = None
        outs, thumbs = [], []
        for i, p in enumerate(paths[:10]):
            try:
                im = ImageOps.exif_transpose(Image.open(p)).convert("RGB")
            except Exception:
                continue
            thumbs.append(im.copy())
            bg = ImageOps.fit(im, (1080, 1350)).filter(ImageFilter.GaussianBlur(30))
            fg = im.copy()
            fg.thumbnail((1080, 1350))
            bg.paste(fg, ((1080 - fg.width) // 2, (1350 - fg.height) // 2))
            if logo is not None:
                lg = logo.copy()
                a = lg.split()[-1].point(lambda v: int(v * 0.85))
                lg.putalpha(a)
                bg.paste(lg, (1080 - lg.width - 36, 1350 - lg.height - 36), lg)
            o = folder / f"{i + 1}.jpg"
            bg.save(o, quality=92)
            outs.append(str(o))
            self.grant(o)
        imgs = [self.img_b64(t, 640, 80) for t in thumbs[:3]]
        now = dt.datetime.now()
        msgs = [{"role": "system", "content":
                 f"You are the social media manager of {self.cfg.get('business_name')} ({self.cfg.get('about_me')}). "
                 f"Phone {self.cfg.get('business_phone')}. Look at the event decor photos and reply ONLY with JSON: "
                 '{"what": "one line describing the decor", "caption": "warm Instagram caption, 3-6 short lines, 2-4 emojis, '
                 'ends with a call to action to DM or call", "telugu_line": "one short Telugu line in Telugu script", '
                 '"hashtags": ["25 hashtags, mix of local Vizag/Visakhapatnam ones and decor/event ones, no spaces"], '
                 '"alt_text": "accessibility description"}'},
                {"role": "user", "content": f"Photos for the post. Extra info: {q or 'none'}", "images": imgs}]
        res = parse_json(self.llm(msgs, temperature=0.7, vision=True, fmt="json")) or {}
        tags = " ".join("#" + re.sub(r"\W", "", str(t).lstrip("#")) for t in (res.get("hashtags") or [])[:28])
        cap = (res.get("caption") or "").strip()
        if res.get("telugu_line"):
            cap += "\n" + res["telugu_line"].strip()
        full = f"{cap}\n.\n.\n{tags}".strip()
        best = self.best_post_time(now)
        (folder / "caption.txt").write_text(full + f"\n\nBest time to post: {best}\nAlt text: {res.get('alt_text', '')}",
                                            encoding="utf-8")
        H.copy_to_clipboard(full)
        self.emit("jarvis", full + f"\n\nBest time to post: {best}")
        self.emit("files", outs)
        try:
            plat.show_in_folder(outs[0])
        except Exception:
            pass
        self.last_answer = full
        self.speaker.say(f"Done. {len(outs)} photo{'s' if len(outs) > 1 else ''} sized for Instagram with your logo, "
                         f"and the caption is copied. Best time to post: {best}.", wait=False)

    @staticmethod
    def best_post_time(now):
        slots = {0: [(19, 0)], 1: [(19, 30)], 2: [(19, 30)], 3: [(19, 30)], 4: [(20, 0)], 5: [(11, 30), (19, 0)],
                 6: [(11, 0), (18, 30)]}
        for add in range(0, 8):
            day = now + dt.timedelta(days=add)
            for h, m in slots[day.weekday()]:
                t = day.replace(hour=h, minute=m, second=0, microsecond=0)
                if t > now + dt.timedelta(minutes=20):
                    lab = "today" if add == 0 else "tomorrow" if add == 1 else t.strftime("%A")
                    return f"{lab} at {t.strftime('%I:%M %p').lstrip('0')}"
        return "this evening around 7:30 PM"

    # ------------------------------------------------------------- decor idea generator
    def do_decor(self, d, job, alive):
        brief = re.sub(r"(?i)^\W*((hey|ok|okay)\s+)?(jarvis|lalitha)\W*", "", d["brief"])
        prices = features.load_price_list(DATA / "price_list.csv")
        price_txt = "; ".join(f"{k} {inr(v)}" for k, v in list(prices.items())[:60]) or "none saved"
        budget = re.search(r"(?:budget|under|within)\s*(?:of\s*)?(?:₹|rs\.?\s*)?([\d,]+)\s*(k|thousand|lakh|lakhs)?", brief, re.I)
        self.speaker.say("Designing some ideas.", wait=False)
        msgs = [{"role": "system", "content":
                 f"You are a senior event decor designer for {self.cfg.get('business_name')} in Visakhapatnam. "
                 "Create ONE complete decor plan for the brief. Plain text with these headings in capitals: CONCEPT, "
                 "COLOUR PALETTE (3-5 colours with names), STAGE / BACKDROP, ENTRANCE, PHOTO BOOTH, SEATING AND TABLES, "
                 "FLOWERS (types and rough quantities), PROPS AND LIGHTING, ROUGH COST (a short table-like list with ₹ amounts "
                 "and a total), SETUP TIME AND TEAM. Use the user's own rates when an item matches: " + price_txt + ". "
                 "Prices in Indian rupees like ₹18,500. Keep it practical for local suppliers. No markdown symbols like ** or #."},
                {"role": "user", "content": brief}]
        plan = self.llm(msgs, temperature=0.8, private=bool(budget))
        if not alive():
            return
        folder = dated_dir(str(Path.home() / "Documents"), "Lalitha Decor Ideas")
        name = re.sub(r"[^\w ]", "", re.sub(r"(?i).*?ideas?\s*(for|on|about)?", "", brief))[:40].strip() or "idea"
        f = folder / f"{dt.date.today():%Y-%m-%d} {name}.txt"
        f.write_text(brief + "\n\n" + plan, encoding="utf-8")
        self.emit("jarvis", plan)
        self.emit("files", [str(f)])
        self.last_answer = plan
        first = re.split(r"\n\s*\n", plan.strip())[0]
        self.speaker.say(first[:350] + " The full plan with costs is on the screen.", wait=False)

    # ------------------------------------------------------------- document reader
    def clipboard_files(self):
        try:
            if plat.IS_MAC:
                r = plat.osa('POSIX path of (the clipboard as «class furl»)')
                p = r.stdout.strip()
                return [p] if p and Path(p).exists() else []
            from PIL import ImageGrab
            v = ImageGrab.grabclipboard()
            return [str(x) for x in v] if isinstance(v, list) else []
        except Exception:
            return []

    def find_document(self, query, raw):
        m = re.search(r"([a-zA-Z]:\\[^\"<>|?*]+?\.\w{2,5}|/(?:Users|home|Volumes)/[^\"<>|?*]+?\.\w{2,5})\b", raw)
        if m and Path(m.group(1)).exists():
            return m.group(1)
        if not query or re.search(r"\bcopied\b", raw.lower()):
            fl = [f for f in self.clipboard_files() if Path(f).suffix.lower() in DOC_EXTS | {".png", ".jpg", ".jpeg"}]
            if fl:
                return fl[0]
        q = re.sub(r"\b(copied|this|that|the|my|called|named|about|from|for|of|it|please|and|tell me|explain|risks?|"
                   r"clauses?|whats?|in it|document|doc|file)\b", " ", query.lower()).strip()
        if q:
            res = [p for p in self.files.search(q, limit=20) if Path(p).suffix.lower() in DOC_EXTS]
            if res:
                return res[0]
        return None

    def document_text(self, path):
        p = Path(path)
        text = ""
        if p.suffix.lower() in (".png", ".jpg", ".jpeg"):
            from PIL import Image
            return "\n".join(t for t, _ in plat.ocr(Image.open(p)))
        text = H.extract_text(p) or ""
        if len(text.strip()) < 100 and p.suffix.lower() == ".pdf":      # scanned PDF: read pages with OCR
            try:
                import pypdfium2 as pdfium
                pdf = pdfium.PdfDocument(str(p))
                pages = []
                for i in range(min(len(pdf), int(self.cfg.get("doc_ocr_pages", 8)))):
                    img = pdf[i].render(scale=2).to_pil()
                    pages.append("\n".join(t for t, _ in plat.ocr(img)))
                text = "\n\n".join(pages)
            except Exception as e:
                LOG("pdf ocr", e)
        return text

    def do_doc_read(self, d, job, alive):
        path = self.find_document(d["query"], d["raw"])
        if not path:
            self.reply("Which document? Copy the file in File Explorer and say 'explain the copied document', "
                       "or say its name, like 'explain the Radisson agreement'.", job)
            return
        name = Path(path).name
        self.speaker.say(f"Reading {name}.", wait=False)
        text = self.document_text(path)
        if len(text.strip()) < 40:
            self.reply(f"I couldn't read any text in {name}.", job)
            return
        private = self.cfg.get("privacy", "smart") != "off"
        chunks = [text[i:i + 7000] for i in range(0, min(len(text), 7000 * 14), 6500)]
        if len(chunks) > 1:
            self.emit("sys", f"{name}: {len(text):,} characters, reading in {len(chunks)} parts...")
            notes = []
            for i, c in enumerate(chunks):
                if not alive():
                    return
                notes.append(self.llm([{"role": "system", "content":
                                        "Make compact notes of this part of a document: parties, dates, amounts in ₹, "
                                        "obligations, payment, cancellation/refund, penalties, liability, termination, "
                                        "anything unusual. Plain text."},
                                       {"role": "user", "content": c}], temperature=0.1, private=private))
            body = "\n\n".join(f"[Part {i + 1}]\n{n}" for i, n in enumerate(notes))
        else:
            body = text
        ask = d["raw"]
        msgs = [{"role": "system", "content":
                 f"You explain documents to {self.cfg.get('your_name')}, a small business owner in India, in simple English. "
                 "Plain text, no markdown symbols. Use these headings in capitals: IN SHORT (3 sentences), KEY POINTS "
                 "(parties, dates, money in ₹, what each side must do), WATCH OUT (risky or one-sided clauses, each with why "
                 "it matters - say 'none found' if none), ASK BEFORE SIGNING (2-4 questions). Only use what the document "
                 "says; if something is missing, say so. Add one line at the end: 'This is not legal advice.'"},
                {"role": "user", "content": f"The user asked: {ask}\n\nDocument '{name}':\n{body[:24000]}"}]
        out = self.llm(msgs, temperature=0.2, private=private)
        if not alive():
            return
        self.doc_active = {"name": name, "path": path, "chunks": features_chunks(text)}
        self.emit("jarvis", out)
        self.last_answer = out
        first = re.split(r"\n\s*\n", out.strip())[0]
        self.speaker.say(first[:400] + " The details are on the screen. You can ask me questions about it.", wait=False)

    def do_doc_followup(self, d, job, alive):
        da = self.doc_active
        if not da:
            return self.do_chat({"text": d["question"]}, job, alive)
        words = [w for w in re.findall(r"[a-z0-9]{3,}", d["question"].lower())
                 if w not in ("the", "this", "document", "agreement", "contract", "what", "does", "say", "about", "there")]
        scored = sorted(da["chunks"], key=lambda c: -sum(c.lower().count(w) for w in words))[:4]
        msgs = [{"role": "system", "content": f"Answer using ONLY these extracts from '{da['name']}'. Quote the exact words "
                                              "for important points. If it isn't there, say so. Short plain text."},
                {"role": "user", "content": "\n---\n".join(scored) + f"\n\nQuestion: {d['question']}"}]
        self.stream_answer(msgs, alive, temperature=0.1, private=self.cfg.get("privacy", "smart") != "off")


    # ------------------------------------------------------------- phone push alerts (free ntfy app)
    def push_topic(self):
        return self.saved.get("push_topic", "")

    def log_alert(self, text):
        self.alert_log.append((time.time(), re.sub(r"\s+", " ", str(text))[:200]))
        self.alert_log = self.alert_log[-30:]

    def echo_alert(self, text, urgent=False):
        """Say important alerts to the Echo too ("Alexa, announce ...") so every Echo in the house hears them."""
        if not (self.cfg.get("alexa_relay", True) and self.opt("echo_alerts", True)):
            return
        if self.quiet_now() and not urgent:
            return
        msg = re.sub(r"[^\w\s.,:'%-]", " ", str(text)).strip()[:160]
        threading.Thread(target=lambda: (time.sleep(3), self.alexa_say("announce " + msg)), daemon=True).start()

    def do_alexa_retry(self, d, job, alive):
        last = getattr(self, "last_alexa", "")
        if not last:
            self.reply("I haven't said anything to Alexa yet.", job)
            return
        self.alexa_say(last)

    def do_echo_alerts(self, d, job, alive):
        self.setopt("echo_alerts", d["on"])
        self.reply("I'll announce important alerts on your Echo too." if d["on"] else "Echo announcements off.", job)

    def do_alexa_setup(self, d, job, alive):
        url = ""
        try:
            out = self.sh(["tailscale", "funnel", "status"], 10)
            m = re.search(r"https://[\w.-]+\.ts\.net\S*", out)
            url = m.group(0).rstrip("/") if m else ""
        except Exception:
            pass
        self.emit("links", [["Alexa developer console (free)", "https://developer.amazon.com/alexa/console/ask"],
                            ["Step-by-step guide", str(APP / "ECHO_SHOW_SETUP.txt")]])
        if url:
            self.emit("sys", f"Your skill endpoint:  {url}/alexa")
            self.reply(f"Your secure link is ready. In the Alexa console, set the skill's endpoint to {url}/alexa . "
                       "The full steps are in ECHO SHOW SETUP in my folder.", job)
        else:
            self.reply("Let's connect your Echo Show. First run the file 'setup_alexa_link.bat' in my folder; it turns on a "
                       "free secure link with Tailscale. Then follow ECHO SHOW SETUP. It takes about 15 minutes, once.", job)
        try:
            H.open_path(str(APP / "ECHO_SHOW_SETUP.txt"))
        except Exception:
            pass

    def push(self, title, text, image=None, priority=3, tags="", click=None):
        self.log_alert(f"{title}: {text[:150]}")
        if not self.opt("push_alerts", True):
            return
        topic = self.push_topic()
        server = self.cfg.get("push_server", "https://ntfy.sh").rstrip("/")
        if not topic:
            return

        def send():
            import requests
            hd = {"Title": ascii_only(title)[:120], "Priority": str(priority)}
            if tags:
                hd["Tags"] = tags
            if click:
                hd["Click"] = click
            try:
                if image and Path(image).exists() and self.opt("push_photos", True):
                    hd["Message"] = ascii_only(text)[:1000].replace("\n", " ")
                    hd["Filename"] = Path(image).name
                    requests.put(f"{server}/{topic}", data=Path(image).read_bytes(), headers=hd, timeout=25)
                else:
                    requests.post(f"{server}/{topic}", data=text.encode("utf-8"), headers=hd, timeout=15)
            except Exception as e:
                LOG("push failed", e)
        threading.Thread(target=send, daemon=True).start()

    def do_push_setup(self, d, job, alive):
        if d.get("off"):
            self.setopt("push_alerts", False)
            self.reply("Phone push alerts off.", job)
            return
        self.setopt("push_alerts", True)
        topic = self.push_topic()
        server = self.cfg.get("push_server", "https://ntfy.sh").rstrip("/")
        self.emit("sys", f"Phone alerts topic:  {topic}")
        self.emit("links", [["Open my alert page (also works in Safari)", f"{server}/{topic}"]])
        self.reply("On your iPhone, install the free app called ntfy from the App Store. Open it, tap plus, and type "
                   "the topic shown on the screen. I've sent a test alert.", job)
        self.push(f"{self.name} connected", f"Phone alerts are working, {self.addr()}.", tags="white_check_mark")

    # ------------------------------------------------------------- camera: intruder alert, night watch, live view
    def camera_hook(self, cam, frame, now):
        """Called by the camera loop for every frame."""
        st = cam.__dict__.setdefault("more", {"face_t": 0.0, "stranger": 0, "prev": None, "moving": 0,
                                               "alert_t": 0.0, "night_t0": now})
        intr = self.opt("intruder_alert", False) and cam.ref is not None
        if intr and now - st["face_t"] > 1.5:
            st["face_t"] = now
            small = cam.cv2.resize(frame, (640, 480))
            fs = cam.faces(small)
            if len(fs):
                owner = any(cam.is_owner(small, f) for f in fs[:2])
                if owner:
                    cam.last_seen, st["stranger"] = now, 0
                elif now - (cam.last_seen or 0) > 10:
                    st["stranger"] += 1
                    if st["stranger"] >= 3 and now - st["alert_t"] > 300:
                        st["alert_t"], st["stranger"] = now, 0
                        threading.Thread(target=self.on_intruder, args=(frame.copy(), "intruder"), daemon=True).start()
            else:
                st["stranger"] = 0
        if self.night_active():
            cv2 = cam.cv2
            g = cv2.GaussianBlur(cv2.cvtColor(cv2.resize(frame, (160, 120)), cv2.COLOR_BGR2GRAY), (7, 7), 0)
            prev = st["prev"]
            st["prev"] = g
            if prev is None or now - st["night_t0"] < 12:
                return
            ratio = float((cv2.absdiff(g, prev) > 28).mean())
            if ratio > float(self.cfg.get("night_watch_sensitivity", 0.03)):
                st["moving"] += 1
            else:
                st["moving"] = max(0, st["moving"] - 1)
            if st["moving"] >= 3 and now - st["alert_t"] > 120 and now - (cam.last_seen or 0) > 20:
                st["alert_t"], st["moving"] = now, 0
                threading.Thread(target=self.on_intruder, args=(frame.copy(), "motion"), daemon=True).start()
        else:
            st["night_t0"] = now
            st["prev"] = None

    def night_active(self):
        if self.opt("night_watch", False):
            return True
        hrs = self.cfg.get("night_watch_hours") or []
        if self.opt("night_watch_auto", False) and len(hrs) == 2:
            h = dt.datetime.now().hour
            return h >= hrs[0] or h < hrs[1]
        return False

    def on_intruder(self, frame, kind):
        import cv2
        folder = dated_dir(str(Path.home() / "Pictures"), "Lalitha Security")
        f = folder / f"{kind} {dt.datetime.now():%Y-%m-%d %H-%M-%S}.jpg"
        cv2.imwrite(str(f), frame)
        self.grant(f, 60 * 24 * 7)
        when = dt.datetime.now().strftime("%I:%M %p").lstrip("0")
        if kind == "intruder":
            msg = f"Someone who isn't {self.cfg.get('your_name', 'you')} is at the PC ({when}). Photo saved."
            title = "Intruder alert"
        else:
            msg = f"Movement in front of the camera at {when}. Photo saved."
            title = "Night watch: movement"
        ev = self.saved.get("security_events") or []
        ev.append({"t": dt.datetime.now().isoformat(timespec="seconds"), "kind": kind, "photo": str(f)})
        self.saved["security_events"] = ev[-100:]
        self.save_state()
        self.emit("sys", title.upper() + "  " + msg)
        self.emit("files", [str(f)])
        self.push(title, msg, image=str(f), priority=5, tags="rotating_light")
        self.echo_alert(f"{title}. {msg}", urgent=True)
        if kind == "intruder" and self.cfg.get("intruder_lock", True):
            plat.lock_screen()
        if kind == "motion" and self.cfg.get("night_watch_siren", False):
            self.alarm(20)
        LOG(title, f)

    def camera_needed(self):
        return any(self.opt(k, False) for k in ("face_mode", "gestures", "intruder_alert")) or self.night_active() or \
            time.time() < self._cam_view_until or time.time() < getattr(self, "_live_until", 0)

    def camera_watchdog(self):
        if self.camera is not None and not self.camera_needed():
            try:
                self.camera.stop()
            except Exception:
                pass
            self.camera = None
        elif self.camera is None and (self.night_active() or self.opt("intruder_alert", False)):
            self.start_camera()

    def live_frame_jpeg(self, quality=55, max_side=800):
        """Latest camera frame as JPEG, for the silent live feed. Keeps the camera on."""
        import cv2
        self._live_until = time.time() + 12
        cam = self.start_camera()
        if not cam:
            return None
        fr = getattr(cam, "last_frame", None)
        if fr is None:
            return None
        h, w = fr.shape[:2]
        if max(h, w) > max_side:
            s = max_side / max(h, w)
            fr = cv2.resize(fr, (int(w * s), int(h * s)))
        ok, buf = cv2.imencode(".jpg", fr, [cv2.IMWRITE_JPEG_QUALITY, quality])
        return buf.tobytes() if ok else None

    def live_audio_on(self, on):
        """Start/stop tapping the mic for the live feed (uses the wake-word mic stream; no beep, no recording)."""
        self._audio_live = on
        if on:
            self._live_until = time.time() + 12
            if not hasattr(self, "_audio_buf"):
                from collections import deque
                self._audio_buf = deque(maxlen=120)
            self._audio_buf.clear()

    def feed_audio(self, frame):
        """Called from the mic listener for every frame while the live feed is on."""
        if getattr(self, "_audio_live", False):
            try:
                self._audio_buf.append(bytes(frame.tobytes()))
            except Exception:
                pass

    def camera_jpeg(self):
        """One live picture from the camera (for the phone app)."""
        import cv2
        self._cam_view_until = time.time() + 30
        cam = self.start_camera()
        if not cam:
            return None
        for _ in range(30):
            fr = getattr(cam, "last_frame", None)
            if fr is not None:
                ok, buf = cv2.imencode(".jpg", cv2.resize(fr, (640, 480)), [cv2.IMWRITE_JPEG_QUALITY, 70])
                return buf.tobytes() if ok else None
            time.sleep(0.1)
        return None

    def do_intruder_mode(self, d, job, alive):
        if d["on"] and not (DATA / "face_id.npy").exists():
            self.reply("First I need to learn your face, so I know who is a stranger. Say 'learn my face'.", job)
            return
        self.setopt("intruder_alert", d["on"])
        if d["on"]:
            if not self.start_camera():
                self.setopt("intruder_alert", False)
                self.reply(self.camera_problem(), job)
                return
            self.reply("Intruder alert on. If someone else sits at this PC while you're away, I'll take a photo, "
                       "lock the screen and alert your iPhone." + ("" if self.saved.get("push_seen") else
                                                                    " Say 'set up phone alerts' if you haven't."), job)
        else:
            self.reply("Intruder alert off.", job)

    def do_night_watch(self, d, job, alive):
        self.setopt("night_watch", d["on"])
        if d["on"]:
            if not self.start_camera():
                self.setopt("night_watch", False)
                self.reply(self.camera_problem(), job)
                return
            self.reply("Night watch on. Point the camera at the room. If anything moves, I'll take a photo and alert "
                       "your iPhone. Say 'night watch off' in the morning.", job)
        else:
            self.reply("Night watch off. Good morning.", job)

    # ------------------------------------------------------------- alarm sound
    def alarm(self, seconds=30):
        self._alarm_stop = False

        def run():
            end = time.time() + seconds
            try:
                plat.set_volume(100)
            except Exception:
                pass
            while time.time() < end and not self._alarm_stop:
                plat.beep("error")
                time.sleep(0.35)
                plat.beep("warn")
                time.sleep(0.45)
        threading.Thread(target=run, daemon=True).start()

    # ------------------------------------------------------------- remote access from anywhere
    def remote_ips(self):
        out = []
        try:
            import psutil
            for name, addrs in psutil.net_if_addrs().items():
                for a in addrs:
                    if a.family == 2 and a.address.startswith("100."):
                        second = int(a.address.split(".")[1])
                        if 64 <= second <= 127:
                            out.append(a.address)
        except Exception:
            pass
        return out

    def do_remote_info(self, d, job, alive):
        ips = self.remote_ips()
        if ips:
            url = f"http://{ips[0]}:8765"
            self.emit("links", [["Lalitha from anywhere (Tailscale)", url]])
            self.reply(f"Tailscale is connected. On your iPhone, with Tailscale turned on, open {url} . It works "
                       "from anywhere, on mobile data too, and it's private to your devices.", job)
        else:
            self.reply("To use me away from home: install the free app Tailscale on this PC and on your iPhone, and "
                       "sign in with the same Google account on both. Then say 'remote access' again and I'll give you "
                       "the address. It's private: only your own devices can reach me.", job)

    # ------------------------------------------------------------- diagnostics / threat scan
    @staticmethod
    def sh(cmd, timeout=20):
        import subprocess
        kw = {"capture_output": True, "text": True, "timeout": timeout}
        if plat.IS_WIN:
            kw["creationflags"] = 0x08000000
        try:
            return subprocess.run(cmd, **kw).stdout or ""
        except Exception:
            return ""

    def lan_devices(self):
        out = self.sh(["arp", "-a"])
        devs = {}
        for line in out.splitlines():
            m = re.search(r"(\d+\.\d+\.\d+\.\d+)\D+([0-9a-f]{1,2}[:-][0-9a-f]{1,2}[:-][0-9a-f]{1,2}[:-][0-9a-f]{1,2}[:-]"
                          r"[0-9a-f]{1,2}[:-][0-9a-f]{1,2})", line, re.I)
            if m:
                ip, mac = m.group(1), m.group(2).lower().replace("-", ":")
                if mac.startswith(("ff:ff", "01:00:5e", "33:33")) or ip.endswith(".255") or ip.startswith("224."):
                    continue
                devs[mac] = ip
        return devs

    def do_diagnostics(self, d, job, alive):
        a = self.addr()
        self.speaker.say(f"Running full diagnostics, {a}.", wait=False)
        ok, warn = [], []
        try:
            import psutil
            cpu = psutil.cpu_percent(interval=1)
            ram = psutil.virtual_memory().percent
            (warn if ram > 88 else ok).append(f"Memory {ram:.0f}% used")
            (warn if cpu > 85 else ok).append(f"Processor {cpu:.0f}%")
            b = psutil.sensors_battery()
            if b:
                (warn if b.percent < 20 and not b.power_plugged else ok).append(
                    f"Battery {b.percent:.0f}%{' charging' if b.power_plugged else ''}")
            for p in psutil.disk_partitions(all=False):
                try:
                    u = psutil.disk_usage(p.mountpoint)
                    if u.total < 4e9:
                        continue
                    (warn if u.percent > 90 else ok).append(f"Drive {p.mountpoint.rstrip(chr(92))} {u.free / 1e9:.0f} GB free")
                except Exception:
                    pass
            up = (time.time() - psutil.boot_time()) / 86400
            (warn if up > 7 else ok).append(f"Running {up:.1f} days since restart" + (" - a restart helps" if up > 7 else ""))
            procs = sorted(psutil.process_iter(["name", "memory_info"]),
                           key=lambda p: -(p.info["memory_info"].rss if p.info.get("memory_info") else 0))[:3]
            ok.append("Heaviest apps: " + ", ".join(f"{p.info['name']} {p.info['memory_info'].rss / 1e9:.1f} GB"
                                                     for p in procs if p.info.get("memory_info")))
        except Exception as e:
            LOG("diag psutil", e)
        if plat.IS_WIN:
            mp = self.sh(["powershell", "-NoProfile", "-Command",
                          "Get-MpComputerStatus | Select-Object AntivirusEnabled,RealTimeProtectionEnabled,"
                          "AntivirusSignatureAge,QuickScanAge | ConvertTo-Json"], 30)
            info = parse_json(mp) or {}
            if info:
                if info.get("AntivirusEnabled") and info.get("RealTimeProtectionEnabled"):
                    ok.append("Windows Security antivirus on")
                else:
                    warn.append("Windows Security real-time protection is OFF")
                if (info.get("AntivirusSignatureAge") or 0) > 3:
                    warn.append(f"Virus definitions are {info['AntivirusSignatureAge']} days old - run Windows Update")
                if (info.get("QuickScanAge") or 0) > 14:
                    warn.append(f"No virus scan for {info['QuickScanAge']} days")
            fw = self.sh(["netsh", "advfirewall", "show", "allprofiles", "state"])
            if fw:
                (ok if fw.upper().count("OFF") == 0 else warn).append(
                    "Firewall on" if fw.upper().count("OFF") == 0 else "Firewall is OFF for some networks")
        elif plat.IS_MAC:
            fw = self.sh(["/usr/libexec/ApplicationFirewall/socketfilterfw", "--getglobalstate"])
            (ok if "enabled" in fw.lower() else warn).append("Firewall on" if "enabled" in fw.lower() else "Firewall is off")
            gk = self.sh(["spctl", "--status"])
            (ok if "enabled" in gk else warn).append("Gatekeeper on" if "enabled" in gk else "Gatekeeper is off")
        devs = self.lan_devices()
        known = set(self.saved.get("lan_known") or [])
        if devs:
            new = [m for m in devs if m not in known]
            if known and new:
                warn.append(f"{len(new)} new device{'s' if len(new) > 1 else ''} on your Wi-Fi since the last scan: "
                            + ", ".join(devs[m] for m in new[:5]))
            else:
                ok.append(f"{len(devs)} devices on your network" + ("" if known else " (saved as the normal list)"))
            self.saved["lan_known"] = sorted(known | set(devs))
        t0 = time.time()
        net = features.internet_ok(3)
        lat = (time.time() - t0) * 1000
        (ok if net else warn).append(f"Internet {'online, ' + str(int(lat)) + ' ms' if net else 'offline'}")
        try:
            self.ollama.models()
            ok.append("Offline AI core online")
        except Exception:
            warn.append("Offline AI (Ollama) is not running")
        lb = self.saved.get("last_backup")
        if lb:
            days = (dt.datetime.now() - dt.datetime.fromisoformat(lb)).days
            (warn if days > 3 else ok).append(f"Last backup {days} day{'s' if days != 1 else ''} ago")
        else:
            warn.append("No backup yet - say 'backup now'")
        if not self.has_pin() and not (DATA / "voice_id.npy").exists():
            warn.append("Voice-signed commands have no PIN or voice yet")
        self.save_state()
        level = "ALL CLEAR" if not warn else ("LOW" if len(warn) <= 2 else "ELEVATED")
        report = [f"DIAGNOSTICS  ·  THREAT LEVEL: {level}", ""] + [f"[ OK ] {x}" for x in ok] + \
                 [f"[ !! ] {x}" for x in warn]
        self.emit("jarvis", "\n".join(report))
        self.last_answer = "\n".join(report)
        if warn:
            say = f"Diagnostics complete, {a}. {len(warn)} item{'s' if len(warn) > 1 else ''} need attention: " + \
                  ". ".join(warn[:3]) + "."
        else:
            say = f"Diagnostics complete. All systems nominal, {a}. No threats detected."
        self.speaker.say(say, wait=False)

    # ------------------------------------------------------------- emergency protocol
    def emergency_contacts(self):
        return self.saved.get("emergency_contacts") or self.cfg.get("emergency_contacts") or []

    def do_emergency_contact(self, d, job, alive):
        if d.get("list"):
            cs = self.emergency_contacts()
            self.reply("Emergency contacts: " + ", ".join(f"{c['name']} {c['phone']}" for c in cs) if cs else
                       "No emergency contacts yet. Say 'add emergency contact Amma 98765 43210'.", job)
            return
        t = d["text"]
        digits = re.sub(r"\D", "", t)[-10:]
        name = re.sub(r"[\d+\-() ]{6,}", " ", t).strip(" ,.") or "Contact"
        if len(digits) != 10:
            self.reply("Please say the name and a 10-digit mobile number.", job)
            return
        cs = [c for c in self.emergency_contacts() if c["phone"] != digits] + [{"name": name.title(), "phone": digits}]
        self.saved["emergency_contacts"] = cs[-5:]
        self.save_state()
        self.reply(f"Saved {name.title()} as an emergency contact.", job)

    def do_emergency(self, d, job, alive):
        cs = self.emergency_contacts()
        self.emergency = {"cancel": False}
        em = self.emergency
        self.reply(f"Emergency protocol in 10 seconds. Say 'cancel emergency' to stop. "
                   "If you are in danger or hurt, dial 112 now.", job)

        def run():
            for _ in range(10):
                if em["cancel"]:
                    return
                plat.beep("warn")
                time.sleep(1)
            if em["cancel"]:
                return
            loc = self.cfg.get("emergency_location") or self.cfg.get("business_address", "")
            from urllib.parse import quote_plus
            maps = f"https://maps.google.com/?q={quote_plus(loc)}" if loc else ""
            me = self.cfg.get("your_name", "")
            msg = (f"EMERGENCY ALERT from {me}'s assistant {self.name}: {me} has asked for help at "
                   f"{dt.datetime.now():%I:%M %p}. Location: {loc} {maps}. Please call {me} now"
                   f"{' on ' + self.cfg.get('business_phone') if self.cfg.get('business_phone') else ''}.")
            self.push("EMERGENCY", msg, priority=5, tags="sos")
            if self.cfg.get("alexa_relay", True):
                self.alexa_say(f"announce Emergency. {me} needs help now. Please check on {me}.")
            self.alarm(40)
            sent = []
            for c in cs:
                if em["cancel"]:
                    break
                if self.whatsapp_send(c["phone"], msg):
                    sent.append(c["name"])
            self.emit("sys", "EMERGENCY  alert sent to: " + (", ".join(sent) if sent else "phone alerts only"))
            if not cs:
                self.speaker.say("Emergency alert sent to your phone. Add family numbers by saying add emergency contact.",
                                 wait=False, force=True)
            else:
                self.speaker.say(f"Emergency messages sent to {', '.join(sent) or 'nobody - WhatsApp did not open'}. "
                                 "Help is being called.", wait=False, force=True)
        threading.Thread(target=run, daemon=True).start()

    def do_emergency_cancel(self, d, job, alive):
        if self.emergency:
            self.emergency["cancel"] = True
        self._alarm_stop = True
        self.reply("Emergency cancelled. Glad you're okay.", job)

    def whatsapp_send(self, phone, text, wait=None):
        """Open WhatsApp with the message for this number and press Enter to send it."""
        from urllib.parse import quote
        num = "91" + re.sub(r"\D", "", phone)[-10:]
        app = f"whatsapp://send?phone={num}&text={quote(text)}"
        web = f"https://web.whatsapp.com/send?phone={num}&text={quote(text)}"
        try:
            use_app = True
            if plat.IS_WIN:
                import winreg
                try:
                    winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, "whatsapp")
                except OSError:
                    use_app = False
            elif plat.IS_MAC:
                use_app = Path("/Applications/WhatsApp.app").exists()
            H.open_path(app if use_app else web)
            time.sleep(wait or (7 if use_app else 18))
            plat.press("enter")
            time.sleep(1.5)
            return True
        except Exception as e:
            LOG("whatsapp send", e)
            return False

    # ------------------------------------------------------------- mission mode
    CHECKLISTS = {
        "haldi": ["Yellow/marigold backdrop and frame", "Haldi seating (low chairs/charpai)", "Marigold strings and urli",
                  "Haldi bowls and trays", "Floor mats / sheets to protect the floor", "Props: umbrellas, kettles, cycle"],
        "wedding": ["Mandap structure and fabric", "Entrance arch and pathway", "Stage backdrop and sofa",
                    "Fresh flowers order (2 days before)", "Lighting and generator backup", "Photo booth"],
        "sangeet": ["Dance floor and stage lights", "LED / truss backdrop", "Sound system coordination",
                    "Lounge seating", "Neon signs and props"],
        "birthday": ["Theme backdrop and name board", "Balloon arch", "Cake table setup", "Kids' props/games corner",
                     "Return gift table"],
        "reception": ["Stage backdrop and sofa", "Entrance decor", "Centre pieces", "Lighting", "Photo booth"],
        "default": ["Confirm final design with customer", "Materials and flowers list", "Team and vehicle",
                    "Tools, cable ties, tape, extension boards", "Setup photos for Instagram"],
    }

    def checklist_for(self, title):
        t = title.lower()
        for k, v in self.CHECKLISTS.items():
            if k in t:
                return v + self.CHECKLISTS["default"][-3:]
        return self.CHECKLISTS["default"]

    def event_weather(self, day):
        import requests
        try:
            r = requests.get("https://api.open-meteo.com/v1/forecast", timeout=8, params={
                "latitude": self.cfg["latitude"], "longitude": self.cfg["longitude"], "timezone": "Asia/Kolkata",
                "daily": "weather_code,temperature_2m_max,precipitation_probability_max", "forecast_days": 16})
            dd = r.json()["daily"]
            i = dd["time"].index(day.isoformat())
            wc = features.WMO.get(dd["weather_code"][i], "mixed weather")
            return f"{wc}, up to {dd['temperature_2m_max'][i]:.0f}°C, rain chance {dd['precipitation_probability_max'][i]}%"
        except Exception:
            return ""

    def do_mission(self, d, job, alive):
        e = self.events.find(d["query"], self.customers)
        if not e:
            self.reply(f"I couldn't find an event matching {d['query']}. Add it first, for example: add event "
                       "Radisson wedding on 23 February at Radisson Blu.", job)
            return
        a = self.addr()
        day, n = e["d"], e["days"]
        lines = [f"MISSION: {e['title'].upper()}", f"Date: {day:%A %d %B %Y}  ({'TODAY' if n == 0 else 'TOMORROW' if n == 1 else str(n) + ' days to go' if n > 0 else 'done'})"]
        if e.get("venue"):
            lines.append(f"Venue: {e['venue']}")
        cust = None
        if e.get("source") == "customer":
            cust = next((c for c in self.customers.active() if c["id"] == e["id"]), None)
        if cust:
            lines.append(f"Customer: {cust.get('name')} {cust.get('phone', '')}")
            if cust.get("notes"):
                lines.append(f"Notes: {cust['notes'][:300]}")
        w = self.event_weather(day) if 0 <= n <= 15 else ""
        if w:
            lines.append(f"Weather forecast: {w}")
        lines += ["", "CHECKLIST"] + [f"[ ] {x}" for x in self.checklist_for(e["title"])]
        plan = [(7, "confirm design, advance payment and final headcount"), (3, "order flowers and materials, book vehicle"),
                (1, "send job sheet to the team, load materials, charge lights"), (0, "reach the venue 4 hours early")]
        lines += ["", "TIMELINE"]
        added = 0
        for before, task in plan:
            when = dt.datetime.combine(day - dt.timedelta(days=before), dt.time(9, 0))
            lab = "Event day" if before == 0 else f"{before} day{'s' if before > 1 else ''} before ({when:%d %b})"
            lines.append(f"{lab}: {task}")
            if when > dt.datetime.now() and self.opt("mission_reminders", True):
                key = f"{e['id']}:{before}"
                done = set(self.saved.get("mission_keys") or [])
                if key not in done:
                    self.reminders.add(when, f"{e['title']}: {task}")
                    done.add(key)
                    self.saved["mission_keys"] = list(done)[-300:]
                    added += 1
        self.save_state()
        lines += ["", "Say 'send job sheet for " + e["title"].split()[0] + " to the team' to brief your team."]
        txt = "\n".join(lines)
        self.emit("jarvis", txt)
        self.last_answer = txt
        say = f"Mission {e['title']} is {'today' if n == 0 else 'tomorrow' if n == 1 else f'in {n} days'}, {a}."
        if w:
            say += f" Forecast: {w}."
        if added:
            say += f" I've set {added} timeline reminder{'s' if added > 1 else ''}."
        self.speaker.say(say + " The checklist is on the screen.", wait=False)

    # ------------------------------------------------------------- wake-up protocol
    def do_wakeup_schedule(self, d, job, alive):
        self.saved["wakeup_time"] = d["time"]
        self.save_state()
        if d["time"]:
            h, m = map(int, d["time"].split(":"))
            t = dt.time(h, m).strftime("%I:%M %p").lstrip("0")
            steps = ", ".join(self.protocols.get("wake up", []))
            self.reply(f"Wake-up protocol set for {t} every day: {steps}. Change the steps with "
                       "'create protocol wake up: ...'.", job)
        else:
            self.reply("Daily wake-up protocol off.", job)

    # ------------------------------------------------------------- market prices (gold, silver, your flower rates)
    def metal_prices(self):
        """International gold/silver in rupees per 10 g / per kg (free goldprice.org feed)."""
        import requests
        cache = getattr(self, "_metal", None)
        if cache and time.time() - cache[0] < 900:
            return cache[1]
        r = requests.get("https://data-asg.goldprice.org/dbXRates/INR", headers=UA, timeout=8)
        it = r.json()["items"][0]
        oz = 31.1035
        res = {"gold10": it["xauPrice"] / oz * 10, "silverkg": it["xagPrice"] / oz * 1000,
               "gold_chg": it.get("pcXau", 0.0), "silver_chg": it.get("pcXag", 0.0)}
        self._metal = (time.time(), res)
        return res

    def market_log(self):
        return jload("market.json", {})

    def do_market_log(self, d, job, alive):
        m = self.market_log()
        item = d["item"].lower()
        hist = m.setdefault(item, [])
        hist.append({"date": dt.date.today().isoformat(), "price": d["price"], "unit": d["unit"]})
        m[item] = hist[-120:]
        jsave("market.json", m)
        prev = next((h for h in reversed(hist[:-1]) if h["date"] != hist[-1]["date"]), None)
        extra = ""
        if prev:
            ch = d["price"] - prev["price"]
            extra = f" That's {'up' if ch > 0 else 'down'} {inr(abs(ch))} from {fmt_day(dt.date.fromisoformat(prev['date']))}." \
                if ch else " Same as last time."
        self.reply(f"Noted: {item} {inr(d['price'])}{' per ' + d['unit'] if d['unit'] else ''} today.{extra}", job)

    def ticker_items(self):
        out = []
        try:
            mp = self.metal_prices()
            out.append(f"GOLD 24K {inr(mp['gold10'])}/10g {mp['gold_chg']:+.1f}%")
            out.append(f"SILVER {inr(mp['silverkg'])}/kg {mp['silver_chg']:+.1f}%")
        except Exception:
            pass
        for item, hist in list(self.market_log().items())[:8]:
            if hist:
                h = hist[-1]
                out.append(f"{item.upper()} {inr(h['price'])}{'/' + h['unit'] if h.get('unit') else ''}")
        return out

    def do_market(self, d, job, alive):
        t = d["text"]
        parts = []
        if not re.search(r"\bflower\b", t) or re.search(r"gold|silver|market", t):
            try:
                mp = self.metal_prices()
                if "silver" not in t or "gold" in t or "market" in t:
                    parts.append(f"Gold, 24 carat international rate: about {inr(mp['gold10'])} per 10 grams "
                                 f"({mp['gold_chg']:+.1f}% today). Shops in India usually charge about "
                                 f"{inr(mp['gold10'] * 1.09)} with duty and GST.")
                if "silver" in t or "market" in t:
                    parts.append(f"Silver: about {inr(mp['silverkg'])} per kg international.")
            except Exception:
                parts.append("I can't get gold and silver prices right now; I need the internet.")
        m = self.market_log()
        if m and re.search(r"flower|market", t):
            fl = [f"{k} {inr(v[-1]['price'])}{' per ' + v[-1]['unit'] if v[-1].get('unit') else ''} "
                  f"({fmt_day(dt.date.fromisoformat(v[-1]['date']))})" for k, v in m.items() if v]
            parts.append("Your logged prices: " + "; ".join(fl[:10]) + ".")
        elif re.search(r"flower", t):
            parts.append("You haven't logged flower prices yet. Say, for example, 'marigold price today 450 per kg'.")
        self.reply(" ".join(parts), job)

    # ------------------------------------------------------------- team / staff job sheets
    def team(self):
        return self.saved.get("team") or []

    def do_team_add(self, d, job, alive):
        t = d["text"]
        digits = re.sub(r"\D", "", t)[-10:]
        rest = re.sub(r"[\d+\-() ]{6,}", " ", t).strip(" ,.")
        words = rest.split()
        roles = r"(florist|electrician|lights?|helpers?|driver|carpenter|tent|sound|dj|cook|supervisor|manager|vendor|" \
                r"designer|painter|worker|balloons?|fabric|supplier)"
        role = " ".join(w for w in words if re.fullmatch(roles, w.lower()))
        name = " ".join(w for w in words if not re.fullmatch(roles, w.lower())) or "Team member"
        if len(digits) != 10:
            self.reply("Please say the name, a 10-digit number and their work, for example: add team member Ravi "
                       "98765 43210 florist.", job)
            return
        tm = [x for x in self.team() if x["phone"] != digits] + [{"name": name.title(), "phone": digits, "role": role}]
        self.saved["team"] = tm
        self.save_state()
        self.reply(f"Added {name.title()}{' (' + role + ')' if role else ''} to your team. You have {len(tm)} now.", job)

    def do_team_remove(self, d, job, alive):
        tm = self.team()
        names = {x["name"].lower(): x for x in tm}
        k = difflib.get_close_matches(d["name"].lower(), list(names), 1, 0.6)
        if not k:
            self.reply(f"{d['name']} isn't in your team list.", job)
            return
        self.saved["team"] = [x for x in tm if x is not names[k[0]]]
        self.save_state()
        self.reply(f"Removed {names[k[0]]['name']} from your team.", job)

    def do_team_list(self, d, job, alive):
        tm = self.team()
        if not tm:
            self.reply("Your team list is empty. Say 'add team member Ravi 98765 43210 florist'.", job)
            return
        self.emit("sys", "TEAM: " + "  ·  ".join(f"{x['name']} {x.get('role', '')} {x['phone']}" for x in tm))
        self.reply(f"You have {len(tm)} team members: " + ", ".join(x["name"] for x in tm) + ".", job)

    def build_job_sheet(self, query):
        if query and query not in ("tomorrow", "today"):
            e = self.events.find(query, self.customers)
            evs = [e] if e else []
        else:
            target = dt.date.today() + dt.timedelta(days=0 if query == "today" else 1)
            evs = [e for e in self.events.all_upcoming(self.customers, days=2) if e["d"] == target]
        if not evs:
            return None, []
        lines = []
        for e in evs:
            lines.append(f"*{e['title']}*  -  {e['d']:%a %d %b}")
            if e.get("venue"):
                lines.append(f"Venue: {e['venue']}")
            cust = next((c for c in self.customers.active() if c["id"] == e["id"]), None) \
                if e.get("source") == "customer" else None
            if cust and cust.get("notes"):
                lines.append(f"Work: {cust['notes'][:400]}")
            lines.append("Checklist: " + ", ".join(self.checklist_for(e["title"])[:6]))
            lines.append("")
        sheet = f"JOB SHEET from {self.cfg.get('business_name')}\n\n" + "\n".join(lines) + \
            f"Report time: 4 hours before the event. Questions: call {self.cfg.get('your_name')} " \
            f"{self.cfg.get('business_phone', '')}."
        return sheet, evs

    def do_job_sheet(self, d, job, alive):
        sheet, evs = self.build_job_sheet(d["query"])
        if not sheet:
            self.reply("I don't see any events " + (f"matching {d['query']}." if d["query"] else "tomorrow."), job)
            return
        self.emit("jarvis", sheet)
        H.copy_to_clipboard(sheet)
        tm = self.team()
        if not d.get("send") or not tm:
            self.reply("Job sheet ready and copied." + ("" if tm else " Add your team with 'add team member' and I'll "
                                                                       "send it to everyone on WhatsApp."), job)
            return
        if self.cfg.get("team_auto_send", True):
            self.reply(f"Sending the job sheet to {len(tm)} people on WhatsApp. Please don't touch the mouse for a moment.", job)
            self.speaker.wait()
            sent = [x["name"] for x in tm if self.whatsapp_send(x["phone"], sheet)]
            self.reply(f"Sent to {', '.join(sent)}." if sent else "WhatsApp didn't open. I've copied the job sheet.", job)
        else:
            from urllib.parse import quote
            self.emit("links", [[f"WhatsApp {x['name']}", f"https://wa.me/91{x['phone']}?text={quote(sheet)}"] for x in tm])
            self.reply("Tap each name to send the job sheet.", job)

    # ------------------------------------------------------------- daily business report
    def do_business_report(self, d, job, alive):
        today = dt.date.today()
        week_ago = (today - dt.timedelta(days=7)).isoformat()
        cs = self.customers.active()
        new_today = [c for c in cs if c.get("created", "")[:10] == today.isoformat()]
        new_week = [c for c in cs if c.get("created", "")[:10] >= week_ago]
        evs = self.events.all_upcoming(self.customers, days=7)
        follow = [c for c in cs if c.get("status") == "lead" and c.get("created", "")[:10] <= (today - dt.timedelta(days=2)).isoformat()
                  and (not c.get("date") or c["date"] >= today.isoformat())]
        lines = [f"BUSINESS REPORT  ·  {today:%A %d %B}", "",
                 f"New leads today: {len(new_today)}" + (f" ({', '.join(c['name'] for c in new_today[:5])})" if new_today else ""),
                 f"New leads this week: {len(new_week)}",
                 f"Events in the next 7 days: {len(evs)}"]
        lines += [f"  - {fmt_day(e['d'])}: {e['title']}{' @ ' + e['venue'] if e.get('venue') else ''}" for e in evs[:6]]
        if follow:
            lines.append(f"Leads waiting for a follow-up: {len(follow)} ({', '.join(c['name'] for c in follow[:5])})")
        bill = None
        if self.billing_ready():
            try:
                bill = self.billing_get("summary", {"period": "today"})
                pend = self.billing_get("invoices", {"status": "unpaid", "limit": 50})
                lines.append(f"Billing today: sales {inr(bill.get('sales_total', 0))}, collected {inr(bill.get('paid_total', 0))}")
                if isinstance(pend, list) and pend:
                    lines.append(f"Pending payments: {len(pend)} invoices, {inr(sum(float(x.get('balance', 0) or 0) for x in pend))}")
            except Exception as e:
                LOG("billing report", e)
        ex = self.expenses_in(today.replace(day=1), today)
        if ex:
            lines.append(f"Expenses this month: {inr(sum(x.get('total', 0) for x in ex))} ({len(ex)} bills)")
        wishes = self.wishes_on(today + dt.timedelta(days=1))
        if wishes:
            lines.append("Tomorrow's wishes: " + ", ".join(f"{w['name']} ({w['kind']})" for w in wishes))
        try:
            rem = [r for r in self.reminders.upcoming() if r["when"][:10] == (today + dt.timedelta(days=1)).isoformat()]
            if rem:
                lines.append(f"Reminders tomorrow: {len(rem)}")
        except Exception:
            pass
        txt = "\n".join(lines)
        self.emit("jarvis", txt)
        self.last_answer = txt
        self.push("Business report", txt[:900], tags="bar_chart")
        say = f"Today's report, {self.addr()}: {len(new_today)} new lead{'s' if len(new_today) != 1 else ''}, " \
              f"{len(evs)} event{'s' if len(evs) != 1 else ''} this week"
        if follow:
            say += f", and {len(follow)} lead{'s' if len(follow) > 1 else ''} waiting for your call"
        self.speaker.say(say + ". The full report is on the screen.", wait=False)

    # ------------------------------------------------------------- competitor watch
    def do_competitor_add(self, d, job, alive):
        tgt = d["target"].strip()
        m = re.search(r"instagram(?:\.com)?[/ ]+@?([\w.]+)", tgt, re.I) or re.match(r"^@([\w.]+)$", tgt)
        if m:
            item = {"kind": "instagram", "id": m.group(1).lower()}
        else:
            url = tgt if tgt.startswith("http") else "https://" + tgt.replace(" ", "")
            item = {"kind": "web", "id": url}
        cs = [c for c in (self.saved.get("competitors") or []) if c["id"] != item["id"]] + [item]
        self.saved["competitors"] = cs[-15:]
        self.save_state()
        self.reply(f"Watching {item['id']}. I'll check it every week and tell you what changed. Say 'check competitors' "
                   "anytime.", job)
        threading.Thread(target=self.competitor_snapshot, args=(item,), daemon=True).start()

    def do_competitor_remove(self, d, job, alive):
        cs = self.saved.get("competitors") or []
        keep = [c for c in cs if d["target"].lower().replace(" ", "") not in c["id"].lower()]
        self.saved["competitors"] = keep
        self.save_state()
        self.reply("Removed." if len(keep) < len(cs) else "I wasn't watching that.", job)

    def competitor_snapshot(self, item):
        import requests
        snap = jload("competitors.json", {})
        old = snap.get(item["id"], {})
        new = {"t": dt.datetime.now().isoformat(timespec="seconds")}
        if item["kind"] == "instagram":
            r = requests.get(f"https://www.instagram.com/{item['id']}/", headers=UA, timeout=15)
            m = re.search(r'<meta (?:property|name)="og:description" content="([^"]+)"', r.text)
            desc = htmlmod.unescape(m.group(1)) if m else ""
            nums = {}
            for k in ("Followers", "Following", "Posts"):
                mm = re.search(r"([\d.,]+[KkMm]?) " + k, desc)
                if mm:
                    nums[k.lower()] = mm.group(1)
            new.update(nums)
            new["text"] = desc
        else:
            r = requests.get(item["id"], headers=UA, timeout=15)
            new["text"] = html_text(r.text)[:20000]
        new["hash"] = hashlib.md5(new.get("text", "").encode()).hexdigest()
        snap[item["id"]] = new
        jsave("competitors.json", snap)
        return old, new

    def do_competitor_check(self, d, job, alive):
        cs = self.saved.get("competitors") or []
        if not cs:
            self.reply("You're not watching any competitors yet. Say 'watch competitor' and their website, or "
                       "'watch competitor instagram' and their Instagram name.", job)
            return
        self.speaker.say(f"Checking {len(cs)} competitor{'s' if len(cs) > 1 else ''}.", wait=False)
        report = []
        for c in cs:
            try:
                old, new = self.competitor_snapshot(c)
            except Exception as e:
                report.append(f"{c['id']}: couldn't open it ({type(e).__name__}).")
                continue
            if not old:
                report.append(f"{c['id']}: first look saved.")
                continue
            if c["kind"] == "instagram":
                ch = [f"{k} {old.get(k, '?')} -> {new.get(k, '?')}" for k in ("posts", "followers")
                      if new.get(k) and old.get(k) != new.get(k)]
                report.append(f"@{c['id']}: " + ("; ".join(ch) if ch else "no change") +
                              ("" if new.get("text") else " (Instagram hid the details this time)"))
            elif old.get("hash") == new.get("hash"):
                report.append(f"{c['id']}: no change.")
            else:
                added = [ln for ln in difflib.unified_diff(old.get("text", "").splitlines(), new["text"].splitlines(),
                                                           lineterm="", n=0) if ln.startswith("+") and not ln.startswith("+++")]
                summ = self.llm([{"role": "system", "content": "These lines were added to a competitor's website. In 1-3 "
                                                               "short sentences, say what's new (offers, prices, services, "
                                                               "events). Plain text."},
                                 {"role": "user", "content": "\n".join(added)[:5000] or "(only removals)"}], temperature=0.2)
                report.append(f"{c['id']}: {summ.strip()}")
        txt = "COMPETITOR WATCH\n" + "\n".join("- " + r for r in report)
        self.emit("jarvis", txt)
        self.last_answer = txt
        changed = [r for r in report if "no change" not in r and "first look" not in r]
        self.speaker.say(f"{len(changed)} competitor{'s' if len(changed) != 1 else ''} changed something. Details are on the "
                         "screen." if changed else "No changes from your competitors.", wait=False)
        if changed:
            self.push("Competitor watch", txt[:900], tags="eyes")

    # ------------------------------------------------------------- reminders by place
    def do_place_note(self, d, job, alive):
        pn = self.saved.get("place_notes") or {}
        pn.setdefault(d["place"].strip(), []).append(d["text"].strip())
        self.saved["place_notes"] = pn
        self.save_state()
        self.reply(f"Okay. When you arrive at {d['place']}, I'll remind you to {d['text']}. This needs the iPhone "
                   "arrival shortcut - see PHONE_EXTRAS.txt.", job)

    def arrived(self, place):
        """Called from the iPhone (Shortcuts 'When I arrive' automation or the phone app)."""
        place = (place or "").strip()
        low = place.lower()
        out = []
        for e in self.events.all_upcoming(self.customers, days=3, include_past_days=1):
            hay = (e.get("venue", "") + " " + e["title"]).lower()
            words = [w for w in re.findall(r"[a-z]{3,}", low) if w not in ("the", "hotel", "hall", "convention")]
            if words and any(w in hay for w in words):
                out.append(f"{e['title']} ({fmt_day(e['d'])}). Checklist: " + "; ".join(self.checklist_for(e["title"])))
        pn = self.saved.get("place_notes") or {}
        for k, notes in pn.items():
            if k.lower() in low or low in k.lower() or difflib.SequenceMatcher(None, k.lower(), low).ratio() > 0.7:
                out += [f"Reminder: {n}" for n in notes]
        if not out:
            return f"Arrived at {place}. Nothing planned here."
        msg = f"At {place}: " + " | ".join(out)
        self.emit("sys", msg)
        self.push(f"At {place}", msg, tags="round_pushpin")
        return msg

    # ------------------------------------------------------------- birthdays and anniversaries
    def do_wish_date(self, d, job, alive):
        res = self.customers.search(d["name"], limit=3)
        if not res:
            self.reply(f"I couldn't find a customer called {d['name']}. Save them first.", job)
            return
        c = res[0]
        day, _ = features.parse_date(d["date"])
        if not day:
            self.reply("I didn't understand the date. Say it like 12 March.", job)
            return
        self.customers.update(c["id"], **{d["kind"]: day.strftime("%m-%d")})
        self.emit("data_changed")
        self.reply(f"Saved {c['name']}'s {d['kind']}: {day:%d %B}. I'll draft a wish on the day.", job)

    def wishes_on(self, day):
        md = day.strftime("%m-%d")
        out = []
        for c in self.customers.active():
            for kind in ("birthday", "anniversary"):
                v = c.get(kind, "")
                if v and v[-5:] == md:
                    out.append({"name": c["name"], "phone": c.get("phone", ""), "kind": kind, "years": None})
            ev = (c.get("event") or "").lower()
            if c.get("date") and "wedding" in ev and not c.get("anniversary") and c["date"][5:] == md and \
                    c["date"][:4] < str(day.year):
                out.append({"name": c["name"], "phone": c.get("phone", ""), "kind": "wedding anniversary",
                            "years": day.year - int(c["date"][:4])})
        return out

    def do_wishes(self, d, job, alive):
        today = dt.date.today()
        days = [today + dt.timedelta(days=i) for i in (range(1, 8) if d.get("week") else [1] if d.get("tomorrow") else [0])]
        found = [(day, w) for day in days for w in self.wishes_on(day)]
        if not found:
            self.reply("No birthdays or anniversaries " + ("this week." if d.get("week") else "tomorrow." if d.get("tomorrow")
                                                            else "today."), job)
            return
        from urllib.parse import quote
        links = []
        for day, w in found:
            yrs = f" (their {w['years']}{'st' if w['years'] == 1 else 'nd' if w['years'] == 2 else 'rd' if w['years'] == 3 else 'th'} year)" \
                if w.get("years") else ""
            msg = self.llm([{"role": "user", "content":
                             f"Write a short, warm WhatsApp {w['kind']} wish{yrs} from {self.cfg.get('your_name')} of "
                             f"{self.cfg.get('business_name')} to our customer {w['name']}. 2-3 lines, one or two emojis, "
                             "no sales pitch. Only the message."}], temperature=0.8).strip().strip('"')
            if w.get("phone"):
                links.append([f"Send to {w['name']} ({w['kind']}, {fmt_day(day)})",
                              f"https://wa.me/91{w['phone']}?text={quote(msg)}"])
            self.emit("jarvis", f"{w['name']} - {w['kind']} {fmt_day(day)}:\n{msg}")
        if links:
            self.emit("links", links)
        names = ", ".join(f"{w['name']}'s {w['kind']}" for _, w in found[:4])
        self.reply(f"{'Coming up' if d.get('week') else 'Today'}: {names}. I've drafted the wishes - click Send.", job)
        self.push("Wishes to send", names, tags="birthday")

    # ------------------------------------------------------------- expenses (bill scanner)
    def expenses_in(self, start, end):
        return [x for x in jload("expenses.json", []) if start.isoformat() <= x.get("date", "")[:10] <= end.isoformat()]

    def scan_bill(self, image, source="phone"):
        """Read a bill photo and log the expense. Returns a short text."""
        from PIL import Image, ImageOps
        im = ImageOps.exif_transpose(image).convert("RGB")
        im.thumbnail((1800, 1800))
        text = "\n".join(t for t, _ in plat.ocr(im))
        today = dt.date.today()
        prompt = (f"Read this shop bill / receipt from India. Today is {today:%d %B %Y}. Reply ONLY with JSON: "
                  '{"vendor": "", "date": "YYYY-MM-DD", "bill_no": "", "total": 0, "gst": 0, '
                  '"items": [{"name": "", "amount": 0}], "category": "one of: flowers, decor materials, fabric, '
                  'lights, transport, food, rent, salary, electricity, stationery, store stock, other"} '
                  "Total is the final amount payable in rupees (number only).")
        if len(text) > 40:
            res = parse_json(self.llm([{"role": "user", "content": prompt + "\n\nBill text (from OCR):\n" + text[:6000]}],
                                      temperature=0, private=True, fmt="json"))
        else:
            res = parse_json(self.llm([{"role": "user", "content": prompt, "images": [self.img_b64(im, 1400, 85)]}],
                                      temperature=0, private=True, vision=True, fmt="json"))
        if not res or not res.get("total"):
            return "I couldn't read the total on that bill. Try a clearer, straight photo."
        try:
            total = float(str(res["total"]).replace(",", ""))
        except ValueError:
            return "I couldn't read the total on that bill."
        folder = dated_dir(str(Path.home() / "Documents"), "Lalitha Expenses")
        pic = folder / "Bills" / f"{dt.datetime.now():%Y-%m-%d %H%M%S}.jpg"
        pic.parent.mkdir(exist_ok=True)
        im.save(pic, quality=85)
        rec = {"id": secrets.token_hex(5), "date": res.get("date") or today.isoformat(), "vendor": res.get("vendor", ""),
               "bill_no": res.get("bill_no", ""), "total": total, "gst": res.get("gst") or 0,
               "category": res.get("category", "other"), "items": res.get("items", [])[:30], "photo": str(pic),
               "source": source, "added": dt.datetime.now().isoformat(timespec="seconds")}
        try:
            dt.date.fromisoformat(rec["date"][:10])
        except ValueError:
            rec["date"] = today.isoformat()
        ex = jload("expenses.json", [])
        ex.append(rec)
        jsave("expenses.json", ex)
        self.write_expense_sheet(ex)
        self.emit("data_changed")
        msg = f"Logged {inr(total)} from {rec['vendor'] or 'the bill'} ({rec['category']}, {rec['date']})."
        self.emit("sys", "EXPENSE  " + msg)
        return msg

    def write_expense_sheet(self, ex):
        try:
            import openpyxl
            from openpyxl.styles import Font, PatternFill
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "Expenses"
            ws.append(["Date", "Vendor", "Category", "Bill no", "GST (₹)", "Total (₹)", "Photo"])
            for c in ws[1]:
                c.font = Font(bold=True, color="FFFFFF")
                c.fill = PatternFill("solid", fgColor="8B1D2C")
            for x in sorted(ex, key=lambda r: r["date"]):
                ws.append([x["date"], x["vendor"], x["category"], x["bill_no"], float(x.get("gst") or 0),
                           float(x["total"]), x.get("photo", "")])
            for row in ws.iter_rows(min_row=2, min_col=5, max_col=6):
                for c in row:
                    c.number_format = '"₹"#,##,##0.00'
            for col, w in zip("ABCDEFG", (12, 28, 16, 12, 12, 14, 50)):
                ws.column_dimensions[col].width = w
            wb.save(dated_dir(str(Path.home() / "Documents"), "Lalitha Expenses") / "Expenses.xlsx")
        except Exception as e:
            LOG("expense sheet", e)

    def do_bill_clipboard(self, d, job, alive):
        from PIL import Image, ImageGrab
        im = ImageGrab.grabclipboard()
        if isinstance(im, list) and im:
            try:
                im = Image.open(im[0])
            except Exception:
                im = None
        if im is None or isinstance(im, list):
            self.reply("Copy a photo of the bill first, then say 'scan the copied bill'.", job)
            return
        self.speaker.say("Reading the bill.", wait=False)
        self.reply(self.scan_bill(im, "pc"), job)

    def do_expenses(self, d, job, alive):
        today = dt.date.today()
        if d.get("week"):
            start, end, lab = today - dt.timedelta(days=today.weekday()), today, "this week"
        elif d.get("last"):
            end = today.replace(day=1) - dt.timedelta(days=1)
            start, lab = end.replace(day=1), "last month"
        else:
            start, end, lab = today.replace(day=1), today, "this month"
        ex = self.expenses_in(start, end)
        if not ex:
            self.reply(f"No expenses logged {lab}. Scan a bill from the phone app (PC tab, Scan a bill).", job)
            return
        cats = {}
        for x in ex:
            cats[x["category"]] = cats.get(x["category"], 0) + x["total"]
        top = sorted(cats.items(), key=lambda kv: -kv[1])
        self.emit("sys", "EXPENSES " + lab.upper() + ": " + "  ·  ".join(f"{k} {inr(v)}" for k, v in top))
        self.reply(f"You spent {inr(sum(cats.values()))} {lab} across {len(ex)} bills. Biggest: " +
                   ", ".join(f"{k} {inr(v)}" for k, v in top[:3]) + ".", job)

    # ------------------------------------------------------------- voice notes (from the phone or Apple Watch)
    def voice_note(self, path):
        """Turn a recorded voice memo into tasks, reminders and customer notes."""
        from faster_whisper import decode_audio
        a = decode_audio(str(path), sampling_rate=16000)
        if self.opt("telugu_voice", False):
            segs, _ = self.multi_whisper().transcribe(a, task="translate", beam_size=1, vad_filter=True)
        else:
            while self.whisper is None:
                time.sleep(0.2)
            segs, _ = self.whisper.transcribe(a, language="en", beam_size=1, vad_filter=True)
        text = " ".join(s.text.strip() for s in segs).strip()
        if len(text) < 5:
            return "I couldn't hear anything in that voice note."
        return self.note_to_tasks(text)

    def note_to_tasks(self, text):
        today = dt.date.today()
        res = parse_json(self.llm([{"role": "system", "content":
                                    f"Turn this voice note from a decoration business owner into actions. Today is "
                                    f"{today:%A %d %B %Y}. Reply ONLY with JSON: "
                                    '{"summary": "1-2 sentences", "tasks": [{"task": "", "when": "e.g. tomorrow 10 am, 12 Dec, or empty"}], '
                                    '"customers": [{"name": "", "phone": "", "event": "", "date": "", "venue": "", "note": ""}], '
                                    '"notes": ["other things worth keeping"]}'},
                                   {"role": "user", "content": text}], temperature=0.1, private=True, fmt="json")) or {}
        out = [f"VOICE NOTE: {text}", "", res.get("summary", "")]
        n_rem = 0
        for tk in res.get("tasks") or []:
            when = self.when_from_text(tk.get("when", ""))
            if when:
                self.reminders.add(when, tk.get("task", "voice note task"))
                n_rem += 1
                out.append(f"Reminder {H.say_when(when)}: {tk.get('task')}")
            else:
                with open(DATA / "notes.txt", "a", encoding="utf-8") as f:
                    f.write(f"[{dt.datetime.now():%d %b %I:%M %p}] {tk.get('task')}\n")
                out.append(f"Note: {tk.get('task')}")
        for c in res.get("customers") or []:
            if not c.get("name"):
                continue
            ex = self.customers.search(c["name"], limit=1)
            note = c.get("note", "")
            if ex and (not c.get("phone") or ex[0].get("phone", "")[-10:] == re.sub(r"\D", "", c["phone"])[-10:]):
                old = ex[0].get("notes", "")
                self.customers.update(ex[0]["id"], notes=(old + "\n" if old else "") + f"{today:%d %b}: {note}".strip())
                out.append(f"Customer note added: {ex[0]['name']}")
            else:
                d, _ = features.parse_date(c.get("date", "")) if c.get("date") else (None, None)
                self.customers.add({"name": c["name"][:60], "phone": re.sub(r"\D", "", c.get("phone", ""))[-10:],
                                    "event": c.get("event", "")[:40], "date": d.isoformat() if d else "",
                                    "venue": c.get("venue", "")[:60], "notes": note, "status": "lead"})
                out.append(f"New lead saved: {c['name']}")
        for nt in res.get("notes") or []:
            with open(DATA / "notes.txt", "a", encoding="utf-8") as f:
                f.write(f"[{dt.datetime.now():%d %b %I:%M %p}] {nt}\n")
        self.emit("data_changed")
        msg = "\n".join(x for x in out if x is not None)
        self.emit("jarvis", msg)
        return msg

    # ------------------------------------------------------------- your billing app (app.bbhargav.com)
    def billing_ready(self):
        return bool(self.cfg.get("billing_url") and features.secret_get("billing_api_key"))

    def billing_get(self, what, params=None):
        import requests
        base = self.cfg.get("billing_url", "").rstrip("/")
        if not base.startswith("http"):
            base = "https://" + base
        r = requests.get(f"{base}/api/lalitha/{what}", params=params or {}, timeout=15,
                         headers={"Authorization": "Bearer " + features.secret_get("billing_api_key"),
                                  "Accept": "application/json"})
        if r.status_code == 401:
            raise RuntimeError("The billing app refused the key (401). Check the API key.")
        r.raise_for_status()
        return r.json()

    def do_billing(self, d, job, alive):
        if d["what"] == "connect" or not self.billing_ready():
            self.emit("billing_form", None)
            self.reply("Let's connect your billing app. Enter its address and API key in the form. Your app needs the "
                       "small Lalitha API described in BILLING_API_SPEC.txt - you can add it in an hour.", job)
            return
        try:
            if d["what"] == "summary":
                s = self.billing_get("summary", {"period": d["period"]})
                lab = d["period"].replace("_", " ")
                self.reply(f"Sales {lab}: {inr(s.get('sales_total', 0))} from {s.get('invoices_count', 0)} invoices. "
                           f"Collected {inr(s.get('paid_total', 0))}, pending {inr(s.get('pending_total', 0))}.", job)
            elif d["what"] in ("pending", "remind"):
                inv = self.billing_get("invoices", {"status": "unpaid", "limit": 50})
                inv = [x for x in inv if float(x.get("balance", 0) or 0) > 0]
                if not inv:
                    self.reply(f"Nobody owes you anything right now, {self.addr()}.", job)
                    return
                inv.sort(key=lambda x: x.get("due_date") or x.get("date") or "")
                tot = sum(float(x["balance"]) for x in inv)
                lines = [f"{x.get('number', '')}  {x.get('customer', '')}  {inr(float(x['balance']))}"
                         f"{'  due ' + x['due_date'] if x.get('due_date') else ''}" for x in inv[:20]]
                self.emit("sys", "PENDING PAYMENTS\n" + "\n".join(lines))
                if d["what"] == "remind":
                    from urllib.parse import quote
                    links = []
                    for x in inv[:15]:
                        ph = re.sub(r"\D", "", str(x.get("phone", "")))[-10:]
                        if len(ph) != 10:
                            continue
                        msg = (f"Hello {x.get('customer', '')}, this is {self.cfg.get('your_name')} from "
                               f"{self.cfg.get('business_name')}. A gentle reminder that {inr(float(x['balance']))} is "
                               f"pending on invoice {x.get('number', '')}" + (f": {x['url']}" if x.get("url") else ".") +
                               " Thank you!")
                        links.append([f"Remind {x.get('customer', '')} ({inr(float(x['balance']))})",
                                      f"https://wa.me/91{ph}?text={quote(msg)}"])
                    self.emit("links", links)
                    self.reply(f"I've drafted {len(links)} polite reminders. Click each to send on WhatsApp.", job)
                else:
                    top = ", ".join(f"{x.get('customer', '')} {inr(float(x['balance']))}" for x in inv[:3])
                    self.reply(f"{len(inv)} invoices are unpaid, {inr(tot)} in total. Biggest: {top}. "
                               "Say 'send payment reminders' to draft WhatsApp reminders.", job)
            elif d["what"] == "find":
                inv = self.billing_get("invoices", {"q": d["query"], "status": "all", "limit": 10})
                if not inv:
                    self.reply(f"No invoices found for {d['query']}.", job)
                    return
                links = [[f"{x.get('number', '')} {x.get('customer', '')} {inr(float(x.get('total', 0)))} "
                          f"({x.get('status', '')})", x["url"]] for x in inv if x.get("url")]
                if links:
                    self.emit("links", links)
                x = inv[0]
                self.reply(f"Invoice {x.get('number', '')} for {x.get('customer', '')}: {inr(float(x.get('total', 0)))}, "
                           f"{x.get('status', '')}" + (f", balance {inr(float(x['balance']))}" if float(x.get("balance", 0) or 0) else "")
                           + ".", job)
        except Exception as e:
            LOG("billing", e)
            self.reply(f"I couldn't reach your billing app: {str(e)[:120]}", job)

    # ------------------------------------------------------------- widget commands
    def do_projector(self, d, job, alive):
        self.emit("hud_tv", d["on"])
        self.reply("Projecting the HUD on the second screen. Press Escape there to close." if d["on"]
                   else "Projector off.", job)

    def do_widget_theme(self, d, job, alive):
        self.saved["widget_theme"] = d["name"]
        self.save_state()
        self.emit("widget_theme", d["name"])
        names = {"reactor": "Arc Reactor", "ironman": "Iron Man red and gold", "maroon": "Lalitha maroon",
                 "stealth": "Stealth white"}
        self.reply(f"{names[d['name']]} theme engaged.", job)

    def do_widget_size(self, d, job, alive):
        self.emit("widget_size", d["full"])
        self.reply("Full widget." if d["full"] else "Compact widget.", job)

    def do_info_card(self, d, job, alive):
        self.emit("info_card", d["on"])
        self.reply("Desktop info card on." if d["on"] else "Info card hidden.", job)

    def do_widget_dock(self, d, job, alive):
        self.emit("widget_dock", d["where"])
        self.reply(f"Docked {d['where']}.", job)

    # ------------------------------------------------------------- power monitor (arc reactor)
    def power_check(self):
        try:
            import psutil
            b = psutil.sensors_battery()
        except Exception:
            return
        if not b:
            return
        pct, plug = int(b.percent), bool(b.power_plugged)
        self.power = (pct, plug)
        self.emit("power", {"pct": pct, "plugged": plug})
        a = self.addr()
        was = getattr(self, "_was_plugged", None)
        self._was_plugged = plug
        if was is True and not plug and self.idle_seconds() > 600:
            self.push("PC on battery", f"Power went off at the PC ({pct}% battery left). Power cut?", priority=4, tags="zap")
        if was is False and plug and self.idle_seconds() > 600:
            self.push("Power back", f"The PC is charging again ({pct}%).", tags="electric_plug")
        if plug:
            if self._power_said:
                self._power_said = set()
                self.speaker.say(f"Power restored. Thank you, {a}.", wait=False)
            return
        for lvl in (20, 15, 10, 5):
            if pct <= lvl and lvl not in self._power_said:
                self._power_said |= {x for x in (20, 15, 10, 5) if x >= lvl}
                urgent = lvl <= 10
                self.announce(f"Power at {pct} percent, {a}. " + ("Plug in now, or I'll lose consciousness."
                                                                   if urgent else "I'd recommend plugging in. "
                                                                   "Dimming my animations to save energy."),
                              urgent=urgent)
                break

    # ------------------------------------------------------------- info for the HUD, widget and phone
    def hud_extras(self):
        out = {"mail": None, "reminders": [], "ticker": [], "power": getattr(self, "power", None)}
        try:
            out["reminders"] = [f"{dt.datetime.fromisoformat(r['when']).strftime('%I:%M %p').lstrip('0')} {r['text'][:30]}"
                                for r in self.reminders.upcoming()[:3]]
        except Exception:
            pass
        try:
            out["ticker"] = self.ticker_items()
            if self.cfg.get("briefing_news", True) and features.internet_ok(1.5):
                out["ticker"] += [n["title"][:90] for n in features.news(limit=4)]
        except Exception:
            pass
        try:
            addr, pw = features.secret_get("gmail_address"), features.secret_get("gmail_app_password")
            if addr and pw:
                c = getattr(self, "_mail_cache", None)
                if not c or time.time() - c[0] > 600:
                    res = features.gmail_unread(addr, pw, limit=1)
                    self._mail_cache = (time.time(), res[0] if isinstance(res, tuple) else None)
                out["mail"] = self._mail_cache[1]
        except Exception:
            pass
        return out

    def boot_checks(self):
        """Lines for the suit-up startup animation."""
        out = [("ARC REACTOR CORE", True)]
        try:
            import psutil
            out.append((f"MEMORY {psutil.virtual_memory().percent:.0f}%", psutil.virtual_memory().percent < 92))
            b = psutil.sensors_battery()
            if b:
                out.append((f"POWER {b.percent:.0f}%{' CHARGING' if b.power_plugged else ''}", b.percent > 15 or b.power_plugged))
        except Exception:
            pass
        out.append(("VOICE INTERFACE", True))
        out.append(("WAKE WORD SENSOR", True))
        try:
            self.ollama.models()
            out.append(("OFFLINE AI CORE", True))
        except Exception:
            out.append(("OFFLINE AI CORE - STARTING", False))
        out.append(("NETWORK UPLINK", features.internet_ok(1.5)))
        out.append((f"CUSTOMER DATABASE  {len(self.customers.active())} RECORDS", True))
        out.append((f"MEMORY BANKS  {len(self.memory.active())} FACTS", True))
        if self.opt("intruder_alert", False) or self.night_active():
            out.append(("SECURITY CAMERA ARMED", True))
        return out

    # ------------------------------------------------------------- remote control from the phone
    def window_list(self):
        if plat.IS_MAC:
            r = plat.osa('tell application "System Events" to get name of every application process whose background only is false')
            return sorted({x.strip() for x in r.stdout.split(",") if x.strip()})
        try:
            import pygetwindow as gw
            seen, out = set(), []
            for t in gw.getAllTitles():
                t = t.strip()
                if t and t not in seen and t not in ("Program Manager", "Settings", "Windows Input Experience"):
                    seen.add(t)
                    out.append(t)
            return out[:40]
        except Exception:
            return []

    def active_window(self):
        try:
            if plat.IS_MAC:
                r = plat.osa('tell application "System Events" to get name of first application process whose frontmost is true')
                return r.stdout.strip()
            import pygetwindow as gw
            return gw.getActiveWindowTitle() or ""
        except Exception:
            return ""

    def pc_status(self):
        st = {"name": self.name, "state": self.state, "app": self.active_window(), "online": features.internet_ok(1.5)}
        try:
            import psutil
            st["cpu"] = psutil.cpu_percent(interval=0.3)
            st["ram"] = psutil.virtual_memory().percent
            b = psutil.sensors_battery()
            if b:
                st["battery"], st["plugged"] = int(b.percent), bool(b.power_plugged)
            u = psutil.disk_usage(plat.system_drive())
            st["disk_free_gb"] = round(u.free / 1e9)
            st["uptime_h"] = round((time.time() - psutil.boot_time()) / 3600, 1)
        except Exception:
            pass
        st["intruder"] = self.opt("intruder_alert", False)
        st["night_watch"] = self.night_active()
        st["shutdown_pending"] = bool(getattr(self, "_shutdown_at", 0) > time.time())
        if hasattr(self, "idle_seconds"):
            st["idle_min"] = int(self.idle_seconds() / 60)
            st["keep_awake"] = self.saved.get("keep_awake", self.cfg.get("keep_awake", "plugged"))
        return st

    def pc_action(self, a, text=""):
        if a == "lock":
            plat.lock_screen()
            return "PC locked."
        if a in ("volume_up", "volume_down", "mute", "play_pause", "next", "prev"):
            plat.media(a, 5 if a.startswith("volume") else 1)
            return "Done."
        if a == "speak":
            self.speaker.say(str(text)[:500], wait=False, force=True)
            return "Said it on the PC."
        if a == "shutdown":
            plat.shutdown(60)
            self._shutdown_at = time.time() + 60
            self.speaker.say("Shutdown requested from your phone. Shutting down in one minute.", wait=False, force=True)
            return "Shutting down in 1 minute. Tap Cancel shutdown to stop it."
        if a == "cancel_shutdown":
            plat.cancel_shutdown()
            self._shutdown_at = 0
            return "Shutdown cancelled."
        if a in ("intruder_on", "intruder_off"):
            if a == "intruder_on" and not (DATA / "face_id.npy").exists():
                return "First say 'learn my face' at the PC."
            self.setopt("intruder_alert", a == "intruder_on")
            return "Intruder alert " + ("on." if a == "intruder_on" else "off.")
        if a in ("night_on", "night_off"):
            self.setopt("night_watch", a == "night_on")
            return "Night watch " + ("on." if a == "night_on" else "off.")
        if a == "emergency":
            self.submit(text="emergency protocol", silent=False)
            return "Emergency protocol started on the PC (10 seconds to cancel)."
        if a == "diagnostics":
            self.submit(text="run diagnostics", silent=True)
            return "Running diagnostics; the report will appear in Chat."
        if a == "update":
            self.submit(text="update yourself", silent=False)
            return "Checking for updates; Lalitha will restart if there's a new version."
        return "Unknown action."

    def screenshot_jpeg(self, max_side=1600):
        import io
        img = None
        try:     # straight from the screen, without hiding the widget (no flicker for remote viewing)
            import mss
            from PIL import Image
            make = getattr(mss, "MSS", None) or mss.mss
            with make() as sct:
                shot = sct.grab(sct.monitors[1])
                img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
        except Exception:
            img = None
        if img is None:
            from PIL import ImageGrab
            img = ImageGrab.grab()
        img = img.convert("RGB")
        img.thumbnail((max_side, max_side))
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=70)
        return buf.getvalue()

    def phone_find_files(self, q):
        if not getattr(self.files, "ready", True):
            return []
        out = []
        for p in self.files.search(q, limit=25):
            try:
                stt = Path(p).stat()
            except OSError:
                continue
            self.grant(p, 30)
            out.append({"name": Path(p).name, "path": p, "folder": str(Path(p).parent)[-60:], "size": stt.st_size,
                        "mtime": dt.datetime.fromtimestamp(stt.st_mtime).strftime("%Y-%m-%d")})
        return out

    def security_photos(self):
        out = []
        for e in reversed((self.saved.get("security_events") or [])[-20:]):
            if Path(e["photo"]).exists():
                self.grant(e["photo"], 60 * 24)
                out.append(e)
        return out

    def venues(self):
        return [{"title": e["title"], "venue": e.get("venue", ""), "date": e["date"], "days": e["days"]}
                for e in self.events.all_upcoming(self.customers, days=14, include_past_days=1) if e.get("venue")]


def features_chunks(text, size=1400):
    out, cur = [], ""
    for para in re.split(r"\n\s*\n|\n", text):
        if len(cur) + len(para) > size and cur:
            out.append(cur)
            cur = cur[-200:]
        cur += para + "\n"
    if cur.strip():
        out.append(cur)
    return out


# =================================================================== photo search index (free offline CLIP model)
class PhotoIndex:
    def __init__(self, app):
        self.app = app
        self.lock = threading.Lock()
        self.paths, self.mtimes, self.vecs = [], [], np.zeros((0, 512), dtype=np.float32)
        self.todo = None
        self._img = self._txt = None
        self._ok = None
        self.load()

    def available(self):
        if self._ok is None:
            try:
                import fastembed  # noqa: F401
                self._ok = True
            except Exception:
                self._ok = False
        return self._ok

    def file(self):
        return DATA / "photo_index.npz"

    def load(self):
        try:
            z = np.load(self.file(), allow_pickle=False)
            self.paths, self.mtimes, self.vecs = list(z["paths"]), list(z["mtimes"]), z["vecs"].astype(np.float32)
        except Exception:
            pass

    def save(self):
        with self.lock:
            tmp = DATA / "photo_index.tmp.npz"
            np.savez(tmp, paths=np.array(self.paths, dtype=str), mtimes=np.array(self.mtimes, dtype=np.float64),
                     vecs=self.vecs)
            tmp.replace(self.file())

    def folders(self):
        fl = list(self.app.saved.get("photo_folders") or self.app.cfg.get("photo_folders") or [])
        home = Path.home()
        for p in (home / "Pictures", home / "OneDrive" / "Pictures", home / "Desktop", home / "Downloads"):
            if p.exists() and str(p) not in fl:
                fl.append(str(p))
        return fl

    def scan(self):
        skip = {str(Path(os.path.expanduser(self.app.cfg["screenshots_folder"]))).lower(),
                str(Path.home() / "Pictures" / "Lalitha Instagram").lower(),
                str(Path.home() / "Pictures" / "Lalitha Security").lower()}
        found = {}
        for root in self.folders():
            for dp, dns, fns in os.walk(root):
                if any(dp.lower().startswith(s) for s in skip) or "\\appdata" in dp.lower() or "/." in dp:
                    dns[:] = []
                    continue
                dns[:] = [x for x in dns if not x.startswith(".")]
                for fn in fns:
                    if Path(fn).suffix.lower() in PHOTO_EXTS:
                        fp = os.path.join(dp, fn)
                        try:
                            stt = os.stat(fp)
                        except OSError:
                            continue
                        if stt.st_size > 40_000:
                            found[fp] = stt.st_mtime
        return found

    def request_full(self):
        self.todo = None

    def status(self):
        if self.todo is None:
            self.refresh_todo()
        return {"done": len(self.paths), "total": len(self.paths) + len(self.todo or [])}

    def refresh_todo(self):
        found = self.scan()
        known = {p: m for p, m in zip(self.paths, self.mtimes)}
        gone = [i for i, p in enumerate(self.paths) if p not in found or found[p] != known[p]]
        if gone:
            keep = [i for i in range(len(self.paths)) if i not in set(gone)]
            with self.lock:
                self.paths = [self.paths[i] for i in keep]
                self.mtimes = [self.mtimes[i] for i in keep]
                self.vecs = self.vecs[keep] if keep else np.zeros((0, 512), dtype=np.float32)
        have = set(self.paths)
        self.todo = sorted((p for p in found if p not in have), key=lambda p: -found[p])
        self._found = found

    def models(self):
        if self._img is None:
            from fastembed import ImageEmbedding, TextEmbedding
            self._img = ImageEmbedding(model_name="Qdrant/clip-ViT-B-32-vision")
            self._txt = TextEmbedding(model_name="Qdrant/clip-ViT-B-32-text")
        return self._img, self._txt

    def index_some(self, n=24):
        if self.todo is None or time.time() - getattr(self, "_scan_t", 0) > 6 * 3600:
            self._scan_t = time.time()
            self.refresh_todo()
        if not self.todo:
            return
        batch, self.todo = self.todo[:n], self.todo[n:]
        img, _ = self.models()
        ok, vecs = [], []
        for p in batch:
            try:
                v = next(iter(img.embed([p])))
                ok.append(p)
                vecs.append(np.asarray(v, dtype=np.float32))
            except Exception as e:
                LOG("photo skip", p, e)
        if ok:
            v = np.vstack(vecs)
            v /= np.linalg.norm(v, axis=1, keepdims=True) + 1e-9
            with self.lock:
                self.paths += ok
                self.mtimes += [self._found.get(p, 0.0) for p in ok]
                self.vecs = np.vstack([self.vecs, v]) if len(self.vecs) else v
            if len(self.paths) % 120 < n or not self.todo:
                self.save()

    def search(self, query, k=12):
        if not len(self.paths):
            return []
        _, txt = self.models()
        q = np.asarray(next(iter(txt.embed([query]))), dtype=np.float32)
        q /= np.linalg.norm(q) + 1e-9
        with self.lock:
            sims = self.vecs @ q
            words = [w for w in re.findall(r"[a-z0-9]{3,}", query.lower())
                     if w not in ("photo", "photos", "the", "with", "from", "and", "show", "pictures")]
            bonus = np.array([0.03 * sum(w in p.lower() for w in words) for p in self.paths], dtype=np.float32)
            score = sims + bonus
            idx = np.argsort(-score)[:k]
            return [(self.paths[i], float(score[i])) for i in idx if score[i] > 0.18]
