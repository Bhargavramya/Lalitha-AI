"""
Lalitha Local Share inside the assistant: speaks the open LocalSend v2 protocol, so this PC/Mac appears
as a device in your Lalitha Local Share (or any LocalSend) app on Android, Windows and Mac - and can send to them.
iPhone (no app): files go through the Lalitha phone app instead (see phone.py).
Everything stays on your Wi-Fi.
"""
import datetime as dt
import hashlib
import json
import os
import platform
import secrets
import socket
import ssl
import struct
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

GROUP, PORT = "224.0.0.167", 53317
API = "/api/localsend/v2"
LOG = print


def make_cert(cert_path, key_path):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Lalitha Local Share")])
    now = dt.datetime.now(dt.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - dt.timedelta(days=1))
            .not_valid_after(now + dt.timedelta(days=3650)).sign(key, hashes.SHA256()))
    Path(cert_path).write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    Path(key_path).write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL,
                                                 serialization.NoEncryption()))


def cert_fingerprint(cert_path):
    from cryptography import x509
    from cryptography.hazmat.primitives import serialization
    c = x509.load_pem_x509_certificate(Path(cert_path).read_bytes())
    return hashlib.sha256(c.public_bytes(serialization.Encoding.DER)).hexdigest().upper()


class LocalShare:
    def __init__(self, app, data_dir, log=print):
        global LOG
        LOG = log
        self.app = app
        self.data = Path(data_dir)
        self.devices = {}          # fingerprint -> info (+ ip, seen)
        self.sessions = {}         # sessionId -> {files: {fid: {meta, token, path}}, sender, done}
        self.lock = threading.Lock()
        self.port = PORT
        self.alias = app.cfg.get("share_name") or f"{app.name} {'Mac' if platform.system() == 'Darwin' else 'PC'}"
        self.cert, self.key = self.data / "localshare_cert.pem", self.data / "localshare_key.pem"
        if not self.cert.exists() or not self.key.exists():
            make_cert(self.cert, self.key)
        self.fingerprint = cert_fingerprint(self.cert)
        self.received_dir = Path(os.path.expanduser(app.cfg.get("received_folder") or
                                                    str(Path.home() / "Downloads" / "Lalitha Received")))

    def info(self, with_port=True):
        d = {"alias": self.alias, "version": "2.1", "deviceModel": "macOS" if platform.system() == "Darwin" else "Windows",
             "deviceType": "desktop", "fingerprint": self.fingerprint, "download": False}
        if with_port:
            d.update({"port": self.port, "protocol": "https"})
        return d

    # ------------------------------------------------------------------ start
    def start(self):
        share = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _send(self, code, obj=None):
                body = b"" if obj is None else json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if body:
                    self.wfile.write(body)

            def do_GET(self):
                u = urllib.parse.urlparse(self.path)
                if u.path == API + "/info":
                    return self._send(200, share.info(False))
                self._send(404)

            def do_POST(self):
                u = urllib.parse.urlparse(self.path)
                q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
                ip = self.client_address[0]
                try:
                    if u.path == API + "/register":
                        body = self._json()
                        share.remember(body, ip)
                        return self._send(200, share.info(False))
                    if u.path == API + "/prepare-upload":
                        code, out = share.prepare(self._json(), ip)
                        return self._send(code, out)
                    if u.path == API + "/upload":
                        code = share.receive(q, self, ip)
                        return self._send(code)
                    if u.path == API + "/cancel":
                        share.sessions.pop(q.get("sessionId", ""), None)
                        return self._send(200)
                except Exception as e:
                    LOG("local share", e)
                    return self._send(500, {"message": str(e)[:100]})
                self._send(404)

            def _json(self):
                n = int(self.headers.get("Content-Length") or 0)
                return json.loads(self.rfile.read(n) or b"{}") if 0 < n < 5_000_000 else {}

        for port in (PORT, PORT + 1, PORT + 2):
            try:
                self.httpd = ThreadingHTTPServer(("0.0.0.0", port), H)
                self.port = port
                break
            except OSError:
                continue
        else:
            raise RuntimeError("no free port for Local Share")
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(str(self.cert), str(self.key))
        self.httpd.socket = ctx.wrap_socket(self.httpd.socket, server_side=True)
        self.httpd.daemon_threads = True
        threading.Thread(target=self.httpd.serve_forever, daemon=True, name="localshare").start()
        threading.Thread(target=self.multicast_loop, daemon=True, name="localshare-udp").start()
        LOG(f"Local Share ready as '{self.alias}' on port {self.port}")
        self.announce()

    # ------------------------------------------------------------------ discovery
    def udp_socket(self):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
        except (AttributeError, OSError):
            pass
        s.bind(("", PORT))
        s.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, struct.pack("4sl", socket.inet_aton(GROUP), socket.INADDR_ANY))
        return s

    def multicast_loop(self):
        try:
            s = self.udp_socket()
        except OSError as e:
            LOG("Local Share discovery off:", e)
            return
        while True:
            try:
                data, (ip, _) = s.recvfrom(65535)
                msg = json.loads(data.decode("utf-8", "ignore"))
                if msg.get("fingerprint") == self.fingerprint:
                    continue
                self.remember(msg, ip)
                if msg.get("announce") or msg.get("announcement"):
                    threading.Thread(target=self.register_with, args=(msg, ip), daemon=True).start()
            except Exception:
                time.sleep(0.2)

    def announce(self):
        msg = dict(self.info(), announce=True, announcement=True)
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
            s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
            for _ in range(2):
                s.sendto(json.dumps(msg).encode(), (GROUP, PORT))
                time.sleep(0.1)
            s.close()
        except OSError as e:
            LOG("announce", e)

    def register_with(self, msg, ip):
        import requests
        proto, port = msg.get("protocol", "https"), msg.get("port", PORT)
        try:
            requests.post(f"{proto}://{ip}:{port}{API}/register", json=self.info(), timeout=4, verify=False)
        except Exception:
            try:     # fallback: answer by multicast
                s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
                s.sendto(json.dumps(dict(self.info(), announce=False, announcement=False)).encode(), (GROUP, PORT))
                s.close()
            except OSError:
                pass

    def remember(self, info, ip):
        fp = info.get("fingerprint")
        if not fp or fp == self.fingerprint:
            return
        with self.lock:
            self.devices[fp] = dict(info, ip=ip, seen=time.time(), port=info.get("port", PORT),
                                    protocol=info.get("protocol", "https"))

    def scan(self, wait=2.5):
        self.announce()
        time.sleep(wait)
        now = time.time()
        with self.lock:
            return [d for d in self.devices.values() if now - d["seen"] < 600]

    def find_device(self, name):
        devs = self.scan()
        if not devs:
            return None, devs
        n = (name or "").lower()
        if n and n not in ("phone", "mobile", "my phone", "my mobile", "android", "device", "pc", "laptop", "computer"):
            named = [d for d in devs if n in d.get("alias", "").lower() or n in (d.get("deviceModel") or "").lower()]
            if named:
                return named[0], devs
        want = "mobile" if any(w in n for w in ("phone", "mobile", "android")) or not n else \
            ("desktop" if any(w in n for w in ("pc", "laptop", "computer", "mac")) else None)
        typed = [d for d in devs if not want or d.get("deviceType") == want]
        typed.sort(key=lambda d: -d["seen"])
        return (typed[0] if typed else None), devs

    # ------------------------------------------------------------------ receiving
    def prepare(self, body, ip):
        info, files = body.get("info") or {}, body.get("files") or {}
        if not files:
            return 400, {"message": "no files"}
        self.remember(dict(info, port=info.get("port", PORT)), ip)
        sender = info.get("alias") or ip
        total = sum(int(f.get("size") or 0) for f in files.values())
        names = [f.get("fileName", "file") for f in files.values()]
        trusted = info.get("fingerprint") in (self.app.saved.get("share_trusted") or [])
        if not trusted:
            q = (f"{sender} wants to send you {len(files)} file{'s' if len(files) > 1 else ''}"
                 f" ({', '.join(names[:2])}{'...' if len(names) > 2 else ''}, {total / 1e6:.1f} MB). Accept?")
            if not self.app.confirm(q, timeout=60):
                return 403, {"message": "declined"}
            tr = self.app.saved.get("share_trusted") or []
            if info.get("fingerprint") and info["fingerprint"] not in tr:
                tr.append(info["fingerprint"])
                self.app.saved["share_trusted"] = tr[-20:]
                self.app.save_state()
        sid = secrets.token_hex(12)
        self.sessions[sid] = {"sender": sender, "files": {}, "left": len(files), "paths": []}
        out = {}
        for fid, meta in files.items():
            tok = secrets.token_hex(12)
            self.sessions[sid]["files"][fid] = {"meta": meta, "token": tok}
            out[fid] = tok
        return 200, {"sessionId": sid, "files": out}

    def safe_target(self, name):
        name = os.path.basename(str(name).replace("\\", "/")) or "file"
        name = "".join(c for c in name if c not in '<>:"|?*').strip(". ") or "file"
        self.received_dir.mkdir(parents=True, exist_ok=True)
        p = self.received_dir / name
        n = 1
        while p.exists():
            p = self.received_dir / f"{Path(name).stem} ({n}){Path(name).suffix}"
            n += 1
        return p

    def receive(self, q, handler, ip):
        s = self.sessions.get(q.get("sessionId", ""))
        if not s:
            return 403
        f = s["files"].get(q.get("fileId", ""))
        if not f or not secrets.compare_digest(f["token"], q.get("token", "")):
            return 403
        n = int(handler.headers.get("Content-Length") or 0)
        target = self.safe_target(f["meta"].get("fileName", "file"))
        tmp = target.with_name(target.name + ".part")
        left = n
        with open(tmp, "wb") as out:
            while left > 0:
                chunk = handler.rfile.read(min(1 << 20, left))
                if not chunk:
                    break
                out.write(chunk)
                left -= len(chunk)
        if left > 0:
            tmp.unlink(missing_ok=True)
            return 400
        tmp.replace(target)
        s["paths"].append(str(target))
        s["left"] -= 1
        if s["left"] <= 0:
            self.sessions.pop(q.get("sessionId"), None)
            self.app.files_received(s["sender"], s["paths"])
        return 200

    # ------------------------------------------------------------------ sending
    def send_files(self, device, paths, progress=None):
        import mimetypes
        import requests
        import urllib3
        urllib3.disable_warnings()
        base = f"{device.get('protocol', 'https')}://{device['ip']}:{device.get('port', PORT)}{API}"
        files = {}
        for i, p in enumerate(paths):
            p = Path(p)
            files[f"f{i}"] = {"id": f"f{i}", "fileName": p.name, "size": p.stat().st_size,
                              "fileType": mimetypes.guess_type(p.name)[0] or "application/octet-stream"}
        r = requests.post(base + "/prepare-upload", json={"info": self.info(), "files": files}, timeout=120, verify=False)
        if r.status_code == 204:
            return "done"
        if r.status_code == 403:
            return "declined"
        if r.status_code != 200:
            return f"error {r.status_code}"
        j = r.json()
        sid, toks = j["sessionId"], j["files"]
        for fid, tok in toks.items():
            p = Path(paths[int(fid[1:])])
            with open(p, "rb") as fh:
                rr = requests.post(base + "/upload", params={"sessionId": sid, "fileId": fid, "token": tok}, data=fh,
                                   timeout=3600, verify=False, headers={"Content-Type": "application/octet-stream"})
            if rr.status_code != 200:
                return f"error {rr.status_code}"
            if progress:
                progress(p.name)
        return "done"
