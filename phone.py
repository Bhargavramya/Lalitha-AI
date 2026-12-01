"""
Phone access for Lalitha: a small web server on your home Wi-Fi.
Open http://<PC address>:8765 on the iPhone, enter the PIN, then "Add to Home Screen".
Nothing leaves your home network.
"""
import hashlib
import hmac
import json
import mimetypes
import os
import re
import socket
import threading
import time
import urllib.parse
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import features
from chats import make_title as chats_title

PORT = 8765


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"
    finally:
        s.close()


class Feed:
    """Chat messages that the phone page polls."""

    def __init__(self):
        self.items = []
        self.n = 0
        self.lock = threading.Lock()

    def add(self, role, data, chat_id=None, engine=None):
        with self.lock:
            self.n += 1
            self.items.append({"id": self.n, "role": role, "data": data, "ts": time.time(), "chat": chat_id,
                               "engine": engine})
            self.items = self.items[-200:]

    def after(self, i):
        with self.lock:
            return [x for x in self.items if x["id"] > i]


class PhoneServer:
    def __init__(self, app, app_dir, version):
        self.app = app
        self.app_dir = Path(app_dir)
        self.version = version
        self.feed = Feed()
        pin = app.saved.get("phone_pin")
        if not pin:
            import random
            pin = f"{random.randint(0, 9999):04d}"
            app.saved["phone_pin"] = pin
            app.save_state()
        self.pin = pin
        self.secret = hashlib.sha256((pin + str(app_dir)).encode()).hexdigest()
        self.token = hmac.new(self.secret.encode(), b"lalitha-phone", hashlib.sha256).hexdigest()[:32]
        self.ip = lan_ip()
        self.url = f"http://{self.ip}:{PORT}"
        import secrets
        self.local_token = secrets.token_hex(16)
        try:
            (self.app_dir / "data" / "local_token.txt").write_text(self.local_token, encoding="utf-8")
        except Exception:
            pass
        self.allowed_dirs = [Path(os.path.expanduser(app.cfg.get(k, ""))) for k in
                             ("quotations_folder", "screenshots_folder")]

    def start(self):
        srv = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, body, ctype="application/json", extra=None):
                if isinstance(body, (dict, list)):
                    body = json.dumps(body, ensure_ascii=False, default=str).encode()
                elif isinstance(body, str):
                    body = body.encode()
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                for k, v in (extra or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)

            def _authed(self):
                c = SimpleCookie(self.headers.get("Cookie", ""))
                return "lt" in c and hmac.compare_digest(c["lt"].value, srv.token)

            def _body(self):
                n = int(self.headers.get("Content-Length") or 0)
                if n > 2_000_000:
                    return {}
                try:
                    return json.loads(self.rfile.read(n) or b"{}")
                except Exception:
                    return {}

            def do_GET(self):
                try:
                    self._get()
                except (BrokenPipeError, ConnectionResetError):
                    pass
                except Exception as e:
                    try:
                        self._send(500, {"error": str(e)[:200]})
                    except Exception:
                        pass

            def do_POST(self):
                try:
                    self._post()
                except (BrokenPipeError, ConnectionResetError):
                    pass
                except Exception as e:
                    try:
                        self._send(500, {"error": str(e)[:200]})
                    except Exception:
                        pass

            def _get(self):
                u = urllib.parse.urlparse(self.path)
                q = urllib.parse.parse_qs(u.query)
                p = u.path
                if p in ("/", "/index.html"):
                    html = (srv.app_dir / "phone.html").read_text(encoding="utf-8")
                    html = html.replace("{{NAME}}", srv.app.name).replace("{{VERSION}}", srv.version)
                    return self._send(200, html, "text/html; charset=utf-8")
                if p == "/manifest.json":
                    return self._send(200, {"name": srv.app.name, "short_name": srv.app.name[:12],
                                            "start_url": "/", "display": "standalone",
                                            "background_color": "#060d1a", "theme_color": "#060d1a",
                                            "icons": [{"src": "/icon-192.png", "sizes": "192x192", "type": "image/png"},
                                                      {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png",
                                                       "purpose": "any maskable"}]},
                                      "application/manifest+json")
                m = re.match(r"^/(?:icon-(\d+)|apple-touch-icon)\.png$", p)
                if m:
                    return self._send(200, srv.icon_png(int(m.group(1) or 180)), "image/png",
                                      {"Cache-Control": "max-age=86400"})
                m = re.match(r"^/dl/([\w-]{20,40})$", p)
                if m:      # one-file links sent to the iPhone (no login needed, secret link, 7 days)
                    it = next((x for x in srv.app.saved.get("phone_inbox") or [] if x["token"] == m.group(1)), None)
                    if not it or time.time() - it["t"] > 7 * 86400 or not Path(it["path"]).is_file():
                        return self._send(404, {"error": "This link has expired."})
                    return self._file(Path(it["path"]), True)
                if p == "/echo":
                    if not self._authed():
                        return self._send(302, b"", "text/plain", {"Location": "/?next=/echo"})
                    return self._send(200, srv.echo_page(), "text/html; charset=utf-8")
                if not self._authed():
                    return self._send(401, {"error": "login"})
                if p == "/api/feed":
                    return self._send(200, {"items": srv.feed.after(int((q.get("after") or ["0"])[0])),
                                            "status": srv.app.state, "paused": srv.app.paused})
                if p == "/api/chats":
                    st = srv.app.chats
                    s_ = (q.get("q") or [""])[0]
                    return self._send(200, {"folders": st.folder_list(),
                                            "chats": st.search(s_) if s_ else st.listing(),
                                            "archived": [] if s_ else st.listing(archived=True)})
                m = re.match(r"^/api/chats/(\w+)$", p)
                if m:
                    c = srv.app.chats.get(m.group(1))
                    if not c:
                        return self._send(404, {"error": "not found"})
                    msgs = []
                    for x in c["messages"][-150:]:
                        d = x["data"]
                        if x["role"] == "files":
                            d = [{"name": Path(f).name, "link": srv.file_link(f)
                                  if str(f).lower().endswith((".xlsx", ".png", ".jpg", ".pdf")) else ""} for f in d]
                        msgs.append({"role": x["role"], "data": d, "engine": x.get("engine")})
                    meta = srv.app.chats.meta(c)
                    meta["folder"] = srv.app.chats.folder_name(c.get("folder_id"))
                    return self._send(200, {"chat": meta, "messages": msgs})
                if p == "/api/memory":
                    return self._send(200, {"facts": list(reversed(srv.app.memory.active())),
                                            "learn": srv.app.mem_opt("memory_learn"),
                                            "use_chats": srv.app.mem_opt("memory_use_chats")})
                if p == "/api/customers":
                    s = (q.get("q") or [""])[0]
                    items = srv.app.customers.search(s, limit=300) if s else sorted(
                        srv.app.customers.active(), key=lambda c: c.get("created", ""), reverse=True)
                    return self._send(200, items)
                if p == "/api/events":
                    evs = srv.app.events.all_upcoming(srv.app.customers, days=3650)
                    for e in evs:
                        e.pop("d", None)
                    return self._send(200, evs)
                if p == "/api/file":
                    f = Path((q.get("path") or [""])[0])
                    try:
                        rf = f.resolve()
                        ok = rf.is_file() and (any(str(rf).lower().startswith(str(d.resolve()).lower())
                                                   for d in srv.allowed_dirs if str(d)) or
                                               getattr(srv.app, "granted", {}).get(str(rf), 0) > time.time())
                    except Exception:
                        ok = False
                    if not ok:
                        return self._send(404, {"error": "not allowed"})
                    return self._file(rf, (q.get("dl") or ["0"])[0] == "1")
                if p == "/api/pc/status":
                    return self._send(200, srv.app.pc_status())
                if p == "/api/pc/windows":
                    return self._send(200, srv.app.window_list())
                if p == "/api/pc/shot":
                    return self._send(200, srv.app.screenshot_jpeg(), "image/jpeg")
                if p == "/api/pc/cam":
                    img = srv.app.camera_jpeg()
                    if not img:
                        return self._send(503, {"error": "Camera not available"})
                    return self._send(200, img, "image/jpeg")
                if p == "/api/pc/files":
                    s_ = (q.get("q") or [""])[0].strip()
                    res = srv.app.phone_find_files(s_) if s_ else []
                    for r in res:
                        r["link"] = srv.file_link(r["path"])
                    return self._send(200, res)
                if p == "/api/pc/security":
                    ev = srv.app.security_photos()
                    for e in ev:
                        e["link"] = srv.file_link(e["photo"])
                    return self._send(200, {"events": ev, "intruder": srv.app.opt("intruder_alert", False),
                                            "night": srv.app.night_active(), "push_topic": srv.app.push_topic()})
                if p == "/api/pc/live.mjpeg":
                    return self._mjpeg()
                if p == "/api/pc/live.wav":
                    return self._live_audio()
                if p == "/api/pc/browse":
                    try:
                        res = srv.app.browse((q.get("path") or [""])[0])
                    except Exception as e:
                        return self._send(404, {"error": str(e)[:120]})
                    for it in res["items"]:
                        if not it["dir"]:
                            it["link"] = srv.file_link(it["path"])
                    return self._send(200, res)
                if p == "/api/pc/zip":
                    try:
                        z = srv.app.zip_for_phone((q.get("path") or [""])[0])
                    except Exception as e:
                        return self._send(400, {"error": str(e)[:120]})
                    return self._send(200, {"link": srv.file_link(z), "name": Path(z).name, "size": Path(z).stat().st_size})
                if p == "/api/pc/campic":
                    ps_ = srv.app.webcam_photo(min(5, int((q.get("burst") or ["1"])[0])))
                    if not ps_:
                        return self._send(503, {"error": "Webcam not available"})
                    return self._send(200, {"photos": [{"name": Path(x).name, "link": srv.file_link(x)} for x in ps_]})
                if p == "/api/pc/clip":
                    try:
                        import pyperclip
                        return self._send(200, {"text": pyperclip.paste()[:20000]})
                    except Exception as e:
                        return self._send(500, {"error": str(e)[:100]})
                if p == "/api/inbox":
                    now = time.time()
                    items = [{"name": x["name"], "size": x["size"], "t": x["t"], "link": "/dl/" + x["token"]}
                             for x in reversed(srv.app.saved.get("phone_inbox") or [])
                             if now - x["t"] < 7 * 86400 and Path(x["path"]).is_file()]
                    return self._send(200, items)
                if p == "/api/pc/venues":
                    return self._send(200, srv.app.venues())
                return self._send(404, {"error": "not found"})

            def _mjpeg(self):
                srv.app.live_audio_on(False)
                boundary = "lalithaframe"
                self.send_response(200)
                self.send_header("Content-Type", f"multipart/x-mixed-replace; boundary={boundary}")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                try:
                    srv.app._live_until = time.time() + 12
                    end = time.time() + 1800
                    while time.time() < end:
                        jpg = srv.app.live_frame_jpeg()
                        if jpg:
                            self.wfile.write(f"--{boundary}\r\nContent-Type: image/jpeg\r\n"
                                             f"Content-Length: {len(jpg)}\r\n\r\n".encode())
                            self.wfile.write(jpg)
                            self.wfile.write(b"\r\n")
                        time.sleep(0.12)
                except (BrokenPipeError, ConnectionResetError, OSError):
                    pass
                return

            def _live_audio(self):
                import struct as _st
                rate = 16000
                srv.app.live_audio_on(True)
                self.send_response(200)
                self.send_header("Content-Type", "audio/wav")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                try:
                    hdr = b"RIFF" + _st.pack("<I", 0xFFFFFFFF) + b"WAVEfmt " + _st.pack("<IHHIIHH", 16, 1, 1, rate,
                                                                                        rate * 2, 2, 16) + \
                        b"data" + _st.pack("<I", 0xFFFFFFFF)
                    self.wfile.write(hdr)
                    buf = srv.app._audio_buf
                    end = time.time() + 1800
                    while time.time() < end:
                        srv.app._live_until = time.time() + 12
                        if buf:
                            while buf:
                                self.wfile.write(buf.popleft())
                        time.sleep(0.05)
                except (BrokenPipeError, ConnectionResetError, OSError, AttributeError):
                    pass
                finally:
                    srv.app.live_audio_on(False)
                return

            def _file(self, rf, download=False):
                ctype = mimetypes.guess_type(rf.name)[0] or "application/octet-stream"
                size = rf.stat().st_size
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(size))
                disp = "attachment" if download else "inline"
                self.send_header("Content-Disposition", f"{disp}; filename*=UTF-8''{urllib.parse.quote(rf.name)}")
                self.end_headers()
                with open(rf, "rb") as fh:
                    while True:
                        chunk = fh.read(256 * 1024)
                        if not chunk:
                            break
                        self.wfile.write(chunk)

            def _raw(self, limit=60_000_000):
                n = int(self.headers.get("Content-Length") or 0)
                if n <= 0 or n > limit:
                    return None
                return self.rfile.read(n)

            def _pin_ok(self):
                return hmac.compare_digest(str(self.headers.get("X-Lalitha-PIN", "")), srv.pin) or self._authed()

            def _local_ok(self):
                return self.client_address[0] in ("127.0.0.1", "::1") and \
                    hmac.compare_digest(self.headers.get("X-Lalitha-Token", ""), srv.local_token)

            def _post(self):
                p = urllib.parse.urlparse(self.path).path
                b = {} if p.startswith("/api/upload/") else self._body()
                if p.startswith("/local/"):
                    if not self._local_ok():
                        return self._send(403, {"error": "local only"})
                    return self._send(200, srv.local_call(p[7:], b))
                if p == "/api/upload/file":
                    # iPhone -> PC: one file per request, streamed to Downloads/Lalitha Received
                    if not self._pin_ok():
                        return self._send(403, {"error": "PIN"})
                    n = int(self.headers.get("Content-Length") or 0)
                    if n <= 0 or n > 4_000_000_000:
                        return self._send(400, {"error": "No file, or it is bigger than 4 GB"})
                    name = urllib.parse.unquote(self.headers.get("X-Filename") or "file")
                    sh = getattr(srv.app, "share", None)
                    if sh:
                        target = sh.safe_target(name)
                    else:
                        d_ = Path.home() / "Downloads" / "Lalitha Received"
                        d_.mkdir(parents=True, exist_ok=True)
                        target = d_ / (re.sub(r'[<>:"/\\|?*]', "", Path(name).name) or "file")
                    tmp = target.with_name(target.name + ".part")
                    left = n
                    with open(tmp, "wb") as out:
                        while left > 0:
                            chunk = self.rfile.read(min(1 << 20, left))
                            if not chunk:
                                break
                            out.write(chunk)
                            left -= len(chunk)
                    if left:
                        tmp.unlink(missing_ok=True)
                        return self._send(400, {"error": "Upload was cut off"})
                    tmp.replace(target)
                    if self.headers.get("X-Last", "1") == "1":
                        try:
                            srv.app.files_received(self.headers.get("X-Device") or "your iPhone",
                                                   [str(target)] if not self.headers.get("X-Batch") else
                                                   [str(x) for x in sorted(target.parent.iterdir(), key=lambda q: -q.stat().st_mtime)
                                                    [:int(self.headers.get("X-Batch"))]])
                        except Exception:
                            pass
                    return self._send(200, {"ok": True, "name": target.name})
                if p in ("/api/upload/bill", "/api/upload/voice"):
                    if not self._pin_ok():
                        return self._send(403, {"error": "PIN"})
                    data = self._raw()
                    if not data:
                        return self._send(400, {"error": "No file, or the file is too big"})
                    try:
                        if p.endswith("bill"):
                            import io
                            from PIL import Image
                            msg = srv.app.scan_bill(Image.open(io.BytesIO(data)), "phone")
                        else:
                            ext = (self.headers.get("X-Filename") or "note.m4a").rsplit(".", 1)[-1][:5].lower()
                            folder = srv.app_dir / "data" / "voice_notes"
                            folder.mkdir(parents=True, exist_ok=True)
                            f = folder / f"{time.strftime('%Y%m%d-%H%M%S')}.{ext}"
                            f.write_bytes(data)
                            msg = srv.app.voice_note(f)
                    except Exception as e:
                        return self._send(500, {"error": str(e)[:200]})
                    srv.feed.add("sys", msg[:2000], None)
                    return self._send(200, {"ok": True, "text": msg})
                if p == "/api/shortcut":
                    # Apple Watch / Siri: iPhone Shortcut sends {"text": ...} with header X-Lalitha-PIN
                    if not self._pin_ok():
                        time.sleep(1.5)
                        return self._send(403, {"error": "PIN"})
                    out = srv.local_call("ask", {"text": b.get("text", ""), "speak": bool(b.get("speak")),
                                                 "timeout": 120, "chat": b.get("chat")})
                    ans = re.sub(r"\s+", " ", str(out.get("answer") or out.get("error") or ""))
                    return self._send(200, {"answer": ans[:1500]} if b.get("json") else ans[:1500].encode(),
                                      "application/json" if b.get("json") else "text/plain; charset=utf-8")
                if p == "/api/arrived":
                    if not self._pin_ok():
                        return self._send(403, {"error": "PIN"})
                    msg = srv.app.arrived(str(b.get("place", "")))
                    return self._send(200, msg.encode(), "text/plain; charset=utf-8")
                if p == "/api/notify":
                    # from iPhone Shortcuts automation (header X-Lalitha-PIN)
                    if str(self.headers.get("X-Lalitha-PIN", "")) != srv.pin and not self._authed():
                        return self._send(403, {"error": "PIN"})
                    try:
                        srv.app.phone_notification(b.get("app"), b.get("sender"), b.get("text"))
                    except Exception as e:
                        return self._send(500, {"error": str(e)})
                    return self._send(200, {"ok": True})
                if p == "/api/login":
                    if str(b.get("pin", "")).strip() == srv.pin:
                        return self._send(200, {"ok": True}, extra={
                            "Set-Cookie": f"lt={srv.token}; Path=/; Max-Age=31536000; HttpOnly; SameSite=Strict"})
                    time.sleep(1.5)
                    return self._send(403, {"error": "Wrong PIN"})
                if not self._authed():
                    return self._send(401, {"error": "login"})
                if p == "/api/pc/input":
                    if not srv.app.opt("remote_control", True):
                        return self._send(403, {"error": "Remote control is switched off on the PC"})
                    return self._send(200, srv.app.remote_input(b))
                if p == "/api/pc/clip":
                    import pyperclip
                    pyperclip.copy(str(b.get("text", ""))[:20000])
                    return self._send(200, {"ok": True})
                if p == "/api/pc/print":
                    f = Path(str(b.get("path", "")))
                    if not (f.is_file() and srv.app.granted.get(str(f.resolve()), 0) > time.time()):
                        return self._send(403, {"error": "not allowed"})
                    srv.app.print_path(str(f))
                    return self._send(200, {"ok": True, "msg": f"Printing {f.name}"})
                if p == "/api/pc/awake":
                    srv.app.saved["keep_awake"] = b.get("mode") if b.get("mode") in ("on", "off", "plugged") else "plugged"
                    srv.app.save_state()
                    srv.app.keep_awake_tick()
                    return self._send(200, {"ok": True})
                if p == "/api/pc/action":
                    a = str(b.get("a", ""))
                    try:
                        msg = srv.app.pc_action(a, b.get("text", ""))
                    except Exception as e:
                        msg = f"Couldn't do that: {e}"
                    return self._send(200, {"ok": True, "msg": msg})
                if p == "/api/send":
                    t = str(b.get("text", "")).strip()[:2000]
                    cid = b.get("chat") or None
                    if cid and not srv.app.chats.get(cid):
                        cid = None
                    if not cid:
                        cid = srv.app.chats.new()["id"]
                    if t:
                        srv.app.submit(text=t, silent=not b.get("speak", False), chat_id=cid)
                    return self._send(200, {"ok": True, "chat": cid})
                if p == "/api/memory":
                    t = str(b.get("text", "")).strip()
                    if len(t) < 3:
                        return self._send(400, {"error": "Please type the fact"})
                    out = srv.app.memory.edit(b["id"], t) if b.get("id") else srv.app.memory.add(t, "you")
                    srv.app.emit("memory_changed")
                    return self._send(200, out)
                if p == "/api/memory/settings":
                    for k in ("memory_learn", "memory_use_chats"):
                        if k in b:
                            srv.app.saved[k] = bool(b[k])
                    srv.app.save_state()
                    return self._send(200, {"ok": True})
                m = re.match(r"^/api/memory/(\w+)/(delete|undo)$", p)
                if m:
                    (srv.app.memory.delete if m.group(2) == "delete" else srv.app.memory.undo)(m.group(1))
                    srv.app.emit("memory_changed")
                    return self._send(200, {"ok": True})
                if p == "/api/chats/new":
                    c = srv.app.chats.new(b.get("folder_id") or None)
                    return self._send(200, srv.app.chats.meta(c))
                m = re.match(r"^/api/chats/(\w+)/(update|delete|undo)$", p)
                if m:
                    st = srv.app.chats
                    cid, act = m.group(1), m.group(2)
                    if act == "delete":
                        st.delete(cid)
                    elif act == "undo":
                        st.undo_delete(cid)
                    else:
                        ch = {k: b[k] for k in ("title", "folder_id", "pinned", "archived") if k in b}
                        st.update(cid, **ch)
                    srv.app.emit("chats_changed")
                    return self._send(200, {"ok": True})
                if p == "/api/folders":
                    f = srv.app.chats.folder_add(str(b.get("name", "")))
                    srv.app.emit("chats_changed")
                    return self._send(200, f)
                m = re.match(r"^/api/folders/(\w+)/(rename|delete|undo)$", p)
                if m:
                    st = srv.app.chats
                    fid, act = m.group(1), m.group(2)
                    if act == "rename":
                        st.folder_rename(fid, str(b.get("name", "")))
                    elif act == "delete":
                        st.folder_delete(fid)
                    else:
                        st.folder_undo(fid)
                    srv.app.emit("chats_changed")
                    return self._send(200, {"ok": True})
                if p == "/api/customers":
                    rec = srv.clean_customer(b)
                    if not rec["name"]:
                        return self._send(400, {"error": "Name is required"})
                    if b.get("id"):
                        out = srv.app.customers.update(b["id"], **rec)
                    else:
                        rec["status"] = "lead"
                        out = srv.app.customers.add(rec)
                    srv.app.emit("data_changed")
                    return self._send(200, out)
                m = re.match(r"^/api/(customers|events)/([\w]+)/(delete|undo)$", p)
                if m:
                    store = srv.app.customers if m.group(1) == "customers" else srv.app.events
                    (store.delete if m.group(3) == "delete" else store.undo_delete)(m.group(2))
                    srv.app.emit("data_changed")
                    return self._send(200, {"ok": True})
                if p == "/api/events":
                    title = str(b.get("title", "")).strip()
                    d, _ = features.parse_date(str(b.get("date", "")))
                    if not title or not d:
                        return self._send(400, {"error": "Title and a valid date are needed"})
                    out = srv.app.events.add({"title": title, "date": d.isoformat(),
                                              "venue": str(b.get("venue", "")).strip()})
                    srv.app.emit("data_changed")
                    return self._send(200, out)
                return self._send(404, {"error": "not found"})

        self.httpd = ThreadingHTTPServer(("0.0.0.0", PORT), H)
        self.httpd.daemon_threads = True
        threading.Thread(target=self.httpd.serve_forever, daemon=True, name="phone").start()

    # ------------------------------------------------------------ Claude connector (local only)
    def local_call(self, name, b):
        app = self.app
        try:
            if name == "customers":
                q = str(b.get("query", ""))
                res = app.customers.search(q, limit=20) if q else sorted(
                    app.customers.active(), key=lambda c: c.get("created", ""), reverse=True)[:20]
                return {"customers": res}
            if name == "customer_add":
                rec = self.clean_customer(b)
                if not rec["name"]:
                    return {"error": "name is required"}
                rec["status"] = "lead"
                out = app.customers.add(rec)
                app.emit("data_changed")
                return {"saved": out}
            if name == "events":
                evs = app.events.all_upcoming(app.customers, days=int(b.get("days", 60) or 60))
                return {"events": [{k: v for k, v in e.items() if k != "d"} for e in evs]}
            if name == "event_add":
                d, _ = features.parse_date(str(b.get("date", "")))
                if not b.get("title") or not d:
                    return {"error": "title and a valid date are needed"}
                out = app.events.add({"title": str(b["title"]), "date": d.isoformat(), "venue": str(b.get("venue", ""))})
                app.emit("data_changed")
                return {"saved": out}
            if name == "chats":
                q = str(b.get("query", ""))
                return {"chats": app.chats.search(q) if q else app.chats.listing()[:30],
                        "folders": app.chats.folder_list()}
            if name == "chat_read":
                c = app.chats.get(str(b.get("id", "")))
                if not c:
                    return {"error": "chat not found"}
                return {"title": c["title"], "messages": [{"role": m["role"], "text": m["data"]}
                                                          for m in c["messages"][-80:]]}
            if name == "ask":
                text = str(b.get("text", "")).strip()
                if not text:
                    return {"error": "text is required"}
                cid = b.get("chat") or None
                if not cid or not app.chats.get(cid):
                    c = app.chats.new()
                    app.chats.update(c["id"], title="From Claude: " + chats_title(text))
                    cid = c["id"]
                before = len(app.chats.get(cid)["messages"])
                app.submit(text=text, silent=not b.get("speak", False), chat_id=cid)
                deadline = time.time() + float(b.get("timeout", 180))
                while time.time() < deadline:
                    time.sleep(0.5)
                    c = app.chats.get(cid)
                    new = c["messages"][before:] if c else []
                    if any(m["role"] == "jarvis" for m in new) and app.state != "busy":
                        return {"chat": cid, "answer": "\n".join(str(m["data"]) for m in new
                                                                   if m["role"] in ("jarvis", "sys", "files"))}
                return {"chat": cid, "answer": "Lalitha is still working on it; check this chat later."}
            if name == "speak":
                app.speaker.say(str(b.get("text", ""))[:1000], wait=False, force=True)
                return {"ok": True}
            if name == "status":
                return {"name": app.name, "version": self.version, "state": app.state,
                        "customers": len(app.customers.active()), "chats": len(app.chats.listing())}
        except Exception as e:
            return {"error": str(e)}
        return {"error": "unknown tool"}

    def echo_page(self):
        """Big-type dashboard for an Echo Show / TV browser. Refreshes every minute."""
        import datetime as dt
        import html
        app = self.app
        now = dt.datetime.now()
        evs = app.events.all_upcoming(app.customers, days=30)[:5]
        ex = app.hud_extras() if hasattr(app, "hud_extras") else {}
        w = getattr(app, "_weather_line", (0, ""))[1]
        ev_html = "".join(f"<li><b>{html.escape(features.friendly_date(e['d']))}</b> {html.escape(e['title'])}</li>"
                          for e in evs) or "<li>No events in the next 30 days</li>"
        rem = "".join(f"<li>{html.escape(r)}</li>" for r in ex.get("reminders", [])) or "<li>None</li>"
        tick = " &nbsp;◆&nbsp; ".join(html.escape(x) for x in ex.get("ticker", [])[:8])
        return f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="refresh" content="60"><title>{html.escape(app.name)}</title><style>
body{{margin:0;background:#02060d;color:#e6f6ff;font-family:-apple-system,"Segoe UI",sans-serif;height:100vh;overflow:hidden}}
.w{{display:flex;gap:5vw;padding:6vh 5vw}}.l{{flex:1}}.r{{flex:1}}h1{{font-size:14vh;margin:0;font-weight:700}}
.d{{color:#22d3ee;font-size:4vh;letter-spacing:.2em}}.s{{color:#9cc7dd;font-size:3vh;margin-top:2vh}}
h2{{color:#22d3ee;font-size:3.2vh;letter-spacing:.2em;margin:0 0 1vh}}ul{{list-style:none;padding:0;margin:0 0 4vh;font-size:3.4vh}}
li{{margin:1vh 0}}b{{color:#22d3ee;font-weight:600;margin-right:.6em}}.t{{position:fixed;bottom:3vh;left:5vw;right:5vw;color:#22d3ee;
font-size:2.6vh;white-space:nowrap;overflow:hidden;border-top:1px solid #0e3a4a;padding-top:1.5vh}}</style></head><body>
<div class="w"><div class="l"><h1>{now.strftime('%I:%M').lstrip('0')}</h1><div class="d">{now.strftime('%A %d %B').upper()}</div>
<div class="s">{html.escape(w)}</div></div><div class="r"><h2>UPCOMING</h2><ul>{ev_html}</ul><h2>REMINDERS</h2><ul>{rem}</ul></div></div>
<div class="t">{tick}</div></body></html>"""

    @staticmethod
    def clean_customer(b):
        d = None
        if b.get("date"):
            d, _ = features.parse_date(str(b["date"]))
        phone = re.sub(r"\D", "", str(b.get("phone", "")))[-10:]
        return {"name": str(b.get("name", "")).strip()[:60], "phone": phone,
                "event": str(b.get("event", "")).strip()[:40], "date": d.isoformat() if d else "",
                "venue": str(b.get("venue", "")).strip()[:60], "notes": str(b.get("notes", "")).strip()[:2000]}

    _icons = {}

    def icon_png(self, size):
        if size not in self._icons:
            import io
            import sys
            mod = sys.modules.get("__main__")
            make = getattr(mod, "make_icon", None)
            if make is None:
                import jarvis
                make = jarvis.make_icon
            from PIL import Image
            img = make((34, 211, 238), size=max(64, min(size, 1024)))
            bg = Image.new("RGBA", img.size, (6, 13, 26, 255))
            bg.alpha_composite(img)
            buf = io.BytesIO()
            bg.convert("RGB").save(buf, format="PNG")
            self._icons[size] = buf.getvalue()
        return self._icons[size]

    def file_link(self, path):
        return "/api/file?path=" + urllib.parse.quote(str(path))
