"""
JARVIS-style powers for Lalitha (Windows + Mac):
conversation mode, proactive alerts, protocols, voice ID, full voice control of the computer,
dictation anywhere, smart home (Tuya/Smart Life + Alexa relay), phone notifications,
face recognition greeting / auto-lock, full-screen HUD, hand gestures, screen watcher.
Each power is optional; anything not installed just explains how to turn it on.
"""
import datetime as dt
import difflib
import json
import re
import threading
import time
from pathlib import Path

import numpy as np

import features
import plat

LOG = print
DATA = None


def setup(log, data_dir):
    global LOG, DATA
    LOG, DATA = log, Path(data_dir)


def jload(name, default):
    try:
        return json.loads((DATA / name).read_text(encoding="utf-8"))
    except Exception:
        return default


def jsave(name, obj):
    p = DATA / name
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


# =================================================================== command recognition
KEY_WORDS = "|".join(sorted(map(re.escape, plat.KEY_NAMES), key=len, reverse=True))
SHORTCUT_WORDS = "|".join(sorted(map(re.escape, plat.SHORTCUTS), key=len, reverse=True))


def classify_plus(t, raw):
    """Return (intent, data) for JARVIS-style commands, or None. t = normalized lowercase text."""
    # dictation
    if re.search(r"\b(start|begin|turn on) (dictation|typing mode|voice typing)\b|^dictate\b|^take dictation\b", t):
        return "dictation", {"on": True}
    if re.search(r"\b(stop|end|turn off) (dictation|typing mode|voice typing)\b", t):
        return "dictation", {"on": False}
    # HUD
    if re.search(r"\b(hud|heads up display)( mode)?\b|\bfull ?screen (mode|display|dashboard)\b|\bshow (the )?dashboard\b", t):
        return "hud", {"on": not re.search(r"\b(close|exit|hide|stop)\b", t)}
    # protocols
    m = re.match(r"^(?:create|make|new|save|add) (?:a )?protocol (?:called |named )?([\w ]+?)[:,]\s*(.+)$", t)
    if m:
        return "protocol_create", {"name": m.group(1).strip(), "steps": raw.split(":", 1)[-1] if ":" in raw else m.group(2)}
    m = re.match(r"^(?:delete|remove) (?:the )?([\w ]+?) protocol$", t) or re.match(r"^(?:delete|remove) protocol ([\w ]+)$", t)
    if m:
        return "protocol_delete", {"name": m.group(1).strip()}
    if re.search(r"\b(list|show|what are) (my |the )?protocols\b", t):
        return "protocol_list", {}
    m = re.search(r"\b(?:activate|start|run|initiate|engage|execute|begin) (?:the )?([\w ]+?) protocol\b", t) or \
        re.search(r"\bprotocol ([\w ]+?) (?:activate|engage|go)\b", t)
    if m:
        return "protocol_run", {"name": m.group(1).strip()}
    # voice ID / face / gestures / conversation mode / watcher toggles
    if re.search(r"\b(learn|remember|register|train on|save) my voice\b|\bvoice id setup\b", t):
        return "voice_enroll", {}
    if re.search(r"\bvoice id (on|off)\b|\b(only listen to me|listen to everyone)\b", t):
        return "voice_id", {"on": bool(re.search(r"\b(on|only listen to me)\b", t))}
    if re.search(r"\b(learn|remember|register|save|scan) my face\b|\bface id setup\b", t):
        return "face_enroll", {}
    if re.search(r"\b(face recognition|face id|camera watch)( mode)? (on|off)\b|\b(start|stop) (face recognition|watching me)\b", t):
        return "face_mode", {"on": bool(re.search(r"\b(on|start)\b", t))}
    if re.search(r"\block (the pc |the mac |the computer )?when i (leave|walk away)\b", t):
        return "face_lock", {"on": not re.search(r"\b(don't|do not|stop)\b", t)}
    if re.search(r"\b(gestures?|gesture control|hand control)( mode)? (on|off)\b|\b(start|stop|enable|disable) (hand )?gestures?\b", t):
        return "gestures", {"on": bool(re.search(r"\b(on|start|enable)\b", t))}
    if re.search(r"\bconversation mode (on|off)\b|\b(keep listening|stop keep listening)\b", t):
        return "conv_mode", {"on": bool(re.search(r"\b(on|keep listening)\b", t)) and "stop" not in t}
    if re.search(r"\b(proactive|alerts?) (mode )?(on|off)\b|\b(quiet|silent) mode (on|off)\b", t):
        m = re.search(r"\b(on|off)\b", t)
        on = m.group(1) == "on"
        if "quiet" in t or "silent" in t:
            return "quiet_mode", {"on": on}
        return "alerts_mode", {"on": on}
    # screen watcher
    if re.search(r"\bstop watching\b|\bcancel (the )?(screen )?watch", t):
        return "watch_stop", {}
    m = re.search(r"\b(?:tell me|let me know|alert me|notify me) when ['\"]?(.+?)['\"]? (?:appears|shows up|comes up|is on (?:the )?screen)\b", t) \
        or re.search(r"\bwatch (?:the )?screen for ['\"]?(.+?)['\"]?$", t)
    if m:
        return "watch_text", {"text": m.group(1)}
    if re.search(r"\bwatch (this|an|the) (area|part|region|box)\b|\btell me when (this|it|that) changes\b|"
                 r"\btell me when (the )?download (is )?(finished|finishes|done|complete)\b", t):
        return "watch_area", {}
    # Alexa relay and smart home
    m = re.match(r"^(?:tell|ask) alexa(?: to)?[:,]?\s+(.+)$", t)
    if m:
        return "alexa", {"text": m.group(1)}
    m = re.match(r"^(?:please )?(?:turn|switch|put) (on|off) (?:the |my )?(.+)$", t) or \
        re.match(r"^(?:please )?(?:turn|switch|put) (?:the |my )?(.+?) (on|off)$", t)
    if m:
        a, b = m.group(1), m.group(2)
        state, dev = (a, b) if a in ("on", "off") else (b, a)
        if not re.search(r"\b(pc|computer|laptop|mac|wifi|wi fi|bluetooth|volume|mic|microphone|voice|"
                         r"telugu|online|offline|alerts?|gestures?|dictation|face|camera|conversation)\b", dev):
            return "smart", {"device": dev.strip(), "on": state == "on", "raw": raw}
    m = re.match(r"^(?:set |make )?(?:the )?(.+?) (?:brightness )?(?:to )?(\d{1,3}) ?(?:percent|%)$", t)
    if m and re.search(r"\b(light|lights|bulb|lamp|led|strip)\b", m.group(1)):
        return "smart", {"device": m.group(1), "brightness": int(m.group(2)), "raw": raw}
    if re.search(r"^(?:all )?lights (on|off)$|^(?:turn|switch) (on|off) all (the )?lights$", t):
        return "smart", {"device": "all lights", "on": " on" in f" {t} " and "off" not in t, "raw": raw}
    # computer control
    m = re.match(r"^(?:please )?(?:scroll|go) to the (top|bottom)(?: of the page)?$", t)
    if m:
        if m.group(1) == "top":
            return "keys", {"keys": [plat.MOD, "up"] if plat.IS_MAC else ["ctrl", "home"]}
        return "keys", {"keys": [plat.MOD, "down"] if plat.IS_MAC else ["ctrl", "end"]}
    m = re.match(r"^(?:please )?scroll (up|down|left|right)(?: (a lot|a little|more|to the (?:top|bottom)))?$", t)
    if m:
        amt = {"a lot": 15, "a little": 2, "more": 8}.get(m.group(2) or "", 5)
        if m.group(2) and "top" in m.group(2):
            return "keys", {"keys": [plat.MOD, "up"] if plat.IS_MAC else ["ctrl", "home"]}
        if m.group(2) and "bottom" in m.group(2):
            return "keys", {"keys": [plat.MOD, "down"] if plat.IS_MAC else ["ctrl", "end"]}
        return "scroll", {"dir": m.group(1), "amount": amt}
    if re.fullmatch(r"page (up|down)", t):
        return "press", {"key": "pageup" if "up" in t else "pagedown", "times": 1}
    m = re.match(rf"^(?:press|hit|tap) ({KEY_WORDS})(?: (\d+) times?)?$", t)
    if m:
        return "press", {"key": plat.KEY_NAMES[m.group(1)], "times": int(m.group(2) or 1)}
    m = re.match(rf"^(?:press |do |hit )?({SHORTCUT_WORDS})(?: (?:it|this|that|the window|the tab|the page))?$", t)
    if m and not (m.group(1) in ("copy",) and re.search(r"copy (that|it|this)", t)):
        return "keys", {"keys": plat.SHORTCUTS[m.group(1)], "label": m.group(1)}
    m = re.match(r"^(?:please )?type[:,]?\s+(.+)$", raw.strip(), flags=re.I)
    if m and not re.match(r"^type (of|mode)\b", t):
        return "type", {"text": m.group(1)}
    m = re.match(r"^(double click|right click|click|tap|press)(?: on)? (?:the )?['\"]?(.+?)['\"]?(?: button| link| tab)?$", t)
    if m and m.group(2) not in plat.KEY_NAMES and len(m.group(2)) <= 40:
        return "click", {"text": m.group(2), "how": m.group(1)}
    m = re.match(r"^(?:switch|go|change) to (?:the )?(.+?)(?: app| window)?$", t)
    if m and not re.search(r"\b(english|telugu|online|offline|chat|tab)\b", m.group(1)):
        return "switch_app", {"name": m.group(1)}
    return None


# =================================================================== the powers (mixed into Jarvis)
class Powers:
    # ------------------------------------------------------------- startup
    def plus_init(self):
        self.protocols = jload("protocols.json", {
            "work": ["open chrome", "morning briefing", "set volume to 40"],
            "focus": ["set volume to 15", "alerts off"],
            "party": ["set volume to 80", "play some music", "lights on"],
            "good night": ["lights off", "set volume to 20", "what are my reminders"],
        })
        self.watchers = []
        self.dictating = False
        self.hud_on = False
        self.camera = None
        self.alert_seen = set(self.saved.get("alerts_seen", [])[-300:])
        threading.Thread(target=self.alerts_loop, daemon=True, name="alerts").start()
        if self.opt("face_mode", False) or self.opt("gestures", False):
            self.start_camera()

    def opt(self, key, default):
        v = self.saved.get(key)
        return self.cfg.get(key, default) if v is None else v

    def setopt(self, key, value):
        self.saved[key] = value
        self.save_state()

    def quiet_now(self):
        if self.opt("quiet_mode", False):
            return True
        h = dt.datetime.now().hour
        qs, qe = self.cfg.get("quiet_hours", [22, 7])
        return h >= qs or h < qe

    def announce(self, text, key=None, urgent=False):
        """Proactive message: speak (unless quiet hours) + show in chat/phone."""
        if key and key in self.alert_seen:
            return
        if key:
            self.alert_seen.add(key)
            self.saved["alerts_seen"] = list(self.alert_seen)[-300:]
            self.save_state()
        log_text = text
        self.notify(log_text, f"{self.name} alert")
        if hasattr(self, "log_alert"):
            self.log_alert(text)
        if urgent or not self.quiet_now():
            plat.beep("reminder")
            time.sleep(0.6)
            self.speaker.say(text, wait=False)

    # ------------------------------------------------------------- conversation mode
    def after_voice_job(self, job):
        if job.audio is not None and self.opt("conversation_mode", True) and self.listener and \
                not self.paused and not self.dictating and job.id == self.job_id:
            self.listener.request(followup=True)

    def do_conv_mode(self, d, job, alive):
        self.setopt("conversation_mode", d["on"])
        self.reply("Conversation mode on. After I answer, I'll keep listening for a few seconds." if d["on"]
                   else "Conversation mode off. Say the wake word each time.", job)

    # ------------------------------------------------------------- proactive alerts
    def do_alerts_mode(self, d, job, alive):
        self.setopt("alerts", d["on"])
        self.reply("Proactive alerts on." if d["on"] else "Proactive alerts off.", job)

    def do_quiet_mode(self, d, job, alive):
        self.setopt("quiet_mode", d["on"])
        self.reply("Quiet mode on. I'll show alerts but not speak them." if d["on"] else "Quiet mode off.", job)

    def alerts_loop(self):
        time.sleep(90)
        last_mail = 0
        while True:
            try:
                if self.opt("alerts", True):
                    now = dt.datetime.now()
                    name = self.cfg.get("your_name", "")
                    # tomorrow's events, announced in the evening
                    if now.hour >= int(self.cfg.get("evening_alert_hour", 19)):
                        evs = [e for e in self.events.all_upcoming(self.customers, days=1) if e["days"] == 1]
                        if evs:
                            k = "tomorrow:" + now.date().isoformat()
                            self.announce(f"{name}, tomorrow you have " + "; ".join(
                                e["title"] + (f" at {e['venue']}" if e.get("venue") else "") for e in evs[:4]) +
                                ". Shall I make the packing list ready?", k)
                    # google calendar: meeting in 15 minutes
                    if features.secret_get("calendar_ics_url") and now.minute % 5 == 0 and features.internet_ok(1.5):
                        try:
                            for label, title in features.calendar_events(features.secret_get("calendar_ics_url"),
                                                                         now.date()):
                                try:
                                    tt = dt.datetime.combine(now.date(), dt.datetime.strptime(label, "%I:%M %p").time())
                                except ValueError:
                                    continue
                                mins = (tt - now).total_seconds() / 60
                                if 0 < mins <= 15:
                                    self.announce(f"{name}, {title} starts in {int(mins)} minutes.",
                                                  f"cal:{now.date()}:{label}:{title}")
                        except Exception as e:
                            LOG("alert calendar", e)
                    # important new emails (from customers or about bookings)
                    if time.time() - last_mail > 900 and features.secret_get("gmail_app_password") and \
                            features.internet_ok(1.5):
                        last_mail = time.time()
                        try:
                            n, mails = features.gmail_unread(features.secret_get("gmail_address"),
                                                             features.secret_get("gmail_app_password"), 10)
                            names = [c["name"].lower() for c in self.customers.active() if len(c.get("name", "")) > 3]
                            for frm, sub in mails:
                                low = (frm + " " + sub).lower()
                                if any(nm in low for nm in names) or re.search(
                                        r"\b(booking|enquiry|inquiry|quotation|quote|order|payment|advance|radisson|wedding|haldi)\b", low):
                                    self.announce(f"New email from {frm}: {sub}", f"mail:{frm}:{sub}")
                        except Exception as e:
                            LOG("alert mail", e)
                    # leads with no follow-up for 2 days
                    for c in self.customers.active():
                        try:
                            age = (now - dt.datetime.fromisoformat(c.get("created", ""))).days
                        except ValueError:
                            continue
                        if age == 2 and c.get("status") == "lead" and 10 <= now.hour <= 19:
                            self.announce(f"{name}, it's been two days since {c['name']} enquired"
                                          + (f" about {c['event']}" if c.get("event") else "") +
                                          ". Maybe call or WhatsApp them today.", f"lead2:{c['id']}")
            except Exception as e:
                LOG("alerts loop", e)
            time.sleep(60)

    # ------------------------------------------------------------- protocols
    def find_protocol(self, name):
        name = name.lower().strip()
        if name in self.protocols:
            return name
        m = difflib.get_close_matches(name, list(self.protocols), 1, 0.6)
        return m[0] if m else None

    def do_protocol_run(self, d, job, alive):
        key = self.find_protocol(d["name"])
        if not key:
            self.reply(f"There's no {d['name']} protocol. Say: create protocol {d['name']}: open chrome, "
                       "morning briefing.", job)
            return
        self.speaker.say(f"{key.title()} protocol activated.", wait=True)
        self.emit("sys", f"{key.upper()} PROTOCOL: " + " > ".join(self.protocols[key]))
        for step in self.protocols[key]:
            if not alive():
                return
            try:
                self.handle(step, job)
                self.speaker.wait()
            except Exception as e:
                LOG("protocol step failed", step, e)
            time.sleep(0.4)
        if key == "wake up":
            a = self.addr() if hasattr(self, "addr") else ""
            self.speaker.say(f"Good morning{', ' + a if a else ''}. All systems ready.", wait=False)

    def do_protocol_create(self, d, job, alive):
        steps = [x.strip(" .") for x in re.split(r",|;|\bthen\b|\band then\b", d["steps"]) if x.strip(" .")]
        if not steps:
            self.reply("Tell me the steps, separated by commas.", job)
            return
        name = d["name"].lower().strip()
        self.protocols[name] = steps
        jsave("protocols.json", self.protocols)
        self.reply(f"{name.title()} protocol saved with {len(steps)} steps. Say: activate {name} protocol.", job)

    def do_protocol_delete(self, d, job, alive):
        key = self.find_protocol(d["name"])
        if not key:
            self.reply(f"There's no {d['name']} protocol.", job)
            return
        self.saved.setdefault("deleted_protocols", {})[key] = self.protocols.pop(key)
        self.save_state()
        jsave("protocols.json", self.protocols)
        self.reply(f"{key.title()} protocol deleted. It's kept in my backup if you need it back.", job)

    def do_protocol_list(self, d, job, alive):
        if not self.protocols:
            self.reply("No protocols yet.", job)
            return
        self.reply("Your protocols: " + "; ".join(f"{k.title()}: {', '.join(v)}" for k, v in self.protocols.items())
                   + ".", job)

    # ------------------------------------------------------------- computer control
    def _focus_back(self):
        """Hide the widget so keys/clicks go to the app you were using."""
        if self.ui and self.ui.panel_visible:
            ev = threading.Event()
            self.emit("hide_capture", ev)
            ev.wait(1.5)
            time.sleep(0.25)
            return True
        return False

    def _restore(self, hidden):
        if hidden:
            self.emit("restore")

    def _need_pg(self, job):
        try:
            import pyautogui  # noqa: F401
            return True
        except Exception:
            self.reply("Computer control needs one more part. Please run the installer again.", job)
            return False

    def do_scroll(self, d, job, alive):
        if not self._need_pg(job):
            return
        h = self._focus_back()
        plat.scroll(d["dir"], d["amount"])
        self._restore(h)

    def do_press(self, d, job, alive):
        if not self._need_pg(job):
            return
        h = self._focus_back()
        plat.press(d["key"], d.get("times", 1))
        self._restore(h)

    def do_keys(self, d, job, alive):
        if not self._need_pg(job):
            return
        h = self._focus_back()
        plat.hotkey(d["keys"])
        self._restore(h)

    def do_type(self, d, job, alive):
        if not self._need_pg(job):
            return
        h = self._focus_back()
        plat.type_text(d["text"])
        self._restore(h)

    def do_switch_app(self, d, job, alive):
        name = plat.switch_to_app(d["name"])
        if name:
            self.reply(f"Switched to {name}.", job)
        else:
            found = self.finder.find(d["name"])
            if found:
                open_target = found[2]
                plat.open_path(open_target)
                self.reply(f"Opening {found[1]}.", job)
            else:
                self.reply(f"I can't find {d['name']} open.", job)

    def do_click(self, d, job, alive):
        if not self._need_pg(job):
            return
        img = self.grab_screen()
        hit = plat.find_text_on_screen(d["text"], img)
        if not hit:
            self.reply(f"I can't see '{d['text']}' on the screen.", job)
            return
        text, (x, y, w, h) = hit
        sc = plat.screen_scale()
        cx, cy = (x + w / 2) / sc, (y + h / 2) / sc
        plat.click_at(cx, cy, double=d["how"] == "double click", right=d["how"] == "right click")

    # ------------------------------------------------------------- dictation
    def do_dictation(self, d, job, alive):
        if d["on"]:
            if not self._need_pg(job):
                return
            if not self.listener:
                self.reply("The microphone isn't ready yet.", job)
                return
            self.reply("Dictation on. Click where you want the text. Say 'new line' for Enter, "
                       "and 'stop dictation' when done.", job)
            self.speaker.wait()
            time.sleep(0.3)
            self._focus_back()
            self.dictating = True
            self.listener.start_dictation()
        else:
            self.dictating = False
            if self.listener:
                self.listener.stop_dictation()
            self.reply("Dictation off.", job)

    def dictation_chunk(self, text):
        t = text.strip()
        if not t:
            return
        low = re.sub(r"[^\w\s]", "", t.lower()).strip()
        if re.search(r"\b(stop|end) dictation\b", low):
            self.dictating = False
            self.listener.stop_dictation()
            self.speaker.say("Dictation off.", wait=False)
            self.emit("restore")
            return
        parts = re.split(r"\b(new line|next line|new paragraph)\b", t, flags=re.I)
        for p in parts:
            pl = p.lower().strip()
            if pl in ("new line", "next line"):
                plat.press("enter")
            elif pl == "new paragraph":
                plat.press("enter", 2)
            elif p.strip():
                plat.type_text(p.strip() + " ")

    # ------------------------------------------------------------- smart home (Tuya / Smart Life) + Alexa relay
    def tuya_devices(self):
        devs = jload("tuya_devices.json", [])
        if not devs:
            app_dir = DATA.parent
            devs = jload_path(app_dir / "devices.json", [])
        return devs

    def do_smart(self, d, job, alive):
        devs = self.tuya_devices()
        target = d["device"].lower().replace("the ", "").strip()
        chosen = []
        if devs:
            names = {x.get("name", "").lower(): x for x in devs if x.get("name")}
            if target in ("all lights", "lights", "all the lights"):
                chosen = [x for n, x in names.items() if re.search(r"light|bulb|lamp|led", n)]
            else:
                k = next((n for n in names if target in n or n in target), None) or \
                    (difflib.get_close_matches(target, list(names), 1, 0.6) or [None])[0]
                if k:
                    chosen = [names[k]]
        if chosen:
            ok = 0
            for dev in chosen:
                try:
                    tuya_set(dev, d.get("on"), d.get("brightness"))
                    ok += 1
                except Exception as e:
                    LOG("tuya", dev.get("name"), e)
            if ok:
                what = "set" if d.get("brightness") is not None else ("on" if d.get("on") else "off")
                self.reply(f"{', '.join(x['name'] for x in chosen[:3])} {what}.", job)
                return
            self.reply("I couldn't reach that device. Is it on the same Wi-Fi?", job)
            return
        if self.opt("alexa_relay", True):
            return self.do_alexa({"text": d["raw"]}, job, alive)
        self.reply(f"I don't know a device called {d['device']}. See SMART_HOME_SETUP.txt.", job)

    def do_alexa(self, d, job, alive):
        """Speak the command out loud so a nearby Echo hears it (works with any Alexa device)."""
        cmd = re.sub(r"^\W*((hey|ok|okay)\s+)?(jarvis|lalitha)\W*", "", d["text"], flags=re.I).strip()
        cmd = re.sub(r"^(please )", "", cmd, flags=re.I)
        self.alexa_say(cmd)
        self.emit("sys", f"Told Alexa: {cmd}")

    def alexa_say(self, cmd):
        """Say the wake word, pause for the Echo to light up, then the command - slowly and clearly."""
        if not hasattr(self, "_alexa_lock"):
            self._alexa_lock = threading.Lock()
        with self._alexa_lock:
            sp = self.speaker
            sp.wait()
            self.last_alexa = cmd
            old = (sp.cfg.get("voice_effect"), sp.cfg.get("voice_speed"))
            sp.cfg["voice_effect"], sp.cfg["voice_speed"] = "clean", float(self.cfg.get("alexa_relay_speed", 0.92))
            was_dict = self.dictating
            try:
                if self.listener:
                    self.listener.mute_until = time.time() + 12   # don't listen to the Echo's reply
                sp.say(self.cfg.get("alexa_wake_word", "Alexa") + ".", wait=True, force=True)
                time.sleep(float(self.cfg.get("alexa_wake_pause", 1.2)))   # let the Echo wake up
                sp.say(cmd, wait=True, force=True)
            finally:
                sp.cfg["voice_effect"], sp.cfg["voice_speed"] = old
                self.dictating = was_dict

    # ------------------------------------------------------------- phone notifications (from iPhone Shortcuts)
    def phone_notification(self, app_name, sender, text):
        app_name = (app_name or "Message").strip()[:20]
        sender = (sender or "").strip()[:40]
        text = (text or "").strip()
        msg = f"{app_name} from {sender}: {text[:200]}" if sender else f"{app_name}: {text[:200]}"
        self.emit("sys", "PHONE  " + msg)
        if self.opt("read_notifications", True) and not self.quiet_now():
            plat.beep("wake")
            self.speaker.say(msg if len(text) < 160 else f"{app_name} from {sender}. It's a long message; "
                             "it's on the screen.", wait=False)

    # ------------------------------------------------------------- voice ID
    def voice_encoder(self):
        if getattr(self, "_venc", None) is None:
            from resemblyzer import VoiceEncoder
            self._venc = VoiceEncoder(verbose=False)
        return self._venc

    def voice_embed(self, audio):
        from resemblyzer import preprocess_wav
        wav = preprocess_wav(audio.astype(np.float32) / 32768.0, source_sr=16000)
        return self.voice_encoder().embed_utterance(wav)

    def do_voice_enroll(self, d, job, alive):
        try:
            self.voice_encoder()
        except Exception:
            self.reply("Voice ID needs an extra part (about 400 MB). Run the installer and choose voice ID.", job)
            return
        if not self.listener:
            self.reply("The microphone isn't ready yet.", job)
            return
        self.reply("After the beep, please talk normally for about 15 seconds. For example, tell me about "
                   "your day or read something aloud.", job)
        self.speaker.wait()
        audio = self.listener.record_raw(15)
        try:
            emb = self.voice_embed(audio)
        except Exception as e:
            LOG("voice enroll", e)
            self.reply("I couldn't hear enough. Please try again in a quiet room.", job)
            return
        np.save(DATA / "voice_id.npy", emb)
        self.setopt("voice_id", True)
        self.reply("Done. I'll now respond only to your voice. Say 'voice ID off' to let everyone use me.", job)

    def do_voice_id(self, d, job, alive):
        if d["on"] and not (DATA / "voice_id.npy").exists():
            return self.do_voice_enroll(d, job, alive)
        self.setopt("voice_id", d["on"])
        self.reply("Voice ID on." if d["on"] else "Voice ID off. I'll respond to anyone.", job)

    def voice_ok(self, audio):
        """True if this audio is the owner's voice (or voice ID is off)."""
        if not self.opt("voice_id", False):
            return True
        p = DATA / "voice_id.npy"
        if not p.exists():
            return True
        try:
            ref = np.load(p)
            emb = self.voice_embed(audio)
            sim = float(np.dot(ref, emb) / (np.linalg.norm(ref) * np.linalg.norm(emb) + 1e-9))
            LOG(f"voice ID similarity {sim:.2f}")
            return sim >= float(self.cfg.get("voice_id_threshold", 0.72))
        except Exception as e:
            LOG("voice id check", e)
            return True

    # ------------------------------------------------------------- camera: face + gestures
    def start_camera(self):
        if self.camera is None:
            try:
                self.camera = Camera(self)
                self.camera.start()
                self.camera_error = ""
            except Exception as e:
                LOG("camera", repr(e))
                self.camera = None
                self.camera_error = str(e)
        return self.camera

    def camera_problem(self):
        e = getattr(self, "camera_error", "") or ""
        if e == "busy":
            return ("I can't open the webcam. Another app is probably using it - close the Windows Camera app, WhatsApp "
                    "or video calls, then try again. Also check Settings > Privacy > Camera > Let desktop apps access your camera.")
        if "cv2" in e or "No module" in e:
            return "The camera part isn't installed. Run install.bat again."
        if e:
            return f"I can't use the camera ({e[:80]}). Check that it's connected and allowed."
        return "I can't use the camera. Check that it's connected and allowed."

    def do_face_enroll(self, d, job, alive):
        cam = self.start_camera()
        if not cam:
            self.reply(self.camera_problem(), job)
            return
        self.reply("Look at the camera for a few seconds, with good light on your face.", job)
        self.speaker.wait()
        ok = cam.enroll(seconds=6)
        if ok:
            self.setopt("face_mode", True)
            self.reply("Got it. I'll greet you when you sit down. Say 'lock when I leave' to auto-lock.", job)
        else:
            self.reply("I couldn't see your face clearly. Please try again facing the camera.", job)

    def do_face_mode(self, d, job, alive):
        self.setopt("face_mode", d["on"])
        if d["on"]:
            if not (DATA / "face_id.npy").exists():
                return self.do_face_enroll(d, job, alive)
            self.start_camera()
            self.reply("Face recognition on. The camera light will stay on.", job)
        else:
            if self.camera and not self.opt("gestures", False):
                self.camera.stop()
                self.camera = None
            self.reply("Face recognition off.", job)

    def do_face_lock(self, d, job, alive):
        self.setopt("face_lock", d["on"])
        mins = self.cfg.get("away_lock_minutes", 2)
        self.reply(f"Okay, I'll lock the computer {mins} minutes after you leave." if d["on"]
                   else "Okay, I won't lock when you leave.", job)
        if d["on"] and not self.opt("face_mode", False):
            self.do_face_mode({"on": True}, job, alive)

    def do_gestures(self, d, job, alive):
        self.setopt("gestures", d["on"])
        if d["on"]:
            cam = self.start_camera()
            if not cam or not cam.hands_ok():
                self.reply("Gestures need one more part. Please run the installer again.", job)
                return
            self.reply("Gestures on. Open palm: play or pause. Swipe left or right: previous or next. "
                       "Fist: mute. Thumbs up: yes.", job)
        else:
            if self.camera and not self.opt("face_mode", False):
                self.camera.stop()
                self.camera = None
            self.reply("Gestures off.", job)

    def on_presence(self, event):
        name = self.cfg.get("your_name", "")
        if event == "arrived_long":
            now = dt.datetime.now()
            greet = "Good morning" if now.hour < 12 else ("Good afternoon" if now.hour < 17 else "Good evening")
            self.speaker.say(f"{greet}, {name}. Welcome back.", wait=False)
            if now.hour < 12 and self.saved.get("briefing_date") != now.date().isoformat():
                self.saved["briefing_date"] = now.date().isoformat()
                self.save_state()
                self.submit(text="morning briefing")
        elif event == "away_lock" and self.opt("face_lock", False):
            LOG("Owner away: locking")
            plat.lock_screen()

    def on_gesture(self, g):
        LOG("gesture", g)
        self.emit("sys", f"Gesture: {g}")
        if g == "palm":
            plat.media("play_pause")
        elif g == "swipe_right":
            plat.media("next")
        elif g == "swipe_left":
            plat.media("prev")
        elif g == "fist":
            plat.media("mute")
        elif g == "thumbs_up":
            self.speaker.say("Okay.", wait=False)

    # ------------------------------------------------------------- HUD
    def do_hud(self, d, job, alive):
        self.emit("hud", d["on"])
        if d["on"]:
            self.speaker.say("HUD online.", wait=False)

    # ------------------------------------------------------------- screen watcher
    def do_watch_stop(self, d, job, alive):
        n = len(self.watchers)
        for w in self.watchers:
            w["stop"] = True
        self.watchers = []
        self.reply(f"Stopped {n} watch{'es' if n != 1 else ''}." if n else "I wasn't watching anything.", job)

    def do_watch_text(self, d, job, alive):
        w = {"stop": False, "kind": "text", "text": d["text"]}
        self.watchers.append(w)
        threading.Thread(target=self._watch_text, args=(w,), daemon=True).start()
        self.reply(f"Okay, I'll tell you when '{d['text']}' appears on the screen.", job)

    def _watch_text(self, w):
        end = time.time() + 3 * 3600
        while not w["stop"] and time.time() < end:
            try:
                import mss
                from PIL import Image
                with mss.mss() as s:
                    shot = s.grab(s.monitors[1])
                    img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
                if plat.find_text_on_screen(w["text"], img):
                    self.announce(f"{self.cfg.get('your_name', '')}, '{w['text']}' is now on the screen.", urgent=True)
                    break
            except Exception as e:
                LOG("watch text", e)
            time.sleep(5)
        if w in self.watchers:
            self.watchers.remove(w)

    def do_watch_area(self, d, job, alive):
        ev = threading.Event()
        box = {}
        self.emit("select_area", (ev, box))
        self.speaker.say("Drag a box around the part of the screen to watch.", wait=False)
        ev.wait(60)
        if not box.get("rect"):
            self.reply("Cancelled.", job)
            return
        w = {"stop": False, "kind": "area", "rect": box["rect"]}
        self.watchers.append(w)
        threading.Thread(target=self._watch_area, args=(w,), daemon=True).start()
        self.reply("Watching that area. I'll tell you when it changes.", job)

    def _watch_area(self, w):
        import mss
        x, y, ww, hh = w["rect"]
        base = None
        end = time.time() + 3 * 3600
        while not w["stop"] and time.time() < end:
            try:
                with mss.mss() as s:
                    shot = s.grab({"left": int(x), "top": int(y), "width": max(4, int(ww)), "height": max(4, int(hh))})
                    a = np.asarray(shot, dtype=np.float32)[:, :, :3]
                a = a[::2, ::2].mean(axis=2)
                if base is None:
                    base = a
                else:
                    diff = float(np.mean(np.abs(a - base)) / 255.0)
                    if diff > float(self.cfg.get("watch_sensitivity", 0.04)):
                        self.announce(f"{self.cfg.get('your_name', '')}, the area you asked me to watch has changed.",
                                      urgent=True)
                        break
            except Exception as e:
                LOG("watch area", e)
            time.sleep(3)
        if w in self.watchers:
            self.watchers.remove(w)


def jload_path(p, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return default


# =================================================================== Tuya control
_cloud = None


def tuya_set(dev, on=None, brightness=None):
    import tinytuya
    global _cloud
    ip = dev.get("ip") or ""
    key = dev.get("key") or dev.get("local_key") or ""
    ver = float(dev.get("version") or 3.3)
    is_bulb = bool(re.search(r"light|bulb|lamp|led", (dev.get("name", "") + dev.get("category", "")).lower())) or \
        dev.get("category") in ("dj", "dd", "xdd", "fwd", "dc")
    if ip and key:
        d = (tinytuya.BulbDevice if is_bulb else tinytuya.OutletDevice)(dev["id"], ip, key, version=ver)
        d.set_socketTimeout(3)
        if brightness is not None and is_bulb:
            d.turn_on()
            r = d.set_brightness_percentage(max(1, min(100, brightness)))
        elif on is not None:
            r = d.turn_on() if on else d.turn_off()
        else:
            return
        if not (isinstance(r, dict) and r.get("Error")):
            return
    # cloud fallback (needs tinytuya.json from the setup wizard)
    if _cloud is None:
        cfgp = DATA.parent / "tinytuya.json"
        c = json.loads(cfgp.read_text(encoding="utf-8"))
        _cloud = tinytuya.Cloud(apiRegion=c.get("apiRegion", "in"), apiKey=c["apiKey"], apiSecret=c["apiSecret"])
    if brightness is not None:
        cmds = [{"code": "switch_led", "value": True}, {"code": "bright_value_v2", "value": int(brightness * 10)}]
    else:
        code = "switch_led" if is_bulb else "switch_1"
        cmds = [{"code": code, "value": bool(on)}]
    r = _cloud.sendcommand(dev["id"], {"commands": cmds})
    if isinstance(r, dict) and not r.get("success", True):
        cmds[0]["code"] = "switch"
        _cloud.sendcommand(dev["id"], {"commands": cmds})


# =================================================================== camera (face + gestures)
YUNET = "https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx"
SFACE = "https://github.com/opencv/opencv_zoo/raw/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx"


def _model(url):
    import requests
    p = DATA.parent / "models" / url.rsplit("/", 1)[-1]
    if not p.exists():
        p.parent.mkdir(exist_ok=True)
        r = requests.get(url, timeout=(20, 300))
        r.raise_for_status()
        p.write_bytes(r.content)
    return str(p)


class Camera:
    def __init__(self, app):
        import cv2
        self.cv2 = cv2
        self.app = app
        self.stop_flag = False
        self.cap = None
        self.det = cv2.FaceDetectorYN.create(_model(YUNET), "", (320, 240), 0.8, 0.3, 5000)
        self.rec = cv2.FaceRecognizerSF.create(_model(SFACE), "")
        p = DATA / "face_id.npy"
        self.ref = np.load(p) if p.exists() else None
        self.last_seen = 0.0
        self.away_since = None
        self.was_away_long = True
        self.hands = None
        self.track = []
        self.hold = {"g": None, "t": 0.0}
        self.last_gesture = 0.0

    def hands_ok(self):
        if self.hands is None:
            try:
                import mediapipe as mp
                self.hands = mp.solutions.hands.Hands(max_num_hands=1, min_detection_confidence=0.6,
                                                      min_tracking_confidence=0.5)
            except Exception as e:
                LOG("gestures unavailable", e)
                return False
        return True

    def start(self):
        cv2 = self.cv2
        idx = self.app.cfg.get("camera_index")
        indexes = [int(idx)] if idx not in (None, "") else [0, 1, 2]
        backends = [cv2.CAP_DSHOW, cv2.CAP_MSMF, cv2.CAP_ANY] if plat.IS_WIN else \
            ([cv2.CAP_AVFOUNDATION, cv2.CAP_ANY] if plat.IS_MAC else [cv2.CAP_ANY])
        for i in indexes:
            for be in backends:
                cap = cv2.VideoCapture(i, be)
                if cap.isOpened():
                    ok = False
                    for _ in range(15):          # some webcams need a moment before the first picture
                        ok, fr = cap.read()
                        if ok and fr is not None:
                            break
                        time.sleep(0.1)
                    if ok:
                        self.cap = cap
                        LOG(f"camera {i} opened (backend {be})")
                        threading.Thread(target=self.loop, daemon=True, name="camera").start()
                        return
                cap.release()
        raise RuntimeError("busy")

    def stop(self):
        self.stop_flag = True

    def faces(self, frame):
        h, w = frame.shape[:2]
        self.det.setInputSize((w, h))
        _, f = self.det.detect(frame)
        return [] if f is None else f

    def feature(self, frame, face):
        aligned = self.rec.alignCrop(frame, face)
        return self.rec.feature(aligned)

    def enroll(self, seconds=6):
        feats = []
        end = time.time() + seconds
        while time.time() < end:
            ok, frame = self.cap.read()
            if not ok:
                continue
            frame = self.cv2.resize(frame, (640, 480))
            fs = self.faces(frame)
            if len(fs):
                feats.append(self.feature(frame, fs[0]))
            time.sleep(0.25)
        if len(feats) < 5:
            return False
        ref = np.mean(np.vstack(feats), axis=0, keepdims=True)
        np.save(DATA / "face_id.npy", ref)
        self.ref = ref
        return True

    def is_owner(self, frame, face):
        if self.ref is None:
            return True
        f = self.feature(frame, face)
        score = self.rec.match(self.ref.astype(np.float32), f, self.cv2.FaceRecognizerSF_FR_COSINE)
        return score >= 0.36

    def loop(self):
        last_face = 0.0
        while not self.stop_flag:
            gestures = self.app.opt("gestures", False) and self.hands_ok()
            faces = self.app.opt("face_mode", False)
            ok, frame = self.cap.read()
            if not ok:
                time.sleep(0.5)
                continue
            now = time.time()
            self.last_frame = frame
            if hasattr(self.app, "camera_hook"):
                try:
                    self.app.camera_hook(self, frame, now)
                except Exception as e:
                    LOG("camera hook", e)
            if faces and now - last_face > 1.0:
                last_face = now
                small = self.cv2.resize(frame, (640, 480))
                fs = self.faces(small)
                owner = any(self.is_owner(small, f) for f in fs[:2]) if len(fs) else False
                if owner:
                    if self.was_away_long:
                        self.was_away_long = False
                        self.app.on_presence("arrived_long")
                    self.last_seen = now
                    self.away_since = None
                else:
                    if self.last_seen and now - self.last_seen > 15 and self.away_since is None:
                        self.away_since = self.last_seen
                    if self.away_since:
                        away = now - self.away_since
                        if away > 60 * float(self.app.cfg.get("away_lock_minutes", 2)) and not getattr(self, "locked", False):
                            self.locked = True
                            self.app.on_presence("away_lock")
                        if away > 600:
                            self.was_away_long = True
                if owner:
                    self.locked = False
            if gestures:
                self.gesture_step(frame, now)
                time.sleep(0.08)
            else:
                time.sleep(0.4)
        try:
            self.cap.release()
        except Exception:
            pass

    def gesture_step(self, frame, now):
        rgb = self.cv2.cvtColor(self.cv2.resize(frame, (320, 240)), self.cv2.COLOR_BGR2RGB)
        res = self.hands.process(rgb)
        if not res.multi_hand_landmarks:
            self.track.clear()
            self.hold = {"g": None, "t": 0.0}
            return
        lm = res.multi_hand_landmarks[0].landmark
        tips, pips = [8, 12, 16, 20], [6, 10, 14, 18]
        up = [lm[t].y < lm[p].y for t, p in zip(tips, pips)]
        thumb_up = lm[4].y < lm[3].y < lm[2].y and not any(up) and lm[4].y < lm[5].y
        g = "palm" if all(up) else ("thumbs_up" if thumb_up else ("fist" if not any(up) else None))
        self.track.append((now, lm[0].x))
        self.track = [(t, x) for t, x in self.track if now - t < 0.5]
        if now - self.last_gesture < 1.2:
            return
        if len(self.track) >= 3:
            dx = self.track[-1][1] - self.track[0][1]
            if abs(dx) > 0.25:
                self.last_gesture = now
                self.track.clear()
                # camera image is mirrored: moving hand to your right lowers x
                self.app.on_gesture("swipe_right" if dx < 0 else "swipe_left")
                return
        if g == self.hold["g"] and g:
            if now - self.hold["t"] > 0.8:
                self.last_gesture = now
                self.hold = {"g": None, "t": 0.0}
                self.app.on_gesture(g)
        else:
            self.hold = {"g": g, "t": now}
