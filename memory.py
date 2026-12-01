"""
Lalitha's long-term memory (all on this PC):
  - facts: short lasting facts you told her or she learned from chats (rates, suppliers, people, preferences)
  - recall: finds related parts of your OTHER saved chats and uses them in the current reply
Search uses the free offline 'nomic-embed-text' model in Ollama (meaning-based), with a keyword fallback.
"""
import datetime as dt
import json
import re
import threading
import uuid
from pathlib import Path

import numpy as np


def now_iso():
    return dt.datetime.now().isoformat(timespec="seconds")


def _words(t):
    return set(w for w in re.findall(r"[a-z0-9ఀ-౿]+", (t or "").lower()) if len(w) > 2)


STOP = {"the", "and", "for", "you", "your", "what", "how", "can", "with", "this", "that", "are", "was", "have",
        "please", "tell", "give", "about", "from", "will", "jarvis", "lalitha", "hey", "make", "need", "want"}


class Memory:
    def __init__(self, data_dir, embed_fn, log=print):
        self.dir = Path(data_dir)
        self.embed_fn = embed_fn          # list[str] -> list[vector]
        self.log = log
        self.lock = threading.RLock()
        self.path = self.dir / "memory.json"
        try:
            self.facts = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            self.facts = []
        # vectors for facts and chat pairs: key -> vector
        self.vec_path = self.dir / "memory_vectors.npz"
        self.vecs = {}
        try:
            z = np.load(self.vec_path, allow_pickle=False)
            keys = list(z["keys"])
            for k, v in zip(keys, z["vecs"]):
                self.vecs[str(k)] = v
        except Exception:
            pass
        self.pairs = {}  # key -> {"chat","title","q","a","ts"}
        self.dirty = False
        self.embed_ok = True

    # ------------------------------------------------------------ storage
    def save(self):
        with self.lock:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.facts, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(self.path)

    def save_vecs(self):
        with self.lock:
            if not self.vecs:
                return
            keys = list(self.vecs)
            arr = np.stack([self.vecs[k] for k in keys]).astype(np.float32)
            tmp = self.vec_path.with_name("memory_vectors_tmp.npz")
            np.savez(tmp, keys=np.array(keys), vecs=arr)
            tmp.replace(self.vec_path)
            self.dirty = False

    def active(self):
        return [f for f in self.facts if not f.get("deleted_at")]

    # ------------------------------------------------------------ embeddings
    def _embed(self, texts, query=False):
        if not self.embed_ok:
            return None
        try:
            pre = "search_query: " if query else "search_document: "
            v = np.array(self.embed_fn([pre + t for t in texts]), dtype=np.float32)
            v /= (np.linalg.norm(v, axis=1, keepdims=True) + 1e-9)
            return v
        except Exception as e:
            self.log("memory embed failed (keyword search used):", e)
            self.embed_ok = False
            return None

    def _ensure(self, items, limit=None):
        """items: list of (key, text). Embed the ones without a vector (at most `limit` now)."""
        todo = [(k, t) for k, t in items if k not in self.vecs]
        if limit is not None:
            todo = todo[-limit:]
        for i in range(0, len(todo), 16):
            part = todo[i:i + 16]
            v = self._embed([t for _, t in part])
            if v is None:
                return
            with self.lock:
                for (k, _), vec in zip(part, v):
                    self.vecs[k] = vec
                self.dirty = True

    # ------------------------------------------------------------ facts
    def add(self, text, source="you", chat_id=None):
        text = re.sub(r"\s+", " ", text).strip(" .")
        if len(text) < 3:
            return None
        text = text[0].upper() + text[1:]
        dup = self.similar_fact(text, 0.92)
        with self.lock:
            if dup:
                dup["text"], dup["updated"] = text, now_iso()
                if source == "you":
                    dup["source"] = "you"
                self.vecs.pop("f:" + dup["id"], None)
                self.save()
                return dup
            f = {"id": uuid.uuid4().hex[:10], "text": text, "source": source, "chat": chat_id,
                 "created": now_iso(), "updated": now_iso()}
            self.facts.append(f)
            self.save()
            return f

    def edit(self, fid, text):
        with self.lock:
            for f in self.facts:
                if f["id"] == fid:
                    f["text"], f["updated"], f["source"] = text.strip(), now_iso(), "you"
                    self.vecs.pop("f:" + fid, None)
                    self.save()
                    return f

    def delete(self, fid):
        with self.lock:
            for f in self.facts:
                if f["id"] == fid:
                    f["deleted_at"] = now_iso()
                    self.save()
                    return f

    def undo(self, fid):
        with self.lock:
            for f in self.facts:
                if f["id"] == fid:
                    f.pop("deleted_at", None)
                    self.save()
                    return f

    def purge_old(self, days=30):
        cut = (dt.datetime.now() - dt.timedelta(days=days)).isoformat()
        with self.lock:
            n = len(self.facts)
            self.facts = [f for f in self.facts if not f.get("deleted_at") or f["deleted_at"] > cut]
            if len(self.facts) != n:
                self.save()

    def similar_fact(self, text, threshold=0.75):
        facts = self.active()
        if not facts:
            return None
        best = self.rank_facts(text, k=1, min_score=threshold)
        return best[0][1] if best else None

    def rank_facts(self, query, k=5, min_score=0.5):
        facts = self.active()
        if not facts:
            return []
        self._ensure([("f:" + f["id"], f["text"]) for f in facts], limit=64)
        qv = self._embed([query], query=True)
        out = []
        if qv is not None and all(("f:" + f["id"]) in self.vecs for f in facts):
            for f in facts:
                out.append((float(self.vecs["f:" + f["id"]] @ qv[0]), f))
        else:
            qw = _words(query) - STOP
            for f in facts:
                fw = _words(f["text"])
                s = len(qw & fw) / (len(qw) + 1e-9) if qw else 0
                out.append((s * 0.9, f))
        out.sort(key=lambda x: -x[0])
        return [(s, f) for s, f in out[:k] if s >= min_score]

    def find_for_forget(self, text):
        r = self.rank_facts(text, k=1, min_score=0.35)
        return r[0][1] if r else None

    # ------------------------------------------------------------ other chats
    def index_chats(self, chat_store):
        """Collect question/answer pairs from saved chats (cheap); vectors are made lazily."""
        pairs = {}
        for c in list(chat_store.chats.values()):
            if c.get("deleted_at"):
                continue
            msgs = c["messages"]
            for i, m in enumerate(msgs):
                if m["role"] != "you":
                    continue
                ans = next((x for x in msgs[i + 1:i + 4] if x["role"] == "jarvis"), None)
                if not ans:
                    continue
                key = f"c:{c['id']}:{i}"
                pairs[key] = {"chat": c["id"], "title": c["title"], "q": str(m["data"])[:500],
                              "a": str(ans["data"])[:800], "ts": m.get("ts", "")}
        self.pairs = pairs

    def recall(self, query, current_chat, k=3, min_score=0.55):
        cands = {k_: p for k_, p in self.pairs.items() if p["chat"] != current_chat}
        if not cands:
            return []
        self._ensure([(k_, p["q"] + "\n" + p["a"]) for k_, p in cands.items()], limit=24)
        qv = self._embed([query], query=True)
        scored = []
        if qv is not None:
            qw = _words(query) - STOP
            for k_, p in cands.items():
                if k_ in self.vecs:
                    scored.append((float(self.vecs[k_] @ qv[0]), p))
                elif qw:  # not embedded yet: keyword match
                    pw = _words(p["q"] + " " + p["a"])
                    scored.append((0.9 * len(qw & pw) / len(qw), p))
        else:
            qw = _words(query) - STOP
            for p in cands.values():
                pw = _words(p["q"] + " " + p["a"])
                s = len(qw & pw) / (len(qw) + 1e-9) if qw else 0
                scored.append((s * 0.9, p))
        scored.sort(key=lambda x: -x[0])
        out, seen = [], set()
        for s, p in scored:
            if s < min_score or (p["chat"], p["q"]) in seen:
                continue
            seen.add((p["chat"], p["q"]))
            out.append(p)
            if len(out) >= k:
                break
        return out

    def context_block(self, query, current_chat, use_chats=True):
        """Text added to the AI's instructions: remembered facts + related earlier conversations."""
        parts = []
        facts = self.rank_facts(query, k=6)
        if facts:
            parts.append("Things you remember about the user (use them when relevant):\n" +
                         "\n".join(f"- {f['text']}" for _, f in facts))
        rec = self.recall(query, current_chat) if use_chats else []
        if rec:
            lines = []
            for p in rec:
                when = (p["ts"] or "")[:10]
                lines.append(f"[{when}, chat \"{p['title']}\"] User asked: {p['q'][:300]}\n"
                             f"  You answered: {p['a'][:500]}")
            parts.append("Related parts of EARLIER conversations (you may refer to them, e.g. 'as we "
                         "discussed on ...'):\n" + "\n".join(lines))
        return "\n\n".join(parts), rec

    # ------------------------------------------------------------ learning
    @staticmethod
    def extraction_prompt(conversation, known):
        return ("From this conversation between the user (a business owner) and his assistant, list NEW lasting "
                "facts worth remembering for future chats: his rates/prices, suppliers, staff, customers' standing "
                "preferences, business decisions, personal preferences about how he wants things done. "
                "Do NOT include temporary things (today's tasks, one-time questions, greetings), passwords, "
                "bank/card numbers or ID numbers. Each fact max 20 words, in English, self-contained.\n"
                f"Already known (don't repeat):\n{known}\n\n"
                'Reply ONLY as JSON: {"facts": ["...", "..."]} (empty list if nothing new).\n\n'
                f"CONVERSATION:\n{conversation}")
