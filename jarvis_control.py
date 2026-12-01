"""
Lalitha 3.2 - control everything (Windows + Mac).
AI screen agent ("take control and ..."), WhatsApp by voice, system settings, windows & apps,
Chrome & web, music & media, files by voice, email & calendar actions.
Risky steps (sending, deleting, paying, force-closing) always ask first: say "yes" / "no".
"""
import datetime as dt
import difflib
import json
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path
from urllib.parse import quote, quote_plus

import features
import plat
from jarvis_more import H, UA, inr, parse_json  # noqa: F401  (helpers are filled in by jarvis_more.setup)

LOG = print


def sys_executable():
    import sys
    return sys.executable

APP_EXE = {"chrome": "chrome", "google chrome": "chrome", "edge": "msedge", "excel": "excel", "word": "winword",
           "powerpoint": "powerpnt", "whatsapp": "whatsapp", "notepad": "notepad", "vlc": "vlc", "spotify": "spotify",
           "canva": "canva", "photoshop": "photoshop", "file explorer": "explorer", "outlook": "outlook",
           "teams": "teams", "zoom": "zoom", "telegram": "telegram", "anydesk": "anydesk", "tally": "tally"}
YES = re.compile(r"^(yes|yeah|yep|yup|ok|okay|sure|go ahead|do it|send it|send|confirm|proceed|yes please|haan|avunu|"
                 r"yes,? delete|yes,? close|yes,? send|continue)\b")
NO = re.compile(r"^(no|nope|cancel|stop|don'?t|wait|never ?mind|leave it|vaddu)\b")
SETTINGS_WIN = {"wifi": "ms-settings:network-wifi", "bluetooth": "ms-settings:bluetooth", "display": "ms-settings:display",
                "brightness": "ms-settings:display", "sound": "ms-settings:sound", "battery": "ms-settings:batterysaver",
                "battery saver": "ms-settings:batterysaver", "do not disturb": "ms-settings:notifications",
                "focus": "ms-settings:notifications", "notifications": "ms-settings:notifications",
                "update": "ms-settings:windowsupdate", "windows update": "ms-settings:windowsupdate",
                "apps": "ms-settings:appsfeatures", "storage": "ms-settings:storagesense", "printers": "ms-settings:printers",
                "night light": "ms-settings:nightlight", "mouse": "ms-settings:mousetouchpad", "network": "ms-settings:network",
                "dark mode": "ms-settings:colors", "theme": "ms-settings:colors", "wallpaper": "ms-settings:personalization-background",
                "power": "ms-settings:powersleep", "date": "ms-settings:dateandtime", "language": "ms-settings:regionlanguage"}
SETTINGS_MAC = {"wifi": "com.apple.wifi-settings-extension", "bluetooth": "com.apple.BluetoothSettings",
                "display": "com.apple.Displays-Settings.extension", "brightness": "com.apple.Displays-Settings.extension",
                "sound": "com.apple.Sound-Settings.extension", "battery": "com.apple.Battery-Settings.extension",
                "battery saver": "com.apple.Battery-Settings.extension", "do not disturb": "com.apple.Focus-Settings.extension",
                "focus": "com.apple.Focus-Settings.extension", "notifications": "com.apple.Notifications-Settings.extension",
                "update": "com.apple.Software-Update-Settings.extension", "dark mode": "com.apple.Appearance-Settings.extension",
                "theme": "com.apple.Appearance-Settings.extension", "wallpaper": "com.apple.Wallpaper-Settings.extension",
                "network": "com.apple.Network-Settings.extension", "storage": "com.apple.settings.Storage"}
SITES = {"amazon": "https://www.amazon.in/s?k={}", "flipkart": "https://www.flipkart.com/search?q={}",
         "wikipedia": "https://en.wikipedia.org/w/index.php?search={}", "instagram": "https://www.instagram.com/explore/search/keyword/?q={}",
         "maps": "https://www.google.com/maps/search/{}", "google maps": "https://www.google.com/maps/search/{}",
         "images": "https://www.google.com/search?tbm=isch&q={}", "google images": "https://www.google.com/search?tbm=isch&q={}",
         "pinterest": "https://in.pinterest.com/search/pins/?q={}", "indiamart": "https://dir.indiamart.com/search.mp?ss={}",
         "justdial": "https://www.justdial.com/Visakhapatnam/{}", "meesho": "https://www.meesho.com/search?q={}",
         "youtube music": "https://music.youtube.com/search?q={}", "news": "https://news.google.com/search?q={}&hl=en-IN"}
WIN_RADIO_PS = r"""
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$g = ([System.WindowsRuntimeSystemExtensions].GetMethods() | ? { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
Function Await($t, $r) { $a = $g.MakeGenericMethod($r); $n = $a.Invoke($null, @($t)); $n.Wait(-1) | Out-Null; $n.Result }
[Windows.Devices.Radios.Radio,Windows.System.Devices,ContentType=WindowsRuntime] | Out-Null
[Windows.Devices.Radios.RadioAccessStatus,Windows.System.Devices,ContentType=WindowsRuntime] | Out-Null
[Windows.Devices.Radios.RadioState,Windows.System.Devices,ContentType=WindowsRuntime] | Out-Null
Await ([Windows.Devices.Radios.Radio]::RequestAccessAsync()) ([Windows.Devices.Radios.RadioAccessStatus]) | Out-Null
$rs = Await ([Windows.Devices.Radios.Radio]::GetRadiosAsync()) ([System.Collections.Generic.IReadOnlyList[Windows.Devices.Radios.Radio]])
$r = $rs | ? { $_.Kind -eq '__KIND__' } | Select-Object -First 1
if ($r -eq $null) { Write-Output 'none'; exit }
Await ($r.SetStateAsync('__STATE__')) ([Windows.Devices.Radios.RadioAccessStatus]) | Out-Null
Write-Output 'ok'
"""


def run(cmd, timeout=25, shell=False):
    kw = {"capture_output": True, "text": True, "timeout": timeout, "shell": shell}
    if plat.IS_WIN:
        kw["creationflags"] = 0x08000000
    try:
        r = subprocess.run(cmd, **kw)
        return (r.stdout or "") + (r.stderr or "")
    except Exception as e:
        return f"error {e}"


def ps(script, timeout=30):
    return run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script], timeout)


def clean(t):
    return re.sub(r"^\W*((hey|ok|okay)\s+)?(jarvis|lalitha)\W*", "", t.strip(), flags=re.I)


# =================================================================== command recognition
FILE_STOP = r"(customer|event|protocol|reminder|note|notes|chat|memory|team|competitor|alarm|timer|contact|price|photo folder|" \
    r"meeting|appointment|call|booking|function|text|message)"


def classify_control(t, raw):
    body = clean(raw)
    # ---- self update
    if re.search(r"\b(update|upgrade) (yourself|lalitha|the app|jarvis)\b|\bcheck for updates?\b|\b(get|install) (the )?(latest|updates?)\b|"
                 r"\bself ?update\b", t):
        return "update", {"force": "force" in t or "reinstall" in t}
    m = re.match(r"^set (?:the )?update (?:repo|repository|source) (?:to |as )?(.+)$", raw.strip(), flags=re.I)
    if m:
        return "set_update_repo", {"repo": m.group(1).strip()}
    if re.search(r"\b(undo|roll ?back|revert) (the )?(last )?update\b|\bgo back to (the )?(previous|old) version\b", t):
        return "update_undo", {}
    # ---- away from the PC
    if re.search(r"\bremote (screen )?control (on|off)\b|\b(allow|block|stop) (phone|remote) (screen )?control\b", t):
        return "remote_ctl", {"on": bool(re.search(r"\b(on|allow)\b", t))}
    if re.search(r"\b(take|send|click|snap|capture|get)( me)? (a |one )?(photo|picture|pic|snap|selfie)( from| with| on)? (the |my )?(web ?cam|camera)\b|"
                 r"\b(web ?cam|camera) (photo|picture|pic|snap)\b|\bwho is (at|near|in front of) (my |the )?(pc|computer|desk)\b", t):
        return "webcam_photo", {"burst": 3 if re.search(r"\b(burst|3|three|few|some) ", t) else 1, "send": "send" in t}
    if re.search(r"\b(live (watch|feed|view|camera|stream)|watch (the )?(room|office|desk|live)|see and (hear|listen)|"
                 r"spy cam|secret (watch|camera))\b", t):
        return "live_watch", {}
    if re.search(r"\b(keep|stay) (the )?(pc|computer|laptop|mac|system)? ?(awake|on|from sleeping)\b|\bdon'?t (let the pc )?sleep\b|"
                 r"\b(no sleep|stay awake)\b", t):
        return "keep_awake", {"mode": "on"}
    if re.search(r"\b(let the (pc|computer|laptop|mac) sleep|allow sleep|keep awake off|stay awake off)\b", t):
        return "keep_awake", {"mode": "off"}
    if re.search(r"\b(what'?s|what is|how is) (my |the )?(pc|computer|laptop|office pc|mac) (doing|status)\b|\bis (my |the )?(pc|computer) (on|ok|okay)\b|"
                 r"\bis anyone (using|at) (my |the )?(pc|computer)\b", t):
        return "pc_report", {}
    m = re.match(r"^(?:please )?print (?:the |my |this )?(.+?)(?: file| document)?$", t)
    if m and not re.search(r"\b(screen|page)\b", m.group(1)):
        return "print_file", {"what": m.group(1)}
    m = re.match(r"^(?:please )?(?:send|give|get|share|bring) me (.+)$", t)
    if m and not re.search(r"\b(update|report|news|summary|briefing|reminder|joke|idea|ideas|quote|quotation for)\b", m.group(1)):
        return "send_me", {"what": m.group(1)}
    # ---- file sharing between devices (Lalitha Local Share / phone app)
    m = re.match(r"^(?:send|share|transfer|copy) (.+?) (?:to|with) (?:my |the )?(iphone|phone|mobile|android|mac|macbook|laptop|pc|"
                 r"computer|tablet|ipad|[a-z][\w ]{1,25}?'?s? (?:phone|mobile|laptop|pc|tablet))$", t)
    if m:
        return "share_send", {"what": m.group(1), "to": m.group(2)}
    if re.search(r"\b(show|list|find|scan|which) (the )?(nearby |my |local share )?devices\b|\bdevices (are )?nearby\b", t):
        return "share_devices", {}
    if re.search(r"\b(open|show) (the |my )?(received|shared) files\b|\bfiles? (i |you )?received\b", t):
        return "share_open", {}
    # ---- AI screen agent
    m = re.match(r"^(?:please )?(?:take control(?: of the (?:pc|computer|mac|screen))?|screen agent|do it yourself|use the (?:mouse|computer)|"
                 r"take over)(?: and)?[:,]?\s+(.+)$", body, flags=re.I)
    if m:
        return "screen_agent", {"task": m.group(1)}
    m = re.match(r"^(?:in|on|using|inside) (canva|excel|word|powerpoint|chrome|whatsapp|photoshop|gmail|instagram|facebook|settings|"
                 r"tally|vasy|spotify|outlook|teams|zoom|paint|file explorer|notepad|google sheets|google docs)[,:]?\s+(.+)$", body, flags=re.I)
    if m:
        return "screen_agent", {"task": f"In {m.group(1)}, {m.group(2)}"}
    if re.search(r"\b(cast (this|the) (tab|video|screen) to (the )?tv|fill (in )?(this|the) form|like this video|subscribe to this channel)\b", t):
        return "screen_agent", {"task": body}
    # ---- WhatsApp by voice
    NM = r"([a-z][\w.]*(?: (?!saying\b|that\b|telling\b|to\b)[a-z][\w.]*)?)"
    m = re.match(r"^(?:send )?(?:a )?whats ?app(?: message)? to " + NM + r"[,:]? (?:saying |that |telling (?:him|her|them) )?(.+)$", body, re.I) or \
        re.match(r"^(?:message|text) ([a-z][\w.]*(?: [a-z][\w.]*)?) on whats ?app[,:]? (?:saying |that )?(.+)$", body, re.I) or \
        re.match(r"^tell ([a-z][\w.]*(?: [a-z][\w.]*)?) on whats ?app (?:that )?(.+)$", body, re.I) or \
        re.match(r"^whats ?app ([a-z][\w.]*)[,:] (.+)$", body, re.I) or \
        re.match(r"^whats ?app ([a-z][\w.]*) (?:saying|that|to say) (.+)$", body, re.I) or \
        re.match(r"^whats ?app ([a-z][\w.]*) (.{3,})$", body, re.I)
    if m and not re.match(r"(reply|replies|message|draft|write|a|the|my|customer|customers|this|that|it|web|desktop|status|group|"
                          r"call|video|chat|open|to|for|in)$", m.group(1).split()[0], re.I):
        return "wa_send", {"name": m.group(1), "text": m.group(2)}
    m = re.match(r"^(?:save|add) (?:the )?(?:contact|number|phone) (?:of )?([a-z][\w ]{1,30}?)[,:]? (?:as |is )?((?:\+?91)?[\d ]{10,14})$", t)
    if m:
        return "contact_save", {"name": m.group(1).strip(), "phone": re.sub(r"\D", "", m.group(2))[-10:]}
    m = re.match(r"^(?:save|add) (?:the )?e-?mail (?:id |address )?(?:of |for )?([a-z][\w ]{1,30}?) (?:as |is )?([\w.+-]+@[\w-]+\.[\w.]+)$", body, re.I)
    if m:
        return "contact_save", {"name": m.group(1).strip(), "email": m.group(2)}
    # ---- email & calendar
    m = re.match(r"^(?:send |write )?(?:an? )?e-?mail (?:to )?([\w.+-]+@[\w-]+\.[\w.]+|[a-z][\w]*(?: [a-z][\w]*)?)(?: about| saying| that|:|,)\s*(.+)$", body, re.I)
    if m and m.group(1).lower() not in ("me", "my"):
        return "email_send", {"to": m.group(1), "about": m.group(2)}
    m = re.match(r"^(?:reply|respond|answer) to (?:the |my )?(?:latest|last|newest|recent) (?:e-?mail|mail)(?: from ([\w .]+?))?(?:[,:]| saying| that)?\s*(.*)$", body, re.I)
    if m:
        return "email_reply", {"from": (m.group(1) or "").strip(), "say": m.group(2).strip()}
    m = re.match(r"^(?:add|create|put|schedule|make)(?: an?)? (?:event |meeting |appointment )?(.+?) (?:to|in|on) (?:my )?(?:google )?calendar(?: (.+))?$", body, re.I) or \
        re.match(r"^(?:create|add|new) (?:a )?(?:google )?calendar (?:event|entry|meeting)[:,]? (.+)$", body, re.I)
    if m:
        txt = " ".join(x for x in m.groups() if x)
        return "gcal_add", {"text": txt}
    # ---- system settings
    m = re.match(r"^(?:turn|switch|put) (on|off) (?:the )?(wi-?fi|wifi|bluetooth|dark mode|night light)$", t) or \
        re.match(r"^(?:turn|switch|put) (?:the )?(wi-?fi|wifi|bluetooth|dark mode|night light) (on|off)$", t) or \
        re.match(r"^(wi-?fi|wifi|bluetooth|dark mode) (on|off)$", t)
    if m:
        a, b = m.group(1), m.group(2)
        state, what = (a, b) if a in ("on", "off") else (b, a)
        return "sys_toggle", {"what": what.replace("-", "").replace("wi fi", "wifi"), "on": state == "on"}
    if re.fullmatch(r"(use |switch to |turn on )?(light|dark) (mode|theme)( on)?", t):
        return "sys_toggle", {"what": "dark mode", "on": "dark" in t}
    m = re.match(r"^(?:set |make |turn )?(?:the )?(?:screen )?brightness (?:to )?(\d{1,3})(?: ?%| percent)?$", t) or \
        re.match(r"^(?:screen )?brightness (up|down|max|maximum|full|low|minimum)$", t) or \
        re.match(r"^(?:make (?:the )?screen |screen )(brighter|dimmer|darker)$", t)
    if m:
        return "brightness", {"v": m.group(1)}
    m = re.match(r"^(?:open|show|go to) (?:the )?(wi-?fi|wifi|bluetooth|display|brightness|sound|battery saver|battery|do not disturb|focus|"
                 r"notifications?|windows update|update|apps|storage|printers?|night light|mouse|network|theme|wallpaper|power|date|"
                 r"language|dark mode) settings$", t)
    if m:
        return "settings_page", {"what": m.group(1).replace("-", "").rstrip("s") if m.group(1) != "notifications" else "notifications"}
    if re.search(r"\b(do not disturb|focus mode|battery saver|power saver|low power mode)( on| off)?\b", t) and \
            re.search(r"\b(turn|switch|on|off|start|enable|disable)\b", t):
        return "settings_page", {"what": "do not disturb" if re.search(r"disturb|focus", t) else "battery saver"}
    if re.search(r"\b(empty|clear) (the )?(recycle bin|trash|bin)\b", t):
        return "empty_bin", {}
    if re.fullmatch(r"(put the (pc|computer|laptop|mac) to sleep|go to sleep now|sleep (the )?(pc|computer|laptop|mac)|(pc|computer|laptop) sleep)", t):
        return "sys_sleep", {}
    m = re.match(r"^restart (?:the )?(pc|computer|laptop|mac|system)(?: in (\d+) (?:minutes?|mins?))?$", t)
    if m:
        return "restart", {"minutes": int(m.group(2) or 1)}
    # ---- windows & apps
    m = re.match(r"^(force )?(?:close|quit|exit|kill) (?:the )?(.+?)(?: app| application| window| program)?$", t)
    if m and not re.search(r"\b(tab|this|it|window|that|everything|all|the pc|computer|laptop|chat|panel|lalitha|jarvis|hud|translator|"
                            r"call notes|emergency|app|apps|full ?screen|dictation|projector)\b", m.group(2)):
        return "app_close", {"name": m.group(2), "force": bool(m.group(1)) or "kill" in t}
    m = re.match(r"^(.+?) (?:is )?(?:not responding|frozen|stuck|hanging|hung)$", t)
    if m and len(m.group(1)) < 25:
        return "app_close", {"name": m.group(1).replace("the ", ""), "force": True}
    m = re.match(r"^(minimi[sz]e|maximi[sz]e|restore) (?:the )?(.+?)(?: window| app)?$", t)
    if m and m.group(2) not in ("it", "this", "that", "window", "all", "everything"):
        return "win_state", {"how": m.group(1)[:4], "name": m.group(2)}
    if re.fullmatch(r"minimi[sz]e (all|everything)( windows)?", t):
        return "keys", {"keys": ["command", "option", "m"] if plat.IS_MAC else ["win", "d"], "label": "minimise all"}
    m = re.match(r"^(?:put|show|place|arrange|open) (.+?) (?:on the )?left (?:side )?and (.+?) (?:on the )?right(?: side)?$", t) or \
        re.match(r"^(?:put |show )?(.+?) and (.+?) side by side$", t)
    if m:
        return "side_by_side", {"left": m.group(1), "right": m.group(2)}
    if re.search(r"\b(new|next|previous|other) (virtual )?desktop\b", t) and not re.search(r"\b(folder|file)\b", t):
        return "keys", {"keys": (["ctrl", "up"] if plat.IS_MAC else ["ctrl", "win", "d"]) if "new" in t else
                        (["ctrl", "right"] if plat.IS_MAC else ["ctrl", "win", "right"]) if "next" in t or "other" in t else
                        (["ctrl", "left"] if plat.IS_MAC else ["ctrl", "win", "left"]), "label": "desktop"}
    if re.search(r"\b(which|what) (apps|programs|windows) are (open|running)\b|\bwhat'?s open\b", t):
        return "apps_open", {}
    m = re.match(r"^open (?:my |the )?(?:latest|last|newest|recent|most recent) ([\w ]+?)(?: file| document)?$", t)
    if m:
        return "open_latest", {"kind": m.group(1)}
    # ---- Chrome & web
    m = re.match(r"^(?:give me |get |show )?(?:directions|route|the way) (?:to|for) (.+)$", t) or \
        re.match(r"^(?:how (?:do|can) i (?:get|go|reach) to|navigate to|take me to) (.+)$", t)
    if m:
        return "maps", {"to": m.group(1), "directions": True}
    m = re.match(r"^(?:show|find|locate|where is) (.+?) on (?:the )?(?:google )?maps?$", t)
    if m:
        return "maps", {"to": m.group(1), "directions": False}
    m = re.match(r"^(?:search|look up|find|shop|check)(?: for)? (.+?) on (amazon|flipkart|wikipedia|instagram|pinterest|indiamart|"
                 r"justdial|meesho|youtube music|google images|images|news)$", t)
    if m:
        return "site_search", {"q": m.group(1), "site": m.group(2)}
    m = re.match(r"^(?:go to|switch to|open|show) (?:the |my )?(.+?) tab$", t)
    if m and m.group(1) not in ("new", "next", "previous", "last", "chat", "customers", "events", "memory", "chats"):
        return "chrome_tab", {"name": m.group(1)}
    for pat, keys, label in ((r"bookmark (this|the) page", [plat.MOD, "d"], "bookmark"),
                             (r"(open |show )?(my )?bookmarks", [plat.MOD, "shift", "o"] if not plat.IS_MAC else [plat.MOD, "option", "b"], "bookmarks"),
                             (r"(open |show )?(my |the )?(browser |chrome )?history", [plat.MOD, "y"] if plat.IS_MAC else ["ctrl", "h"], "history"),
                             (r"(open |show )?(the )?(browser|chrome) downloads", [plat.MOD, "shift", "j"] if plat.IS_MAC else ["ctrl", "j"], "downloads"),
                             (r"(open )?(an? )?(incognito|private) (window|tab)", [plat.MOD, "shift", "n"], "incognito"),
                             (r"(full ?screen|maximi[sz]e) (the )?video", ["f"], "video full screen"),
                             (r"mute (the )?video", ["m"], "mute video"),
                             (r"(skip |go )?forward( 10 seconds)?( in the video)?|skip ahead", ["l"], "forward"),
                             (r"(go )?back 10 seconds|rewind( the video)?", ["j"], "back"),
                             (r"(turn on |turn off |show |hide )?(captions|subtitles)", ["c"], "captions")):
        if re.fullmatch(pat, t):
            return "keys", {"keys": keys, "label": label}
    if re.fullmatch(r"skip (the |this )?ads?", t):
        return "click", {"text": "Skip", "how": "click"}
    # ---- music & media
    m = re.match(r"^play (.+?) on (spotify|youtube music)$", t)
    if m:
        return "music_app", {"q": m.group(1), "app": m.group(2)}
    m = re.match(r"^play (?:my )?(.+?) playlist(?: on youtube)?$", t)
    if m:
        return "youtube_play", {"query": m.group(1) + " playlist"}
    # ---- files by voice
    m = re.match(r"^(?:create|make) (?:a )?(?:new )?folder (?:called |named )?(.+?)(?: (?:on|in) (?:the |my )?(.+))?$", body, re.I)
    if m:
        return "folder_new", {"name": m.group(1).strip(" '\""), "where": (m.group(2) or "desktop").strip()}
    m = re.match(r"^(?:put|move|copy) (?:all )?(?:of )?(?:today'?s|todays|the new|this week'?s) (photos|pictures|pics|screenshots|downloads|files) "
                 r"(?:in|into|to) (?:a |the |my )?(?:new )?(.+?)(?: folder)?$", t)
    if m:
        return "files_today", {"kind": m.group(1), "folder": m.group(2), "copy": t.startswith("copy"),
                               "week": "week" in t}
    m = re.match(r"^(move|copy) (?:the |my )?(.+?) (?:file |folder )?(?:to|into) (?:the |my )?(.+?)(?: folder)?$", t)
    if m and not re.search(FILE_STOP, m.group(2)):
        return "file_op", {"op": m.group(1), "what": m.group(2), "to": m.group(3)}
    m = re.match(r"^rename (?:the |my )?(.+?) (?:file |folder )?(?:to|as) (.+)$", body, re.I)
    if m and not re.search(FILE_STOP, m.group(1).lower()) and not re.search(r"\bchat\b", t):
        return "file_rename", {"what": m.group(1), "new": m.group(2).strip(" '\"")}
    m = re.match(r"^(?:zip|compress) (?:the |my )?(.+?)(?: folder| file)?$", t)
    if m:
        return "file_zip", {"what": m.group(1)}
    m = re.match(r"^(?:delete|remove|trash|bin) (?:the |my )?(.+?) (file|folder|pdf|photo|picture|excel|document|video)s?$", t)
    if m and not re.search(FILE_STOP, m.group(1)):
        return "file_delete", {"what": f"{m.group(1)} {m.group(2) if m.group(2) not in ('file', 'folder') else ''}".strip(),
                               "folder": m.group(2) == "folder"}
    if re.fullmatch(r"undo (the |that |my )?(file )?(move|copy|rename|change)", t):
        return "file_undo", {}
    return None


# =================================================================== the powers
class Control:
    def control_init(self):
        self.share = None
        if self.cfg.get("local_share", True):
            try:
                import localshare
                import jarvis_more
                self.share = localshare.LocalShare(self, jarvis_more.DATA, LOG)
                self.share.start()
            except Exception as e:
                LOG("Local Share failed", e)
                self.share = None
        if self.opt("push_on_start", True):
            threading.Timer(30, lambda: self.push(f"{self.name} is online", "Your PC is on and ready. Open the Lalitha app to "
                                                  "use it from anywhere.", tags="green_circle")).start()
        self.pending_confirm = None
        self.agent_cancel = False
        self.agent_busy = False
        self.file_log = []

    # ------------------------------------------------------------- yes / no questions
    def control_pre(self, text, job):
        pc = getattr(self, "pending_confirm", None)
        if not pc:
            return False
        t = H.normalize(text)
        if time.time() > pc["until"]:
            self.pending_confirm = None
            return False
        if pc.get("strict") and re.match(r"^yes,? delete\b", t) or (not pc.get("strict") and YES.match(t)):
            self.pending_confirm = None
            pc["answer"] = True
            pc["event"].set()
            return True
        if pc.get("strict") and YES.match(t) and not NO.match(t):
            pc["until"] = time.time() + 30
            self.reply("To be safe, please say: yes, delete.", job)
            return True
        if NO.match(t):
            self.pending_confirm = None
            pc["answer"] = False
            pc["event"].set()
            return True
        return False

    def confirm(self, question, timeout=40, strict=False, job=None):
        """Ask a yes/no question and wait (call from a background thread, not the worker)."""
        ev = threading.Event()
        pc = {"event": ev, "answer": None, "until": time.time() + timeout, "strict": strict}
        self.pending_confirm = pc
        self.emit("jarvis", question)
        self.speaker.say(question, wait=True, force=True)
        if self.listener and self.opt("conversation_mode", True):
            self.listener.request(followup=True)
        ev.wait(timeout)
        if self.pending_confirm is pc:
            self.pending_confirm = None
        return bool(pc["answer"])

    def background(self, fn, *a):
        def run_():
            try:
                fn(*a)
            except Exception as e:
                LOG("background task", e)
                self.emit("sys", f"That didn't work: {str(e)[:150]}")
        threading.Thread(target=run_, daemon=True).start()

    # ------------------------------------------------------------- AI screen agent
    def vision_ok(self):
        return bool(self.claude_ready() or self.online_ready())

    def do_screen_agent(self, d, job, alive):
        if self.agent_busy:
            self.reply("I'm already doing a task on the screen. Say 'stop' to cancel it.", job)
            return
        if not self.vision_ok():
            self.reply("Taking control of the screen needs the internet and the free Gemini key, because the offline AI "
                       "can't see the screen well enough to click. Connect to the internet and try again.", job)
            return
        task = d["task"].strip()
        self.reply(f"Taking control. I'll {task[0].lower() + task[1:]}. Hands off the mouse; say 'stop' anytime.", job)
        self.speaker.wait()
        self.background(self.agent_run, task)

    def agent_run(self, task, max_steps=None):
        import pyautogui
        self.agent_busy, self.agent_cancel = True, False
        max_steps = max_steps or int(self.cfg.get("agent_max_steps", 25))
        self.emit("agent", True)
        history, last_shot = [], None
        W, Hh = pyautogui.size()
        try:
            for step in range(max_steps):
                if self.agent_cancel:
                    self.emit("sys", "Screen task stopped.")
                    return
                img = self.grab_screen()
                if not img:
                    raise RuntimeError("couldn't see the screen")
                small = img.copy()
                small.thumbnail((1366, 1366))
                prompt = (
                    f"You control a {'Mac' if plat.IS_MAC else 'Windows'} computer for {self.cfg.get('your_name')} to do this task:\n"
                    f"TASK: {task}\n\nSteps done so far:\n" + ("\n".join(f"{i + 1}. {h}" for i, h in enumerate(history[-12:])) or "none") +
                    "\n\nLook at the current screenshot and choose the ONE next action. Reply ONLY with JSON:\n"
                    '{"see": "what is on screen, short", "action": "click|double_click|right_click|type|key|hotkey|scroll|open|wait|done|fail", '
                    '"point": [y, x], "text": "", "keys": [], "direction": "up|down", "risky": false, "say": "short status for the user"}\n'
                    "Rules: point is the centre of the target in 0-1000 coordinates ([y, x], y from top, x from left). "
                    "type = type text into the focused box (click the box first). key = one key like enter/tab/esc. "
                    "hotkey = keys together like [\"ctrl\", \"l\"]. open = open an app or website by name in 'text'. "
                    "Set risky=true BEFORE any step that sends a message/email, posts, pays, buys, deletes, submits a form or "
                    "changes settings - the user will be asked. Use done when the task is complete (say what was done), "
                    "fail if impossible (say why). Never type passwords or card numbers.")
                msgs = [{"role": "user", "content": prompt, "images": [self.img_b64(small, 1366, 80)]}]
                res = parse_json(self.llm(msgs, temperature=0.1, vision=True, fmt="json")) or {}
                act = (res.get("action") or "").lower()
                say = res.get("say") or res.get("see") or ""
                LOG("agent step", step + 1, act, res.get("point"), res.get("text", "")[:40], say[:80])
                self.emit("caption", f"STEP {step + 1}: {say}"[:150])
                if act == "done":
                    self.emit("sys", f"Screen task done: {say}")
                    self.speaker.say(say or "Done.", wait=False, force=True)
                    return
                if act == "fail" or not act:
                    self.emit("sys", f"Screen task stopped: {say or 'I could not work out the next step.'}")
                    self.speaker.say(say or "Sorry, I couldn't finish that.", wait=False, force=True)
                    return
                if res.get("risky"):
                    if not self.confirm(f"{say or 'Next step'}. Shall I go ahead? Say yes or no.", job=None):
                        self.speaker.say("Okay, I stopped.", wait=False, force=True)
                        return
                x = y = None
                pt = res.get("point")
                if isinstance(pt, list) and len(pt) == 2:
                    y, x = int(pt[0]), int(pt[1])
                    x, y = int(max(0, min(1000, x)) / 1000 * W), int(max(0, min(1000, y)) / 1000 * Hh)
                if act in ("click", "double_click", "right_click") and x is not None:
                    plat.click_at(x, y, double=act == "double_click", right=act == "right_click")
                elif act == "type":
                    txt = str(res.get("text", ""))
                    if re.search(r"\b\d{12,19}\b", txt):
                        raise RuntimeError("refused to type a card/account number")
                    plat.type_text(txt)
                elif act == "key":
                    k = str(res.get("text") or (res.get("keys") or ["enter"])[0]).lower()
                    plat.press(k)
                elif act == "hotkey":
                    ks = [str(k).lower().replace("cmd", "command") for k in res.get("keys") or []]
                    if ks:
                        plat.hotkey(ks)
                elif act == "scroll":
                    if x is not None:
                        pyautogui.moveTo(x, y)
                    plat.scroll(res.get("direction", "down"), 6)
                elif act == "open":
                    self.open_anything(str(res.get("text", "")))
                elif act == "wait":
                    time.sleep(2)
                history.append(f"{act} {res.get('text', '') or ''} {('at ' + str(pt)) if pt else ''} - {say}".strip())
                time.sleep(1.4 if act in ("click", "double_click", "open", "key", "hotkey") else 0.8)
            self.speaker.say("That's taking too many steps, so I stopped. Tell me the next step and I'll continue.",
                             wait=False, force=True)
        finally:
            self.agent_busy = False
            self.emit("agent", False)
            self.emit("caption", "")

    def open_anything(self, name):
        name = name.strip()
        if re.match(r"^(https?://|www\.)|\.\w{2,4}(/|$)", name):
            H.open_path(name if name.startswith("http") else "https://" + name)
            return
        found = self.finder.find(name)
        if found:
            H.open_path(found[2])
        else:
            H.open_path("https://www.google.com/search?q=" + quote_plus(name))
        time.sleep(2.5)

    # ------------------------------------------------------------- contacts
    def contacts(self):
        out = []
        for c in self.customers.active():
            out.append({"name": c.get("name", ""), "phone": c.get("phone", ""), "email": c.get("email", "")})
        for c in self.saved.get("team") or []:
            out.append({"name": c["name"], "phone": c["phone"], "email": ""})
        for c in self.saved.get("emergency_contacts") or []:
            out.append({"name": c["name"], "phone": c["phone"], "email": ""})
        for c in self.saved.get("contacts") or []:
            out.append(c)
        return [c for c in out if c.get("name")]

    def find_contact(self, name, need="phone"):
        name = name.lower().strip()
        cs = [c for c in self.contacts() if c.get(need)]
        exact = [c for c in cs if c["name"].lower() == name or c["name"].lower().split()[0] == name]
        if exact:
            return exact[0]
        names = {c["name"].lower(): c for c in cs}
        m = difflib.get_close_matches(name, list(names), 1, 0.7)
        if m:
            return names[m[0]]
        part = [c for c in cs if name in c["name"].lower()]
        return part[0] if part else None

    def do_contact_save(self, d, job, alive):
        cs = self.saved.get("contacts") or []
        name = d["name"].title()
        rec = next((c for c in cs if c["name"].lower() == name.lower()), None)
        if not rec:
            rec = {"name": name, "phone": "", "email": ""}
            cs.append(rec)
        if d.get("phone"):
            rec["phone"] = d["phone"]
        if d.get("email"):
            rec["email"] = d["email"]
        self.saved["contacts"] = cs
        self.save_state()
        self.reply(f"Saved {name}'s {'number' if d.get('phone') else 'email'}.", job)

    # ------------------------------------------------------------- WhatsApp by voice
    def do_wa_send(self, d, job, alive):
        c = self.find_contact(d["name"])
        msg = d["text"].strip()
        msg = msg[0].upper() + msg[1:] if msg else msg
        if not c:
            if self.vision_ok():
                self.reply(f"{d['name']} isn't in my contacts, so I'll find them in WhatsApp myself.", job)
                self.speaker.wait()
                self.background(self.agent_run, f"Open WhatsApp, search the chat named '{d['name']}', open it, type this "
                                                f"message and send it (risky step: ask before pressing send): {msg}")
            else:
                self.reply(f"I don't have {d['name']}'s number. Say 'save contact {d['name']} 98765 43210'.", job)
            return

        def go():
            if not self.confirm(f"Send to {c['name']} on WhatsApp: {msg}. Shall I send it?"):
                self.speaker.say("Okay, not sent.", wait=False, force=True)
                return
            ok = self.whatsapp_send(c["phone"], msg)
            self.emit("sys", f"WhatsApp to {c['name']}: {'sent' if ok else 'failed'} - {msg}")
            self.speaker.say(f"Sent to {c['name']}." if ok else "WhatsApp didn't open.", wait=False, force=True)
        if self.cfg.get("whatsapp_confirm", True):
            self.background(go)
        else:
            ok = self.whatsapp_send(c["phone"], msg)
            self.reply(f"Sent to {c['name']}." if ok else "WhatsApp didn't open.", job)

    # ------------------------------------------------------------- system settings
    def do_sys_toggle(self, d, job, alive):
        what, on = d["what"], d["on"]
        st = "on" if on else "off"
        if what in ("wifi", "bluetooth"):
            if plat.IS_WIN:
                out = ps(WIN_RADIO_PS.replace("__KIND__", "WiFi" if what == "wifi" else "Bluetooth")
                         .replace("__STATE__", "On" if on else "Off"))
                if "ok" in out:
                    return self.reply(f"{'Wi-Fi' if what == 'wifi' else 'Bluetooth'} {st}.", job)
            elif plat.IS_MAC and what == "wifi":
                dev = re.search(r"Wi-Fi\nDevice: (\w+)", run(["networksetup", "-listallhardwareports"]))
                run(["networksetup", "-setairportpower", dev.group(1) if dev else "en0", st])
                return self.reply(f"Wi-Fi {st}.", job)
            self.do_settings_page({"what": what}, job, alive, quiet=True)
            return self.reply(f"I've opened the {what} settings; flip the switch {st}.", job)
        if what == "dark mode":
            if plat.IS_WIN:
                v = "0" if on else "1"
                for k in ("AppsUseLightTheme", "SystemUsesLightTheme"):
                    run(["reg", "add", r"HKCU\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize", "/v", k,
                         "/t", "REG_DWORD", "/d", v, "/f"])
            elif plat.IS_MAC:
                plat.osa(f'tell application "System Events" to tell appearance preferences to set dark mode to {str(on).lower()}')
            return self.reply("Dark mode on." if on else "Light mode on.", job)
        if what == "night light":
            self.do_settings_page({"what": "night light"}, job, alive, quiet=True)
            return self.reply(f"Night light settings are open; switch it {st}.", job)

    def do_brightness(self, d, job, alive):
        v = d["v"]
        cur = None
        if plat.IS_WIN:
            out = ps("(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness).CurrentBrightness")
            m = re.search(r"\d+", out)
            cur = int(m.group(0)) if m else None
        if v.isdigit():
            lvl = max(0, min(100, int(v)))
        elif v in ("max", "maximum", "full"):
            lvl = 100
        elif v in ("low", "minimum"):
            lvl = 10
        else:
            up = v in ("up", "brighter")
            if plat.IS_MAC:
                for _ in range(3):
                    plat.osa(f'tell application "System Events" to key code {144 if up else 145}')
                return self.reply("Brighter." if up else "Dimmer.", job)
            lvl = max(0, min(100, (cur if cur is not None else 60) + (20 if up else -20)))
        if plat.IS_WIN:
            out = ps(f"(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods).WmiSetBrightness(1,{lvl})")
            if "error" in out.lower() or cur is None:
                self.do_settings_page({"what": "display"}, job, alive, quiet=True)
                return self.reply("This screen doesn't let me change brightness directly; I've opened display settings.", job)
            return self.reply(f"Brightness {lvl} percent.", job)
        if plat.IS_MAC:
            steps = 16
            for _ in range(steps):
                plat.osa('tell application "System Events" to key code 145')
            for _ in range(round(lvl / 100 * steps)):
                plat.osa('tell application "System Events" to key code 144')
            return self.reply(f"Brightness about {lvl} percent.", job)

    def do_settings_page(self, d, job, alive, quiet=False):
        w = d["what"].replace("wi fi", "wifi")
        if plat.IS_WIN:
            H.open_path(SETTINGS_WIN.get(w, "ms-settings:"))
        elif plat.IS_MAC:
            run(["open", "x-apple.systempreferences:" + SETTINGS_MAC.get(w, "com.apple.systempreferences")])
        if not quiet:
            self.reply(f"Opening {w} settings.", job)

    def do_empty_bin(self, d, job, alive):
        def go():
            if not self.confirm("Empty the Recycle Bin? Files in it will be gone for good. Say: yes, delete.", strict=True):
                self.speaker.say("Okay, I left it.", wait=False, force=True)
                return
            if plat.IS_WIN:
                ps("Clear-RecycleBin -Force -ErrorAction SilentlyContinue")
            elif plat.IS_MAC:
                plat.osa('tell application "Finder" to empty trash')
            self.speaker.say("Recycle Bin emptied.", wait=False, force=True)
            self.emit("sys", "Recycle Bin emptied.")
        self.background(go)

    def do_sys_sleep(self, d, job, alive):
        self.reply("Going to sleep. Goodnight.", job)
        self.speaker.wait()
        time.sleep(1)
        if plat.IS_WIN:
            ps("Add-Type -Assembly System.Windows.Forms; [System.Windows.Forms.Application]::SetSuspendState('Suspend', $false, $false)")
        elif plat.IS_MAC:
            run(["pmset", "sleepnow"])

    def do_restart(self, d, job, alive):
        mins = max(1, d.get("minutes", 1))
        if plat.IS_WIN:
            run(["shutdown", "/r", "/t", str(mins * 60)])
        elif plat.IS_MAC:
            threading.Timer(mins * 60, lambda: plat.osa('tell application "System Events" to restart')).start()
        self.reply(f"Restarting in {mins} minute{'s' if mins > 1 else ''}. Save your work. Say 'cancel shutdown' to stop.", job)

    # ------------------------------------------------------------- windows & apps
    def procs_named(self, name):
        import psutil
        key = APP_EXE.get(name.lower(), name.lower().replace(" ", ""))
        out = []
        for p in psutil.process_iter(["name", "pid"]):
            n = (p.info.get("name") or "").lower()
            if n and (n.startswith(key) or n.replace(".exe", "") == key) and p.info["pid"] != os.getpid():
                out.append(p)
        return out

    def do_app_close(self, d, job, alive):
        name = d["name"].strip()
        if d.get("force"):
            procs = self.procs_named(name)
            if not procs:
                self.reply(f"{name.title()} isn't running.", job)
                return

            def go():
                if not self.confirm(f"Force close {name}? Unsaved work in it will be lost. Say yes or no."):
                    self.speaker.say("Okay, I left it open.", wait=False, force=True)
                    return
                for p in procs:
                    try:
                        p.kill()
                    except Exception:
                        pass
                self.speaker.say(f"{name.title()} closed.", wait=False, force=True)
            self.background(go)
            return
        if plat.IS_MAC:
            app = plat.switch_to_app(name)
            if app:
                plat.osa(f'tell application "{app}" to quit')
                return self.reply(f"Closing {app}.", job)
        else:
            try:
                import pygetwindow as gw
                wins = [w for w in gw.getAllWindows() if w.title and name.lower() in w.title.lower()
                        and self.name.lower() not in w.title.lower()]
                for w in wins:
                    w.close()
                if wins:
                    return self.reply(f"Closing {name}. If it asks to save, choose there.", job)
            except Exception as e:
                LOG("close window", e)
            procs = self.procs_named(name)
            if procs:
                for p in procs:
                    try:
                        p.terminate()
                    except Exception:
                        pass
                return self.reply(f"Closing {name}.", job)
        self.reply(f"I can't find {name} open.", job)

    def do_win_state(self, d, job, alive):
        name, how = d["name"], d["how"]
        title = plat.switch_to_app(name)
        if not title:
            self.reply(f"I can't find {name} open.", job)
            return
        time.sleep(0.3)
        if plat.IS_MAC:
            plat.hotkey(["command", "m"] if how == "mini" else ["ctrl", "command", "f"])
        else:
            try:
                import pygetwindow as gw
                w = next(w for w in gw.getAllWindows() if w.title == title)
                {"mini": w.minimize, "maxi": w.maximize, "rest": w.restore}[how]()
            except Exception:
                plat.hotkey(["win", "down" if how == "mini" else "up"])
        self.reply("Done.", job)

    def do_side_by_side(self, d, job, alive):
        a = plat.switch_to_app(d["left"])
        if not a:
            self.do_open({"target": d["left"]}, job, alive)
            time.sleep(3)
            a = plat.switch_to_app(d["left"])
        if plat.IS_MAC:
            self.mac_half(a, left=True)
        else:
            plat.hotkey(["win", "left"])
            time.sleep(0.6)
            plat.press("esc")
        time.sleep(0.4)
        b = plat.switch_to_app(d["right"])
        if not b:
            self.do_open({"target": d["right"]}, job, alive)
            time.sleep(3)
            b = plat.switch_to_app(d["right"])
        if plat.IS_MAC:
            self.mac_half(b, left=False)
        else:
            plat.hotkey(["win", "right"])
            time.sleep(0.6)
            plat.press("esc")
        self.reply(f"{d['left'].title()} on the left, {d['right'].title()} on the right." if a and b else
                   "I arranged what I could find.", job)

    def mac_half(self, app, left=True):
        if not app:
            return
        import pyautogui
        w, h = pyautogui.size()
        x = 0 if left else w // 2
        plat.osa(f'tell application "System Events" to tell process "{app}" to set position of window 1 to {{{x}, 25}}')
        plat.osa(f'tell application "System Events" to tell process "{app}" to set size of window 1 to {{{w // 2}, {h - 25}}}')

    def do_apps_open(self, d, job, alive):
        wl = [w for w in self.window_list() if self.name.lower() not in w.lower()]
        if not wl:
            self.reply("Nothing else is open.", job)
            return
        self.emit("sys", "OPEN: " + "  ·  ".join(wl[:20]))
        self.reply(f"{len(wl)} windows are open, including " + ", ".join(w.split(" - ")[-1] for w in wl[:4]) + ".", job)

    KIND_EXT = {"excel": (".xlsx", ".xls", ".csv"), "sheet": (".xlsx", ".xls", ".csv"), "word": (".docx", ".doc"),
                "document": (".docx", ".doc", ".pdf"), "pdf": (".pdf",), "photo": (".jpg", ".jpeg", ".png", ".heic"),
                "picture": (".jpg", ".jpeg", ".png"), "screenshot": (".png",), "video": (".mp4", ".mov", ".mkv"),
                "quotation": (".xlsx", ".pdf"), "powerpoint": (".pptx", ".ppt"), "presentation": (".pptx",),
                "download": None, "file": None}

    def do_open_latest(self, d, job, alive):
        kind = d["kind"].lower().rstrip("s")
        exts = next((v for k, v in self.KIND_EXT.items() if k in kind), None)
        words = [w for w in re.findall(r"[a-z0-9]+", kind) if not any(w.startswith(k) for k in self.KIND_EXT)]
        best = None
        for name, path, mtime in getattr(self.files, "files", []):
            if exts and not name.endswith(exts):
                continue
            if "download" in kind and "download" not in path.lower():
                continue
            if words and not all(w in path.lower() for w in words):
                continue
            if not best or mtime > best[1]:
                best = (path, mtime)
        if not best:
            self.reply(f"I couldn't find a recent {d['kind']} file.", job)
            return
        H.open_path(best[0])
        self.reply(f"Opening {Path(best[0]).name}, from {dt.datetime.fromtimestamp(best[1]):%d %b}.", job)

    # ------------------------------------------------------------- Chrome & web
    def do_maps(self, d, job, alive):
        to = d["to"].strip()
        if d["directions"]:
            url = "https://www.google.com/maps/dir/?api=1&destination=" + quote_plus(to)
            self.reply(f"Here's the way to {to} on Google Maps.", job)
        else:
            url = "https://www.google.com/maps/search/" + quote_plus(to)
            self.reply(f"Showing {to} on the map.", job)
        H.open_path(url)

    def do_site_search(self, d, job, alive):
        site = d["site"]
        H.open_path(SITES[site].format(quote_plus(d["q"])))
        self.reply(f"Searching {d['q']} on {site.title()}.", job)

    def do_chrome_tab(self, d, job, alive):
        if not plat.switch_to_app("chrome") and not plat.switch_to_app("google chrome"):
            self.reply("Chrome isn't open.", job)
            return
        time.sleep(0.4)
        plat.hotkey([plat.MOD, "shift", "a"])
        time.sleep(0.7)
        plat.type_text(d["name"])
        time.sleep(0.6)
        plat.press("enter")
        self.reply(f"Switched to the {d['name']} tab.", job)

    # ------------------------------------------------------------- music apps
    def do_music_app(self, d, job, alive):
        q, app = d["q"], d["app"]
        if app == "youtube music":
            import requests
            try:
                r = requests.get("https://www.youtube.com/results?search_query=" + quote_plus(q + " song"), headers=UA, timeout=10)
                vid = (re.findall(r'"videoId":"([\w-]{11})"', r.text) or [None])[0]
            except Exception:
                vid = None
            H.open_path(f"https://music.youtube.com/watch?v={vid}" if vid else SITES["youtube music"].format(quote_plus(q)))
            self.reply(f"Playing {q} on YouTube Music.", job)
            return
        H.open_path("spotify:search:" + quote(q))
        if self.vision_ok():
            self.reply(f"Opening Spotify for {q}. I'll press play.", job)
            self.speaker.wait()
            time.sleep(4)
            self.background(self.agent_run, f"Spotify is showing search results for '{q}'. Play the top result "
                                            "(double-click the first song, or click the big green play button). Then done.", 8)
        else:
            self.reply(f"Spotify is open with {q}. Press play on the first result.", job)

    # ------------------------------------------------------------- files by voice
    def resolve_folder(self, where, create=False):
        w = where.strip().lower()
        home = Path.home()
        named = {"desktop": home / "Desktop", "documents": home / "Documents", "downloads": home / "Downloads",
                 "pictures": home / "Pictures", "photos": home / "Pictures", "music": home / "Music", "videos": home / "Videos"}
        for k, p in named.items():
            if w in (k, k.rstrip("s")):
                if plat.IS_WIN and not p.exists() and (home / "OneDrive" / p.name).exists():
                    return home / "OneDrive" / p.name
                return p
        m = re.search(r"([a-zA-Z]:\\[^\"<>|?*]*|/[^\"<>|?*]+)", where)
        if m and Path(m.group(1)).is_dir():
            return Path(m.group(1))
        try:
            found = self.finder.find(where)
            if found and Path(found[2]).is_dir():
                return Path(found[2])
        except Exception:
            pass
        if create:
            p = named["pictures"] / where.strip().title()
            return p
        return None

    def find_file(self, what):
        res = self.files.search(what, limit=5) if getattr(self.files, "ready", True) else []
        return res[0] if res else None

    def do_folder_new(self, d, job, alive):
        base = self.resolve_folder(d["where"]) or Path.home() / "Desktop"
        p = base / re.sub(r'[<>:"/\\|?*]', "", d["name"]).strip().title()
        p.mkdir(parents=True, exist_ok=True)
        self.file_log.append(("mkdir", str(p), None))
        self.reply(f"Created the folder {p.name} in {base.name}.", job)

    def do_files_today(self, d, job, alive):
        kind = d["kind"]
        exts = {"photos": (".jpg", ".jpeg", ".png", ".heic", ".webp"), "pictures": (".jpg", ".jpeg", ".png", ".heic"),
                "pics": (".jpg", ".jpeg", ".png", ".heic"), "screenshots": (".png",), "downloads": None, "files": None}[kind]
        home = Path.home()
        roots = [home / "Downloads"] if kind == "downloads" else \
            [home / "Pictures", home / "OneDrive" / "Pictures", home / "Downloads", home / "Desktop", home / "OneDrive" / "Desktop"]
        since = time.time() - (7 * 86400 if d.get("week") else
                               (time.time() - dt.datetime.combine(dt.date.today(), dt.time()).timestamp()))
        dest = self.resolve_folder(d["folder"]) or (home / "Pictures" / d["folder"].strip().title())
        dest.mkdir(parents=True, exist_ok=True)
        moved = []
        for r in roots:
            if not r.exists():
                continue
            for p in r.rglob("*"):
                try:
                    if p.is_file() and (exts is None or p.suffix.lower() in exts) and p.stat().st_mtime >= since \
                            and dest not in p.parents and "lalitha" not in str(p.parent).lower():
                        target = dest / p.name
                        n = 1
                        while target.exists():
                            target = dest / f"{p.stem} ({n}){p.suffix}"
                            n += 1
                        (shutil.copy2 if d["copy"] else shutil.move)(str(p), str(target))
                        moved.append((str(p), str(target)))
                except Exception as e:
                    LOG("file move", p, e)
                if len(moved) >= 500:
                    break
        if not moved:
            self.reply(f"I didn't find any {kind} from {'this week' if d.get('week') else 'today'}.", job)
            return
        self.file_log.append(("copy" if d["copy"] else "move", None, moved))
        H.open_path(str(dest))
        self.reply(f"{'Copied' if d['copy'] else 'Moved'} {len(moved)} {kind} into {dest.name}. Say 'undo the move' to put "
                   "them back.", job)

    def do_file_op(self, d, job, alive):
        src = self.find_file(d["what"])
        if not src:
            self.reply(f"I couldn't find {d['what']}.", job)
            return
        dest = self.resolve_folder(d["to"], create=True)
        dest.mkdir(parents=True, exist_ok=True)
        target = dest / Path(src).name
        if target.exists():
            self.reply(f"{target.name} is already in {dest.name}.", job)
            return
        (shutil.copy2 if d["op"] == "copy" else shutil.move)(src, str(target))
        self.file_log.append((d["op"], None, [(src, str(target))]))
        self.reply(f"{'Copied' if d['op'] == 'copy' else 'Moved'} {Path(src).name} to {dest.name}.", job)

    def do_file_rename(self, d, job, alive):
        src = self.find_file(d["what"])
        if not src:
            self.reply(f"I couldn't find {d['what']}.", job)
            return
        p = Path(src)
        new = re.sub(r'[<>:"/\\|?*]', "", d["new"]).strip()
        if not Path(new).suffix:
            new += p.suffix
        target = p.with_name(new)
        if target.exists():
            self.reply(f"There's already a file called {new} there.", job)
            return
        p.rename(target)
        self.file_log.append(("move", None, [(str(p), str(target))]))
        self.reply(f"Renamed {p.name} to {target.name}.", job)

    def do_file_zip(self, d, job, alive):
        p = self.resolve_folder(d["what"])
        src = str(p) if p else self.find_file(d["what"])
        if not src:
            self.reply(f"I couldn't find {d['what']}.", job)
            return
        src = Path(src)
        base = src.parent / src.stem
        if src.is_dir():
            out = shutil.make_archive(str(base), "zip", str(src))
        else:
            import zipfile
            out = str(base) + ".zip"
            with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
                z.write(src, src.name)
        try:
            plat.show_in_folder(out)
        except Exception:
            pass
        self.reply(f"Made {Path(out).name} ({Path(out).stat().st_size / 1e6:.1f} MB).", job)

    def do_file_delete(self, d, job, alive):
        p = self.resolve_folder(d["what"]) if d.get("folder") else None
        src = str(p) if p else self.find_file(d["what"])
        if not src or not Path(src).exists():
            self.reply(f"I couldn't find {d['what']}.", job)
            return
        src = Path(src)
        home = Path.home()
        if src in (home, home / "Desktop", home / "Documents", home / "Downloads", home / "Pictures") or len(src.parts) <= 2:
            self.reply("I won't delete a main folder like that.", job)
            return

        def go():
            what = f"the folder {src.name} and everything in it" if src.is_dir() else src.name
            if not self.confirm(f"Delete {what}? It goes to the Recycle Bin. Say: yes, delete.", strict=True):
                self.speaker.say("Okay, I kept it.", wait=False, force=True)
                return
            try:
                from send2trash import send2trash
                send2trash(str(src))
                self.speaker.say(f"Moved {src.name} to the Recycle Bin.", wait=False, force=True)
                self.emit("sys", f"Deleted (in Recycle Bin): {src}")
            except ImportError:
                self.speaker.say("I need one more small part to delete safely. Run install.bat again.", wait=False, force=True)
        self.background(go)

    def do_file_undo(self, d, job, alive):
        if not self.file_log:
            self.reply("There's nothing to undo.", job)
            return
        op, path, pairs = self.file_log.pop()
        n = 0
        if op == "mkdir":
            try:
                Path(path).rmdir()
                n = 1
            except OSError:
                self.reply("The new folder isn't empty, so I left it.", job)
                return
        elif op == "move":
            for a, b in reversed(pairs):
                if Path(b).exists() and not Path(a).exists():
                    Path(a).parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(b, a)
                    n += 1
        elif op == "copy":
            for a, b in pairs:
                if Path(b).exists():
                    Path(b).unlink()
                    n += 1
        self.reply(f"Undone ({n} item{'s' if n != 1 else ''}).", job)

    # ------------------------------------------------------------- sharing files between devices
    def share_paths(self, what):
        """Turn 'the copied files' / 'this screenshot' / 'the radisson quotation' into file paths."""
        w = what.lower().strip()
        if re.search(r"\bcopied\b|\bclipboard\b", w):
            return [p for p in self.clipboard_files() if Path(p).is_file()]
        if re.search(r"\b(a |this |the )?screen ?shot\b|\b(my |the )?screen\b", w) and not re.search(r"\blast\b", w):
            img = self.grab_screen()
            folder = Path(os.path.expanduser(self.cfg["screenshots_folder"]))
            folder.mkdir(parents=True, exist_ok=True)
            p = folder / f"Screenshot {dt.datetime.now():%Y-%m-%d %H%M%S}.png"
            img.save(p)
            return [str(p)]
        m = re.match(r"^(?:the |my )?(?:last|latest|newest) (\d+ )?(photo|photos|picture|pictures|screenshot|screenshots|download|downloads|pdf|excel|file|video)s?$", w)
        if m:
            n = int(m.group(1) or (5 if m.group(2).endswith("s") else 1))
            kind = m.group(2).rstrip("s")
            exts = {"photo": (".jpg", ".jpeg", ".png", ".heic"), "picture": (".jpg", ".jpeg", ".png"), "screenshot": (".png",),
                    "pdf": (".pdf",), "excel": (".xlsx", ".xls", ".csv"), "video": (".mp4", ".mov")}.get(kind)
            items = [(mt, p) for nm, p, mt in getattr(self.files, "files", [])
                     if (not exts or nm.endswith(exts)) and (kind != "download" or "download" in p.lower())
                     and (kind != "screenshot" or "screenshot" in p.lower())]
            return [p for _, p in sorted(items, reverse=True)[:n] if Path(p).exists()]
        p = self.resolve_folder(what)
        if p and p.is_dir():
            return [str(x) for x in sorted(p.iterdir()) if x.is_file()][:50]
        f = self.find_file(re.sub(r"^(the|my|this|that) ", "", w))
        return [f] if f else []

    def do_share_send(self, d, job, alive):
        to = d["to"].lower()
        paths = self.share_paths(d["what"])
        if not paths:
            self.reply(f"I couldn't find {d['what']}. Copy the files in File Explorer and say 'send the copied files to my phone'.", job)
            return
        size = sum(Path(p).stat().st_size for p in paths)
        label = Path(paths[0]).name if len(paths) == 1 else f"{len(paths)} files"
        dev = None
        if self.share and "iphone" not in to and "ipad" not in to:
            dev, _ = self.share.find_device(to)
        if dev:
            self.reply(f"Sending {label} ({size / 1e6:.1f} MB) to {dev.get('alias')}. Accept it on that device.", job)

            def go():
                res = self.share.send_files(dev, paths)
                msg = {"done": f"Sent {label} to {dev.get('alias')}.", "declined": f"{dev.get('alias')} declined the files."}.get(
                    res, f"Sending failed ({res}). Keep Lalitha Local Share open on that device.")
                self.emit("sys", msg)
                self.speaker.say(msg, wait=False, force=True)
            self.background(go)
            return
        if any(w in to for w in ("android", "mac", "laptop", "pc", "computer")):
            self.reply("I can't see that device. Open Lalitha Local Share on it, on the same Wi-Fi, and try again.", job)
            return
        # iPhone (or no Local Share app found): put it in the phone app's inbox and ping the phone
        links = self.to_phone_inbox(paths)
        self.reply(f"{label} is ready on your iPhone: open the Lalitha app, PC tab, 'From PC', and tap Download.", job)
        ph = getattr(self, "phone", None)
        if ph and links:
            self.push("File from your PC", f"{label} - tap to download", click=ph.url + links[0])

    def to_phone_inbox(self, paths):
        import secrets as _s
        inbox = [x for x in (self.saved.get("phone_inbox") or []) if time.time() - x["t"] < 7 * 86400 and Path(x["path"]).exists()]
        links = []
        for p in paths:
            tok = _s.token_urlsafe(18)
            inbox.append({"token": tok, "path": str(p), "name": Path(p).name, "size": Path(p).stat().st_size, "t": time.time()})
            links.append(f"/dl/{tok}")
        self.saved["phone_inbox"] = inbox[-50:]
        self.save_state()
        ph = getattr(self, "phone", None)
        if ph:
            ph.feed.add("files", [{"name": Path(p).name, "link": ln} for p, ln in zip(paths, links)], None)
        return links

    def files_received(self, sender, paths):
        n = len(paths)
        folder = Path(paths[0]).parent if paths else ""
        msg = f"Received {n} file{'s' if n != 1 else ''} from {sender}."
        self.emit("sys", f"{msg} Saved in {folder}")
        self.emit("files", paths)
        for p in paths:
            self.grant(p, 60 * 24)
        self.notify(msg, "Lalitha Local Share")
        self.speaker.say(msg + " They're in Downloads, Lalitha Received.", wait=False, force=True)
        self.log_alert(msg)

    def do_share_devices(self, d, job, alive):
        if not self.share:
            self.reply("File sharing isn't running. Run install.bat again, then restart me.", job)
            return
        devs = self.share.scan()
        if not devs:
            self.reply(f"I don't see any devices. Open Lalitha Local Share on your phone or laptop, on the same Wi-Fi. "
                       f"This PC shows up there as {self.share.alias}.", job)
            return
        self.emit("sys", "DEVICES: " + "  ·  ".join(f"{x.get('alias')} ({x.get('deviceType', '')}, {x['ip']})" for x in devs))
        self.reply(f"I can see {len(devs)} device{'s' if len(devs) > 1 else ''}: " + ", ".join(x.get("alias", "") for x in devs) +
                   ". iPhones use the Lalitha phone app instead.", job)

    def do_share_open(self, d, job, alive):
        folder = self.share.received_dir if self.share else Path.home() / "Downloads" / "Lalitha Received"
        folder.mkdir(parents=True, exist_ok=True)
        H.open_path(str(folder))
        self.reply("Opening your received files.", job)

    # ------------------------------------------------------------- email
    def gmail_creds(self):
        a, p = features.secret_get("gmail_address"), features.secret_get("gmail_app_password")
        return (a, p.replace(" ", "")) if a and p else (None, None)

    def smtp_send(self, to, subject, body, reply_to_id=None):
        import smtplib
        from email.message import EmailMessage
        from email.utils import make_msgid
        a, p = self.gmail_creds()
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = a, to, subject
        msg["Message-ID"] = make_msgid()
        if reply_to_id:
            msg["In-Reply-To"] = msg["References"] = reply_to_id
        msg.set_content(body)
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=20) as s:
            s.login(a, p)
            s.send_message(msg)

    def draft_email(self, to_name, about, original=None):
        sig = f"{self.cfg.get('your_name')}\n{self.cfg.get('business_name')}\n{self.cfg.get('business_phone', '')}"
        ctx = f"\nThe email being replied to:\n{original[:4000]}\n" if original else ""
        res = parse_json(self.llm([{"role": "user", "content":
                                    f"Write a short, polite, professional email from {self.cfg.get('your_name')} "
                                    f"({self.cfg.get('about_me')}) to {to_name}. What it should say: {about}.{ctx}\n"
                                    'Reply ONLY with JSON: {"subject": "", "body": "greeting, 2-6 short lines, then sign-off"}. '
                                    f"End the body with this signature:\n{sig}"}],
                                  temperature=0.5, fmt="json", private=self.is_private(about))) or {}
        return res.get("subject") or "Hello", res.get("body") or about

    def do_email_send(self, d, job, alive):
        a, p = self.gmail_creds()
        if not a:
            self.emit("connect_google")
            self.reply("Connect Gmail first (Menu > Connect Gmail and Google Calendar), then ask again.", job)
            return
        to = d["to"]
        name = to
        if "@" not in to:
            c = self.find_contact(to, need="email")
            if not c:
                self.reply(f"I don't have {to}'s email. Say 'save email of {to} as' and the address.", job)
                return
            to, name = c["email"], c["name"]
        self.speaker.say("Writing the email.", wait=False)
        subject, body = self.draft_email(name, d["about"])

        def go():
            self.emit("jarvis", f"To: {to}\nSubject: {subject}\n\n{body}")
            if not self.confirm(f"Email to {name} is ready, subject: {subject}. Shall I send it?"):
                self.speaker.say("Okay, not sent. It's on the screen if you want to copy it.", wait=False, force=True)
                return
            self.smtp_send(to, subject, body)
            self.speaker.say(f"Email sent to {name}.", wait=False, force=True)
        self.background(go)

    def latest_email(self, frm=""):
        import email
        import imaplib
        from email.header import decode_header, make_header
        a, p = self.gmail_creds()
        m = imaplib.IMAP4_SSL("imap.gmail.com", 993, timeout=15)
        try:
            m.login(a, p)
            m.select("INBOX", readonly=True)
            crit = f'(FROM "{frm}")' if frm else "ALL"
            typ, data = m.search(None, crit)
            ids = data[0].split() if data and data[0] else []
            if not ids:
                return None
            typ, msg = m.fetch(ids[-1], "(BODY.PEEK[])")
            e = email.message_from_bytes(msg[0][1])
            body = ""
            for part in e.walk():
                if part.get_content_type() == "text/plain" and not part.get_filename():
                    body = part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", "ignore")
                    break
            if not body:
                for part in e.walk():
                    if part.get_content_type() == "text/html":
                        from jarvis_more import html_text
                        body = html_text(part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", "ignore"))
                        break
            dec = lambda v: str(make_header(decode_header(v or "")))  # noqa: E731
            return {"from": dec(e.get("From")), "reply_to": dec(e.get("Reply-To") or e.get("From")),
                    "subject": dec(e.get("Subject")), "id": e.get("Message-ID"), "body": body[:6000]}
        finally:
            try:
                m.logout()
            except Exception:
                pass

    def do_email_reply(self, d, job, alive):
        if not self.gmail_creds()[0]:
            self.emit("connect_google")
            self.reply("Connect Gmail first (Menu > Connect Gmail and Google Calendar), then ask again.", job)
            return
        em = self.latest_email(d.get("from", ""))
        if not em:
            self.reply("I couldn't find that email.", job)
            return
        addr = re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", em["reply_to"])
        name = re.sub(r"\s*<.*?>", "", em["from"]).strip('" ') or (addr.group(0) if addr else "them")
        self.speaker.say(f"Replying to {name} about {em['subject']}.", wait=False)
        _, body = self.draft_email(name, d.get("say") or "a suitable reply to their email", original=em["body"])
        subject = em["subject"] if em["subject"].lower().startswith("re:") else "Re: " + em["subject"]

        def go():
            self.emit("jarvis", f"To: {name}\nSubject: {subject}\n\n{body}")
            if not addr or not self.confirm(f"Reply to {name} is ready. Shall I send it?"):
                self.speaker.say("Okay, not sent.", wait=False, force=True)
                return
            self.smtp_send(addr.group(0), subject, body, em["id"])
            self.speaker.say("Reply sent.", wait=False, force=True)
        self.background(go)

    # ------------------------------------------------------------- Google Calendar
    def do_gcal_add(self, d, job, alive):
        txt = d["text"]
        when = self.when_from_text(txt)
        title = re.sub(r"\b(on|at|for|from|tomorrow|today|next|this)\b.*$", "", txt, flags=re.I).strip(" ,") or txt
        if not when:
            self.reply("When is it? Say for example: add Radisson meeting to my calendar tomorrow at 11 am.", job)
            return
        end = when + dt.timedelta(hours=1)
        venue = ""
        mv = re.search(r"\bat ([A-Z][\w ]+)$", d["text"])
        if mv:
            venue = mv.group(1)
        url = ("https://calendar.google.com/calendar/render?action=TEMPLATE&text=" + quote_plus(title) +
               f"&dates={when:%Y%m%dT%H%M%S}/{end:%Y%m%dT%H%M%S}&ctz=Asia/Kolkata" +
               (("&location=" + quote_plus(venue)) if venue else ""))
        H.open_path(url)
        try:
            self.events.add({"title": title, "date": when.date().isoformat(), "venue": venue})
            self.emit("data_changed")
        except Exception:
            pass
        self.reply(f"Google Calendar is open with {title} on {when:%a %d %b} at {when.strftime('%I:%M %p').lstrip('0')}. "
                   "Click Save there. I've added it to my events too.", job)

    # ------------------------------------------------------------- away from the PC (works from anywhere with Tailscale)
    def idle_seconds(self):
        try:
            if plat.IS_WIN:
                import ctypes

                class LII(ctypes.Structure):
                    _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
                li = LII()
                li.cbSize = ctypes.sizeof(LII)
                ctypes.windll.user32.GetLastInputInfo(ctypes.byref(li))
                return (ctypes.windll.kernel32.GetTickCount() - li.dwTime) / 1000.0
            if plat.IS_MAC:
                out = run(["ioreg", "-c", "IOHIDSystem"])
                m = re.search(r'"HIDIdleTime" = (\d+)', out)
                return int(m.group(1)) / 1e9 if m else 0
        except Exception:
            pass
        return 0.0

    def keep_awake_tick(self):
        """Stop the PC from sleeping while you're away (so you can reach it). Setting: keep_awake on/off/plugged."""
        mode = self.saved.get("keep_awake", self.cfg.get("keep_awake", "plugged"))
        p = getattr(self, "power", None)
        on = mode == "on" or mode is True or (mode == "plugged" and (p is None or p[1]))
        if plat.IS_WIN:
            if on:
                import ctypes
                ctypes.windll.kernel32.SetThreadExecutionState(0x00000001)   # ES_SYSTEM_REQUIRED: reset the sleep timer
        elif plat.IS_MAC:
            cp = getattr(self, "_caff", None)
            if on and (cp is None or cp.poll() is not None):
                self._caff = subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())])
            elif not on and cp is not None and cp.poll() is None:
                cp.terminate()
                self._caff = None

    def do_remote_ctl(self, d, job, alive):
        self.setopt("remote_control", d["on"])
        self.reply("Your phone can control this screen now (PC tab > Control screen)." if d["on"] else
                   "Remote screen control off. The phone can still view, find files and use the webcam.", job)

    def do_live_watch(self, d, job, alive):
        self.reply("Open the Lalitha app on your phone, go to the PC tab and tap 'Live watch'. You'll see and hear the "
                   "room live, with nothing shown here on the PC. Note: the webcam light still turns on while it's on.", job)

    def do_keep_awake(self, d, job, alive):
        self.saved["keep_awake"] = d["mode"]
        self.save_state()
        self.keep_awake_tick()
        self.reply({"on": "I'll keep the PC awake so you can reach it from anywhere. The screen can still turn off.",
                    "off": "Okay, the PC can sleep normally.",
                    "plugged": "I'll keep the PC awake while it's plugged in."}[d["mode"]], job)

    def webcam_photo(self, burst=1):
        import cv2
        self._cam_view_until = time.time() + 30
        cam = self.start_camera()
        if not cam:
            return []
        for _ in range(40):
            if getattr(cam, "last_frame", None) is not None:
                break
            time.sleep(0.1)
        time.sleep(0.8)     # let the camera adjust to the light
        folder = Path.home() / "Pictures" / "Lalitha Security" / "Remote"
        folder.mkdir(parents=True, exist_ok=True)
        out = []
        for i in range(burst):
            fr = getattr(cam, "last_frame", None)
            if fr is None:
                break
            p = folder / f"Webcam {dt.datetime.now():%Y-%m-%d %H-%M-%S}{f' {i + 1}' if burst > 1 else ''}.jpg"
            cv2.imwrite(str(p), fr, [cv2.IMWRITE_JPEG_QUALITY, 90])
            self.grant(p, 60 * 24 * 7)
            out.append(str(p))
            if i < burst - 1:
                time.sleep(1.0)
        return out

    def do_webcam_photo(self, d, job, alive):
        paths = self.webcam_photo(d.get("burst", 1))
        if not paths:
            self.reply(self.camera_problem(), job)
            return
        self.emit("files", paths)
        if job.chat_id or d.get("send"):
            self.to_phone_inbox(paths)
        self.reply(f"Took {len(paths)} webcam photo{'s' if len(paths) > 1 else ''}. Tap Open in the chat to see "
                   f"{'it' if len(paths) == 1 else 'them'}.", job)

    def do_send_me(self, d, job, alive):
        """'send me the radisson quotation' / 'send me a screenshot' - mostly asked from the phone while away."""
        w = d["what"].lower()
        if re.search(r"\b(webcam|camera) (photo|picture|pic|snap)\b|\bphoto from the (webcam|camera)\b", w):
            return self.do_webcam_photo({"burst": 1, "send": True}, job, alive)
        paths = self.share_paths(d["what"])
        if not paths:
            self.reply(f"I couldn't find {d['what']} on the PC. Try different words, or use PC tab > Browse.", job)
            return
        for p in paths:
            self.grant(p, 60 * 24)
        self.emit("files", paths)
        links = self.to_phone_inbox(paths)
        label = Path(paths[0]).name if len(paths) == 1 else f"{len(paths)} files"
        if not job.chat_id:
            ph = getattr(self, "phone", None)
            if ph and links:
                self.push("File from your PC", f"{label} - tap to download", click=ph.url + links[0])
        self.reply(f"Here's {label}. Tap Open or Download.", job)

    def do_pc_report(self, d, job, alive):
        st = self.pc_status()
        idle = self.idle_seconds()
        bits = [f"The PC is on{' and charging' if st.get('plugged') else ''}"]
        if st.get("battery") is not None:
            bits.append(f"battery {st['battery']} percent")
        bits.append("nobody has used it for " + (f"{idle / 3600:.1f} hours" if idle > 3600 else f"{int(idle / 60)} minutes")
                    if idle > 120 else "someone is using it right now")
        if st.get("app"):
            bits.append(f"on screen: {st['app'][:60]}")
        self.reply(", ".join(bits) + ".", job)

    def do_print_file(self, d, job, alive):
        f = self.find_file(d["what"])
        if not f:
            self.reply(f"I couldn't find {d['what']}.", job)
            return
        self.print_path(f)
        self.reply(f"Printing {Path(f).name} on the default printer.", job)

    def print_path(self, path):
        if plat.IS_WIN:
            os.startfile(path, "print")
        else:
            run(["lp", path])

    # ------------------------------------------------------------- remote control from the phone
    def remote_input(self, b):
        import pyautogui
        W, Hh = pyautogui.size()
        kind = b.get("type")
        x, y = b.get("x"), b.get("y")
        px = (int(float(x) * W), int(float(y) * Hh)) if x is not None and y is not None else None
        if kind in ("click", "double", "right") and px:
            plat.click_at(*px, double=kind == "double", right=kind == "right")
        elif kind == "scroll":
            if px:
                pyautogui.moveTo(*px)
            plat.scroll("up" if b.get("dir") == "up" else "down", 5)
        elif kind == "type":
            plat.type_text(str(b.get("text", ""))[:2000])
        elif kind == "key":
            k = str(b.get("key", "")).lower()
            if k in ("enter", "esc", "backspace", "tab", "up", "down", "left", "right", "space", "delete", "home", "end",
                     "pageup", "pagedown", "f5", "win", "command"):
                plat.press(k)
        elif kind == "hotkey":
            ks = [str(k).lower() for k in b.get("keys") or []][:4]
            if ks:
                plat.hotkey(ks)
        return {"ok": True}

    def browse(self, path):
        """List a folder for the phone app (roots = your main folders and drives)."""
        home = Path.home()
        if not path:
            roots = []
            for nm in ("Desktop", "Documents", "Downloads", "Pictures", "Videos", "Music"):
                p = home / nm
                if plat.IS_WIN and not p.exists() and (home / "OneDrive" / nm).exists():
                    p = home / "OneDrive" / nm
                if p.exists():
                    roots.append({"name": nm, "path": str(p), "dir": True})
            try:
                import psutil
                for part in psutil.disk_partitions(all=False):
                    if part.fstype and "cdrom" not in part.opts:
                        roots.append({"name": part.mountpoint.rstrip("\\/") or "/", "path": part.mountpoint, "dir": True})
            except Exception:
                pass
            return {"path": "", "parent": None, "items": roots}
        p = Path(path)
        if not p.is_dir():
            raise FileNotFoundError("Folder not found")
        items = []
        for c in p.iterdir():
            try:
                if c.name.startswith((".", "$", "~$")) or c.name.lower() in ("desktop.ini", "thumbs.db", "appdata"):
                    continue
                st = c.stat()
                isdir = c.is_dir()
                it = {"name": c.name, "path": str(c), "dir": isdir, "mtime": st.st_mtime}
                if not isdir:
                    it["size"] = st.st_size
                    self.grant(c, 60)
                items.append(it)
            except OSError:
                continue
        items.sort(key=lambda i: (not i["dir"], i["name"].lower()))
        parent = str(p.parent) if p.parent != p else ""
        return {"path": str(p), "parent": parent, "items": items[:500]}

    def zip_for_phone(self, path):
        import tempfile
        p = Path(path)
        if not p.is_dir():
            raise FileNotFoundError("Folder not found")
        out = Path(tempfile.gettempdir()) / "Lalitha zips"
        out.mkdir(exist_ok=True)
        z = shutil.make_archive(str(out / p.name), "zip", str(p))
        self.grant(z, 60 * 24)
        return z

    # ------------------------------------------------------------- self-update from GitHub (free, one command)
    def update_repo_url(self):
        repo = (self.cfg.get("update_repo") or "").strip().rstrip("/")
        if not repo:
            return None, None
        if repo.startswith("http"):
            m = re.search(r"github\.com/([^/]+/[^/]+?)(?:\.git)?$", repo)
            repo = m.group(1) if m else repo
        branch = self.cfg.get("update_branch", "main")
        return repo, branch

    def do_update(self, d, job, alive):
        repo, branch = self.update_repo_url()
        if not repo:
            self.reply("No update source is set yet. Once your GitHub repo is ready, tell me 'set update repo to' and the "
                       "repo, for example 'set update repo to Bhargavramya/lalitha'. Then 'update yourself' pulls the latest.", job)
            return
        self.reply(f"Checking {repo} for updates...", job)
        self.background(self.run_update, repo, branch, d.get("force", False))

    def do_set_update_repo(self, d, job, alive):
        repo = d["repo"].strip()
        self.cfg["update_repo"] = repo
        self.save_config_value("update_repo", repo)
        self.reply(f"Update source set to {repo}. Say 'update yourself' anytime to get the latest.", job)

    def save_config_value(self, key, value):
        try:
            import jarvis_more
            cfgp = jarvis_more.APP / "config.json"
            data = json.loads(cfgp.read_text(encoding="utf-8")) if cfgp.exists() else {}
            data[key] = value
            cfgp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        except Exception as e:
            LOG("save config", e)

    KEEP_ON_UPDATE = {"data", ".venv", "models", "voices", "wake", "config.json", "__pycache__", ".git"}
    UPDATE_EXTS = (".py", ".html", ".txt", ".command", ".bat", ".ps1", ".json", ".css", ".js")

    def run_update(self, repo, branch, force=False):
        import io
        import zipfile
        import requests
        import jarvis_more
        app_dir = jarvis_more.APP
        url = f"https://codeload.github.com/{repo}/zip/refs/heads/{branch}"
        try:
            r = requests.get(url, timeout=60)
            if r.status_code == 404:
                self.speaker.say(f"I couldn't find {repo} on GitHub, or the {branch} branch. Check the repo name.", wait=False, force=True)
                self.emit("sys", f"Update: {repo} ({branch}) not found (404).")
                return
            r.raise_for_status()
        except Exception as e:
            self.speaker.say("I couldn't reach GitHub. Check the internet and try again.", wait=False, force=True)
            self.emit("sys", f"Update failed: {e}")
            return
        try:
            z = zipfile.ZipFile(io.BytesIO(r.content))
        except Exception:
            self.emit("sys", "Update: the download wasn't a valid zip.")
            return
        names = z.namelist()
        root = names[0].split("/")[0] + "/" if names else ""
        new_ver = ""
        for n in names:
            if n.endswith("jarvis.py"):
                m = re.search(r'VERSION\s*=\s*"([^"]+)"', z.read(n).decode("utf-8", "ignore"))
                if m:
                    new_ver = m.group(1)
                break
        from pathlib import Path as _P
        backup = app_dir / "_previous_version"
        changed, skipped = [], 0
        try:
            if backup.exists():
                shutil.rmtree(backup, ignore_errors=True)
            backup.mkdir(exist_ok=True)
            for n in names:
                rel = n[len(root):] if n.startswith(root) else n
                if not rel or n.endswith("/"):
                    continue
                top = rel.split("/")[0]
                if top in self.KEEP_ON_UPDATE:
                    continue
                if "/" in rel:               # only update top-level files, not nested data
                    continue
                if not rel.endswith(self.UPDATE_EXTS):
                    continue
                data = z.read(n)
                target = app_dir / rel
                if target.exists():
                    old = target.read_bytes()
                    if old == data and not force:
                        skipped += 1
                        continue
                    (backup / rel).write_bytes(old)
                target.write_bytes(data)
                changed.append(rel)
        except Exception as e:
            self.emit("sys", f"Update error while copying: {e}")
            self.speaker.say("The update hit a problem and was stopped. Nothing important was changed.", wait=False, force=True)
            return
        if not changed:
            self.speaker.say(f"You're already on the latest version{(' (' + new_ver + ')') if new_ver else ''}, Boss.", wait=False, force=True)
            self.emit("sys", "Update: already up to date.")
            return
        self.save_config_value("update_last", dt.datetime.now().isoformat(timespec="seconds"))
        if "requirements.txt" in changed:
            self.emit("sys", "Update: installing any new parts...")
            self.pip_install_requirements()
        msg = f"Update downloaded{(' to version ' + new_ver) if new_ver else ''}: {len(changed)} file" \
              f"{'s' if len(changed) != 1 else ''} changed. Restarting to use it."
        self.emit("jarvis", msg + "\nChanged: " + ", ".join(changed[:12]) + ("..." if len(changed) > 12 else ""))
        self.speaker.say(f"Update ready{(', version ' + new_ver) if new_ver else ''}. Restarting now.", wait=True, force=True)
        self.restart_app()

    def pip_install_requirements(self):
        import jarvis_more
        venv_py = jarvis_more.APP / (".venv/Scripts/python.exe" if plat.IS_WIN else ".venv/bin/python")
        py = str(venv_py) if venv_py.exists() else sys_executable()
        try:
            subprocess.run([py, "-m", "pip", "install", "-r", str(jarvis_more.APP / "requirements.txt")],
                           timeout=600, capture_output=True,
                           creationflags=0x08000000 if plat.IS_WIN else 0)
        except Exception as e:
            LOG("pip update", e)

    def restart_app(self):
        import jarvis_more
        app_dir = jarvis_more.APP
        venv_py = app_dir / (".venv/Scripts/pythonw.exe" if plat.IS_WIN else ".venv/bin/python")
        py = str(venv_py) if venv_py.exists() else sys_executable()
        script = str(app_dir / "jarvis.py")
        try:
            if plat.IS_WIN:
                subprocess.Popen([py, script], cwd=str(app_dir), creationflags=0x00000008)
            else:
                subprocess.Popen(["/bin/bash", "-c", f'sleep 1; cd "{app_dir}" && "{py}" "{script}" &'],
                                 start_new_session=True)
        except Exception as e:
            LOG("restart", e)
            self.emit("sys", "Please quit and reopen Lalitha to finish the update.")
            return
        self.quitting = True
        threading.Timer(1.5, lambda: os._exit(0)).start()

    def do_update_undo(self, d, job, alive):
        import jarvis_more
        backup = jarvis_more.APP / "_previous_version"
        if not backup.exists() or not any(backup.iterdir()):
            self.reply("There's no previous version to go back to.", job)
            return
        n = 0
        for f in backup.iterdir():
            if f.is_file():
                shutil.copy2(f, jarvis_more.APP / f.name)
                n += 1
        self.reply(f"Rolled back {n} file{'s' if n != 1 else ''} to the previous version. Restarting.", job)
        self.speaker.wait()
        self.restart_app()
