"""
Saved conversations for Lalitha, organised in folders (like Claude's chat list).
Every chat is a JSON file in data/chats/. Nothing is ever lost on restart.
Deleted chats/folders are kept 30 days (can be undone), archived chats are kept forever.
"""
import datetime as dt
import json
import re
import threading
import uuid
from pathlib import Path


def now_iso():
    return dt.datetime.now().isoformat(timespec="seconds")


def make_title(text):
    t = re.sub(r"^\W*((hey|ok|okay|hello)\s+)?(jarvis|lalitha)\W*", "", text.strip(), flags=re.I)
    t = re.sub(r"\s+", " ", t).strip(" .?!,")
    if not t:
        return "New chat"
    first = re.split(r"(?<=[.?!])\s", t)[0]
    words = first.split()
    title = " ".join(words[:7])
    if len(title) > 42:
        title = title[:40].rstrip() + "..."
    elif len(words) > 7:
        title += "..."
    return title[0].upper() + title[1:]


class ChatStore:
    def __init__(self, folder):
        self.dir = Path(folder)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.chats = {}
        for p in self.dir.glob("chat_*.json"):
            try:
                c = json.loads(p.read_text(encoding="utf-8"))
                self.chats[c["id"]] = c
            except Exception:
                pass
        self.folders_path = self.dir / "folders.json"
        try:
            self.folders = json.loads(self.folders_path.read_text(encoding="utf-8"))
        except Exception:
            self.folders = []
        self.purge_old()

    def refresh(self):
        """Pick up chats added/changed by another computer sharing this folder."""
        with self.lock:
            for p in self.dir.glob("chat_*.json"):
                cid = p.stem[5:]
                try:
                    m = p.stat().st_mtime
                    c = self.chats.get(cid)
                    if c is None or m > c.get("_m", 0) + 1:
                        nc = json.loads(p.read_text(encoding="utf-8"))
                        nc["_m"] = m
                        self.chats[cid] = nc
                except Exception:
                    pass

    # ------------------------------------------------------------ saving
    def _save(self, c):
        p = self.dir / f"chat_{c['id']}.json"
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps({k: v for k, v in c.items() if k != "_m"}, ensure_ascii=False, default=str),
                       encoding="utf-8")
        tmp.replace(p)
        try:
            c["_m"] = p.stat().st_mtime
        except OSError:
            pass

    def _save_folders(self):
        tmp = self.folders_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.folders, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.folders_path)

    def purge_old(self, days=30):
        cut = (dt.datetime.now() - dt.timedelta(days=days)).isoformat()
        with self.lock:
            for cid, c in list(self.chats.items()):
                if c.get("deleted_at") and c["deleted_at"] < cut:
                    self.chats.pop(cid)
                    try:
                        (self.dir / f"chat_{cid}.json").unlink()
                    except OSError:
                        pass
            before = len(self.folders)
            self.folders = [f for f in self.folders if not f.get("deleted_at") or f["deleted_at"] > cut]
            if len(self.folders) != before:
                self._save_folders()

    # ------------------------------------------------------------ chats
    def new(self, folder_id=None):
        with self.lock:
            c = {"id": uuid.uuid4().hex[:10], "title": "New chat", "auto_title": True, "folder_id": folder_id,
                 "pinned": False, "archived": False, "created": now_iso(), "updated": now_iso(), "messages": []}
            self.chats[c["id"]] = c
            self._save(c)
            return c

    def get(self, cid):
        c = self.chats.get(cid)
        return c if c and not c.get("deleted_at") else None

    def add_message(self, cid, role, data, engine=None):
        with self.lock:
            c = self.get(cid)
            if not c:
                return None
            m = {"role": role, "data": data, "ts": now_iso()}
            if engine:
                m["engine"] = engine
            c["messages"].append(m)
            c["updated"] = m["ts"]
            if role == "you" and c.get("auto_title", True) and \
                    sum(1 for x in c["messages"] if x["role"] == "you") == 1:
                c["title"] = make_title(str(data))
            self._save(c)
            return m

    def update(self, cid, **changes):
        with self.lock:
            c = self.chats.get(cid)
            if not c:
                return None
            if "title" in changes:
                changes["title"] = (str(changes["title"]).strip() or "New chat")[:60]
                changes["auto_title"] = False
            c.update(changes)
            self._save(c)
            return c

    def delete(self, cid):
        return self.update(cid, deleted_at=now_iso())

    def undo_delete(self, cid):
        with self.lock:
            c = self.chats.get(cid)
            if c:
                c.pop("deleted_at", None)
                self._save(c)
            return c

    def meta(self, c):
        last = next((m for m in reversed(c["messages"]) if m["role"] in ("you", "jarvis")), None)
        prev = ""
        if last:
            prev = str(last["data"]).replace("\n", " ")[:80]
        return {k: c.get(k) for k in ("id", "title", "folder_id", "pinned", "archived", "created", "updated")} | \
            {"count": len(c["messages"]), "preview": prev}

    def listing(self, archived=False):
        with self.lock:
            items = [self.meta(c) for c in self.chats.values()
                     if not c.get("deleted_at") and bool(c.get("archived")) == archived and c["messages"]]
        items.sort(key=lambda m: (not m["pinned"], m["updated"] or ""), reverse=False)
        pinned = sorted([m for m in items if m["pinned"]], key=lambda m: m["updated"], reverse=True)
        rest = sorted([m for m in items if not m["pinned"]], key=lambda m: m["updated"], reverse=True)
        return pinned + rest

    def search(self, q, limit=30):
        words = [w for w in re.findall(r"\w+", q.lower()) if len(w) > 1]
        if not words:
            return []
        out = []
        with self.lock:
            for c in self.chats.values():
                if c.get("deleted_at") or not c["messages"]:
                    continue
                title = c["title"].lower()
                body = " ".join(str(m["data"]) for m in c["messages"] if m["role"] in ("you", "jarvis")).lower()
                if all(w in title or w in body for w in words):
                    score = sum(3 for w in words if w in title) + sum(1 for w in words if w in body)
                    i = body.find(words[0])
                    snip = body[max(0, i - 30): i + 70].replace("\n", " ") if i >= 0 else ""
                    m = self.meta(c)
                    m["snippet"] = ("..." if i > 30 else "") + snip
                    out.append((score, m["updated"], m))
        out.sort(key=lambda x: (x[0], x[1] or ""), reverse=True)
        return [m for _, _, m in out[:limit]]

    def context(self, cid, n=8):
        """Last messages as AI chat history (excluding the newest question)."""
        c = self.get(cid)
        if not c:
            return []
        msgs = [m for m in c["messages"] if m["role"] in ("you", "jarvis")]
        if msgs and msgs[-1]["role"] == "you":
            msgs = msgs[:-1]
        out = []
        for m in msgs[-n:]:
            out.append({"role": "user" if m["role"] == "you" else "assistant", "content": str(m["data"])[:2000]})
        return out

    # ------------------------------------------------------------ folders
    def folder_list(self):
        return [f for f in self.folders if not f.get("deleted_at")]

    def folder_add(self, name):
        with self.lock:
            f = {"id": uuid.uuid4().hex[:8], "name": (name.strip() or "New folder")[:40], "created": now_iso()}
            self.folders.append(f)
            self._save_folders()
            return f

    def folder_rename(self, fid, name):
        with self.lock:
            for f in self.folders:
                if f["id"] == fid:
                    f["name"] = (name.strip() or f["name"])[:40]
                    self._save_folders()
                    return f

    def folder_delete(self, fid):
        """Folder goes away; its chats move to 'No folder' (never deleted with it)."""
        with self.lock:
            moved = []
            for c in self.chats.values():
                if c.get("folder_id") == fid:
                    c["folder_id"] = None
                    c["_from_folder"] = fid
                    self._save(c)
                    moved.append(c["id"])
            for f in self.folders:
                if f["id"] == fid:
                    f["deleted_at"] = now_iso()
                    f["moved"] = moved
            self._save_folders()
            return moved

    def folder_undo(self, fid):
        with self.lock:
            for f in self.folders:
                if f["id"] == fid:
                    f.pop("deleted_at", None)
                    for cid in f.pop("moved", []):
                        c = self.chats.get(cid)
                        if c:
                            c["folder_id"] = fid
                            c.pop("_from_folder", None)
                            self._save(c)
            self._save_folders()

    def folder_name(self, fid):
        return next((f["name"] for f in self.folder_list() if f["id"] == fid), None)
