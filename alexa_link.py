"""
"Alexa, ask my Lalitha ..." - a private Alexa skill that talks to Lalitha on this PC.

How it is reached: Tailscale Funnel (free) gives this PC a fixed https address and forwards it to
port 8766 here. Only POST /alexa is served on this port (nothing else of Lalitha is exposed).
Every request is checked: Amazon's signature and certificate, a fresh timestamp, your skill ID and your
Amazon account (both remembered from the first real request, or set in config.json).
"""
import base64
import datetime as dt
import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse
import posixpath

PORT = 8766
LOG = print
_cert_cache = {}


# ------------------------------------------------------------------ request verification
def _cert_url_ok(url):
    try:
        u = urlparse(url)
    except Exception:
        return False
    path = posixpath.normpath(u.path or "")
    return (u.scheme.lower() == "https" and (u.hostname or "").lower() == "s3.amazonaws.com"
            and path.startswith("/echo.api/") and (u.port in (None, 443)))


def verify_amazon(headers, body):
    """Return '' if the request really comes from Alexa, else the reason."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding
    url = headers.get("SignatureCertChainUrl", "")
    sig = headers.get("Signature-256") or headers.get("Signature")
    algo = hashes.SHA256() if headers.get("Signature-256") else hashes.SHA1()
    if not url or not sig:
        return "missing signature"
    if not _cert_url_ok(url):
        return "bad certificate url"
    certs = _cert_cache.get(url)
    if not certs or time.time() - certs[0] > 3600 * 12:
        import requests
        pem = requests.get(url, timeout=6).content
        certs = (time.time(), x509.load_pem_x509_certificates(pem))
        _cert_cache[url] = certs
    chain = certs[1]
    leaf = chain[0]
    now = dt.datetime.now(dt.timezone.utc)
    nb = getattr(leaf, "not_valid_before_utc", None) or leaf.not_valid_before.replace(tzinfo=dt.timezone.utc)
    na = getattr(leaf, "not_valid_after_utc", None) or leaf.not_valid_after.replace(tzinfo=dt.timezone.utc)
    if not (nb <= now <= na):
        return "certificate expired"
    try:
        san = leaf.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(x509.DNSName)
    except Exception:
        san = []
    if "echo-api.amazon.com" not in san:
        return "certificate is not for echo-api.amazon.com"
    try:     # full chain check against the trusted root certificates (cryptography 42+)
        import certifi
        from cryptography.x509.verification import PolicyBuilder, Store
        roots = x509.load_pem_x509_certificates(open(certifi.where(), "rb").read())
        PolicyBuilder().store(Store(roots)).build_server_verifier(
            x509.DNSName("echo-api.amazon.com")).verify(leaf, chain[1:])
    except ImportError:
        if len(chain) > 1:     # older cryptography: at least check the leaf is signed by its issuer
            chain[1].public_key().verify(leaf.signature, leaf.tbs_certificate_bytes, padding.PKCS1v15(),
                                         leaf.signature_hash_algorithm)
    except Exception as e:
        return f"certificate chain not trusted ({type(e).__name__})"
    try:
        leaf.public_key().verify(base64.b64decode(sig), body, padding.PKCS1v15(), algo)
    except Exception:
        return "signature does not match"
    return ""


# ------------------------------------------------------------------ responses
def speech_text(text):
    t = str(text or "")
    t = re.sub(r"₹\s?([\d,]+(?:\.\d+)?)", r"\1 rupees", t)
    t = re.sub(r"[*#_`>\[\]]", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t[:900] if len(t) <= 900 else t[:880].rsplit(". ", 1)[0] + ". The rest is on my screen."


def response(text, end=True, reprompt=None, card=True, directives=None):
    out = {"outputSpeech": {"type": "PlainText", "text": speech_text(text)}, "shouldEndSession": end}
    if card:
        out["card"] = {"type": "Simple", "title": "Lalitha", "content": str(text)[:7000]}
    if reprompt:
        out["reprompt"] = {"outputSpeech": {"type": "PlainText", "text": reprompt}}
    if directives:
        out["directives"] = directives
    return {"version": "1.0", "response": out}


def apl_dashboard(info, accent="#22d3ee"):
    """A dark HUD-style dashboard for the Echo Show screen (APL)."""
    def txt(s, size, color="#e6f6ff", weight="normal", top=0):
        return {"type": "Text", "text": s, "fontSize": f"{size}dp", "color": color, "fontWeight": weight,
                "paddingTop": f"{top}dp", "maxLines": 3}
    left = [txt(info["time"], 96, "#e6f6ff", "bold"), txt(info["date"].upper(), 26, accent),
            txt(info.get("weather", ""), 22, "#9cc7dd", top=10)]
    if info.get("power"):
        left.append(txt(info["power"], 20, accent, top=24))
    right = [txt("UPCOMING", 24, accent, "bold")] + \
            [txt(e, 24, top=8) for e in (info.get("events") or ["No events in 30 days"])[:5]] + \
            [txt("REMINDERS", 24, accent, "bold", top=24)] + \
            [txt(r, 22, "#9cc7dd", top=6) for r in (info.get("reminders") or ["None"])[:3]]
    doc = {"type": "APL", "version": "2023.2", "mainTemplate": {"items": [{
        "type": "Frame", "width": "100vw", "height": "100vh", "backgroundColor": "#02060d",
        "items": [{"type": "Container", "direction": "row", "width": "100vw", "height": "100vh",
                   "paddingLeft": "5vw", "paddingRight": "5vw", "paddingTop": "6vh", "items": [
                       {"type": "Container", "width": "45vw", "items": left},
                       {"type": "Container", "width": "45vw", "items": right}]},
                  {"type": "Text", "text": info.get("footer", "L.A.L.I.T.H.A"), "position": "absolute", "bottom": "4vh",
                   "left": "5vw", "fontSize": "18dp", "color": "#3b6a80"}]}]}}
    return {"type": "Alexa.Presentation.APL.RenderDocument", "token": "lalitha-dash", "document": doc}


# ------------------------------------------------------------------ the server
class AlexaLink:
    def __init__(self, app, log=print):
        global LOG
        LOG = log
        self.app = app
        self.pending = None        # (chat_id, start_index, asked_at)
        self.lock = threading.Lock()

    def start(self):
        link = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, obj):
                body = json.dumps(obj, ensure_ascii=False).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json;charset=UTF-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                self._send(404, {"error": "not found"})

            def do_POST(self):
                if urlparse(self.path).path != "/alexa":
                    return self._send(404, {"error": "not found"})
                n = int(self.headers.get("Content-Length") or 0)
                if not 0 < n < 200_000:
                    return self._send(400, {"error": "size"})
                body = self.rfile.read(n)
                try:
                    reason = verify_amazon(self.headers, body)
                except Exception as e:
                    reason = f"verify error {type(e).__name__}"
                if reason:
                    LOG("Alexa request rejected:", reason)
                    return self._send(400, {"error": "rejected"})
                try:
                    req = json.loads(body)
                    out = link.handle(req)
                except PermissionError as e:
                    LOG("Alexa request refused:", e)
                    return self._send(400, {"error": "not allowed"})
                except Exception as e:
                    LOG("Alexa error", e)
                    out = response("Sorry, something went wrong on the PC.")
                self._send(200, out)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", PORT), H)
        self.httpd.daemon_threads = True
        threading.Thread(target=self.httpd.serve_forever, daemon=True, name="alexa").start()
        LOG("Alexa link listening on 127.0.0.1:%d" % PORT)

    # -------------------------------------------------------------- checks
    def check_owner(self, req):
        app = self.app
        ts = req.get("request", {}).get("timestamp", "")
        try:
            t = dt.datetime.fromisoformat(ts.replace("Z", "+00:00"))
            if abs((dt.datetime.now(dt.timezone.utc) - t).total_seconds()) > 150:
                raise PermissionError("old request")
        except ValueError:
            raise PermissionError("no timestamp")
        sysc = req.get("context", {}).get("System", {})
        app_id = (sysc.get("application") or req.get("session", {}).get("application") or {}).get("applicationId", "")
        user_id = (sysc.get("user") or req.get("session", {}).get("user") or {}).get("userId", "")
        want_app = app.cfg.get("alexa_skill_id") or app.saved.get("alexa_skill_id")
        want_user = app.saved.get("alexa_user_id")
        if want_app and app_id != want_app:
            raise PermissionError("different skill")
        if want_user and user_id != want_user:
            raise PermissionError("different Amazon account")
        if not want_app or not want_user:          # first real request: remember this skill and account
            app.saved["alexa_skill_id"], app.saved["alexa_user_id"] = app_id, user_id
            app.save_state()
            LOG("Alexa skill linked:", app_id[-12:])
        return sysc

    # -------------------------------------------------------------- requests
    def handle(self, req):
        sysc = self.check_owner(req)
        r = req.get("request", {})
        kind = r.get("type")
        apl = "Alexa.Presentation.APL" in (sysc.get("device", {}).get("supportedInterfaces") or {})
        a = self.app.addr() if hasattr(self.app, "addr") else "Boss"
        if kind == "LaunchRequest":
            dirs = [apl_dashboard(self.dashboard_info())] if apl else None
            alerts = self.take_alerts()
            hello = f"At your service, {a}." + (f" {alerts}" if alerts else "") + " What do you need?"
            return response(hello, end=False, reprompt="Ask me anything, or say stop.", card=False, directives=dirs)
        if kind == "SessionEndedRequest":
            return {"version": "1.0", "response": {}}
        if kind != "IntentRequest":
            return response("Okay.")
        name = r.get("intent", {}).get("name", "")
        if name in ("AMAZON.StopIntent", "AMAZON.CancelIntent", "AMAZON.NavigateHomeIntent"):
            return response(f"Standing by, {a}.", card=False)
        if name == "AMAZON.HelpIntent":
            return response("Say things like: what's on tomorrow, add a reminder at 5 pm to call Ravi, how many days to "
                            "Radisson, business report, or show my dashboard.", end=False, reprompt="What would you like?")
        if name == "AnswerIntent":
            return self.answer_pending()
        if name == "UpdatesIntent":
            al = self.take_alerts()
            return response(al or f"No new alerts, {a}. All quiet.", end=False, reprompt="Anything else?")
        if name == "DashboardIntent" or (name == "AskIntent" and re.search(r"\b(dashboard|my screen|show (me )?everything)\b",
                                                                            self.slot(r, "query").lower())):
            info = self.dashboard_info()
            dirs = [apl_dashboard(info)] if apl else None
            say = f"It's {info['time']}. " + (f"Next up: {info['events'][0]}." if info.get("events") else "No events coming up.")
            return response(say, end=False, reprompt="Anything else?", directives=dirs)
        text = self.slot(r, "query")
        if name == "AMAZON.FallbackIntent" or not text:
            return response("Sorry, I didn't catch that. Try again.", end=False, reprompt="What would you like?")
        return self.ask(text)

    @staticmethod
    def slot(r, name):
        return ((r.get("intent", {}).get("slots") or {}).get(name) or {}).get("value") or ""

    def ask(self, text, wait=6.3):
        app = self.app
        cid = app.saved.get("alexa_chat")
        if not cid or not app.chats.get(cid):
            c = app.chats.new()
            app.chats.update(c["id"], title="From Alexa")
            cid = c["id"]
            app.saved["alexa_chat"] = cid
            app.save_state()
        before = len(app.chats.get(cid)["messages"])
        app.submit(text=text, silent=True, chat_id=cid, source="alexa")
        ans = self.wait_answer(cid, before, wait)
        if ans is None:
            with self.lock:
                self.pending = (cid, before, time.time())
            return response("I'm still working on that. In a few seconds say: Alexa, ask my Lalitha for the answer.",
                            card=False)
        return response(ans or "Done.", end=False, reprompt="Anything else?")

    def wait_answer(self, cid, before, wait):
        app = self.app
        end = time.time() + wait
        while time.time() < end:
            time.sleep(0.25)
            c = app.chats.get(cid)
            new = c["messages"][before:] if c else []
            if any(m["role"] == "jarvis" for m in new) and app.state != "busy":
                parts = []
                for m in new:
                    if m["role"] == "jarvis":
                        parts.append(str(m["data"]))
                    elif m["role"] == "events":
                        parts += [f"{e.get('title')} on {e.get('date')}" for e in (m["data"] or [])[:5]]
                return " ".join(parts)
        return None

    def answer_pending(self):
        with self.lock:
            p = self.pending
        if not p:
            return response("There's nothing waiting. Ask me something.", end=False, reprompt="What would you like?")
        ans = self.wait_answer(p[0], p[1], 6.0)
        if ans is None:
            return response("Still thinking. Ask me for the answer again in a little while.", card=False)
        with self.lock:
            self.pending = None
        return response(ans, end=False, reprompt="Anything else?")

    def take_alerts(self):
        al = getattr(self.app, "alert_log", [])
        seen = self.app.saved.get("alexa_alert_seen", 0)
        new = [x for x in al if x[0] > seen]
        if not new:
            return ""
        self.app.saved["alexa_alert_seen"] = new[-1][0]
        self.app.save_state()
        return f"{len(new)} update{'s' if len(new) > 1 else ''}: " + ". ".join(x[1] for x in new[-4:])

    def dashboard_info(self):
        app = self.app
        now = dt.datetime.now()
        info = {"time": now.strftime("%I:%M %p").lstrip("0"), "date": now.strftime("%A %d %B")}
        try:
            import features
            evs = app.events.all_upcoming(app.customers, days=30)
            info["events"] = [f"{features.friendly_date(e['d'])}: {e['title']}" for e in evs[:5]]
            ex = app.hud_extras() if hasattr(app, "hud_extras") else {}
            info["reminders"] = ex.get("reminders", [])
            p = getattr(app, "power", None)
            if p:
                info["power"] = f"POWER {p[0]}%{' CHARGING' if p[1] else ''}"
            c = getattr(app, "_weather_line", None)
            if c and time.time() - c[0] < 3600:
                info["weather"] = c[1]
            elif features.internet_ok(1.0):
                w = features.weather(app.cfg).split(". Today")[0]
                app._weather_line = (time.time(), w)
                info["weather"] = w
        except Exception as e:
            LOG("alexa dashboard", e)
        return info


# ------------------------------------------------------------------ skill model to paste in the Alexa console
SKILL_MODEL = {
    "interactionModel": {
        "languageModel": {
            "invocationName": "my lalitha",
            "intents": [
                {"name": "AskIntent", "slots": [{"name": "query", "type": "LALITHA_TEXT"}], "samples": ["{query}"]},
                {"name": "AnswerIntent", "slots": [], "samples": ["for the answer", "the answer", "what is the answer",
                                                                  "what's the answer", "did you find it", "give me the answer"]},
                {"name": "UpdatesIntent", "slots": [], "samples": ["for updates", "any updates", "for my alerts",
                                                                   "any alerts", "what did i miss", "for news from the pc"]},
                {"name": "DashboardIntent", "slots": [], "samples": ["show my dashboard", "show the dashboard",
                                                                     "dashboard", "show everything", "open the hud"]},
                {"name": "AMAZON.HelpIntent", "samples": []}, {"name": "AMAZON.CancelIntent", "samples": []},
                {"name": "AMAZON.StopIntent", "samples": []}, {"name": "AMAZON.NavigateHomeIntent", "samples": []},
                {"name": "AMAZON.FallbackIntent", "samples": []},
            ],
            "types": [{"name": "LALITHA_TEXT", "values": [{"name": {"value": v}} for v in (
                "what are my events tomorrow", "how many days to radisson", "add a reminder at five pm to call ravi",
                "what's the gold rate", "business report", "find customer ravi", "turn off the hall light",
                "what is eighteen percent gst on twenty five thousand", "upcoming events this week",
                "remind me tomorrow at nine to pay the florist", "what's the weather tomorrow", "check my email",
                "who booked haldi", "pending payments", "decor ideas for a yellow haldi", "start night watch",
                "run diagnostics", "save customer sita rao nine eight seven six five four three two one zero",
                "what did i do today", "tell me a joke")]}],
        }
    }
}
