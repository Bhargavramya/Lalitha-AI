"""
Extra skills for Lalitha (offline assistant):
money/date helpers, calculator & GST, customers & leads, events, quotations,
file finder, system status, weather & news, morning briefing.
Pure-Python where possible so they are exact and fast.
"""
import ast
import csv
import datetime as dt
import json
import math
import operator
import os
import re
import socket
import string
import threading
import time
import uuid
from pathlib import Path

# ============================================================ money & dates
def inr(x, symbol=True):
    """Indian format: 13500 -> ₹13,500 ; 135000.5 -> ₹1,35,000.50"""
    neg = x < 0
    x = abs(round(float(x), 2))
    whole = int(x)
    paise = int(round((x - whole) * 100))
    s = str(whole)
    if len(s) > 3:
        tail = s[-3:]
        h = s[:-3]
        parts = []
        while len(h) > 2:
            parts.insert(0, h[-2:])
            h = h[:-2]
        if h:
            parts.insert(0, h)
        s = ",".join(parts) + "," + tail
    out = s + (f".{paise:02d}" if paise else "")
    return ("-" if neg else "") + ("₹" if symbol else "") + out


def num(x):
    """Plain number with Indian grouping, trims .0"""
    if abs(x - round(x)) < 1e-9:
        return inr(round(x), symbol=False)
    return inr(x, symbol=False) if abs(x) >= 1000 else f"{x:.2f}".rstrip("0").rstrip(".")


ONES = ["", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve",
        "Thirteen", "Fourteen", "Fifteen", "Sixteen", "Seventeen", "Eighteen", "Nineteen"]
TENS = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]


def _two(n):
    return ONES[n] if n < 20 else TENS[n // 10] + ("" if n % 10 == 0 else " " + ONES[n % 10])


def _three(n):
    h, r = divmod(n, 100)
    return ((ONES[h] + " Hundred" + (" " if r else "")) if h else "") + (_two(r) if r else "")


def words_inr(amount):
    """1,35,500 -> 'One Lakh Thirty Five Thousand Five Hundred Rupees Only'"""
    amount = round(float(amount), 2)
    n = int(amount)
    paise = int(round((amount - n) * 100))
    if n == 0:
        w = "Zero"
    else:
        parts = []
        for div, name in ((10000000, "Crore"), (100000, "Lakh"), (1000, "Thousand")):
            q, n = divmod(n, div)
            if q:
                parts.append((_three(q) if q < 1000 else words_inr(q).replace(" Rupees Only", "")) + " " + name)
        if n:
            parts.append(_three(n))
        w = " ".join(parts)
    w += " Rupees"
    if paise:
        w += " and " + _two(paise) + " Paise"
    return w + " Only"


def friendly_date(d, today=None):
    """Today / Tomorrow / Fri 23 Oct (adds year if not this year)."""
    today = today or dt.date.today()
    if isinstance(d, dt.datetime):
        d = d.date()
    if d == today:
        return "Today"
    if d == today + dt.timedelta(days=1):
        return "Tomorrow"
    if d == today - dt.timedelta(days=1):
        return "Yesterday"
    s = f"{d:%a} {d.day} {d:%b}"
    return s if d.year == today.year else f"{s} {d.year}"


def days_word(n):
    if n == 0:
        return "today"
    if n == 1:
        return "tomorrow"
    if n < 0:
        return f"{-n} days ago"
    return f"in {n} days"


MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
MONTH_RE = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


def parse_date(text, today=None):
    """Find a date in text. Returns (date, matched_text) or (None, None)."""
    today = today or dt.date.today()
    t = text.lower()

    def fix_year(d, explicit):
        if not explicit and d < today:
            try:
                return d.replace(year=d.year + 1)
            except ValueError:
                return d
        return d

    m = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?" + MONTH_RE + r"(?:,?\s+(\d{4}))?\b", t)
    if m:
        try:
            d = dt.date(int(m.group(3) or today.year), MONTHS[m.group(2)[:3]], int(m.group(1)))
            return fix_year(d, bool(m.group(3))), m.group(0)
        except ValueError:
            pass
    m = re.search(r"\b" + MONTH_RE + r"\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(\d{4}))?\b", t)
    if m:
        try:
            d = dt.date(int(m.group(3) or today.year), MONTHS[m.group(1)[:3]], int(m.group(2)))
            return fix_year(d, bool(m.group(3))), m.group(0)
        except ValueError:
            pass
    m = re.search(r"\b(\d{1,2})[/.-](\d{1,2})(?:[/.-](\d{2,4}))?\b", t)
    if m and int(m.group(2)) <= 12:
        y = m.group(3)
        y = int(y) + (2000 if y and len(y) == 2 else 0) if y else today.year
        try:
            d = dt.date(y, int(m.group(2)), int(m.group(1)))
            return fix_year(d, bool(m.group(3))), m.group(0)
        except ValueError:
            pass
    m = re.search(r"\bday after tomorrow\b", t)
    if m:
        return today + dt.timedelta(days=2), m.group(0)
    m = re.search(r"\btomorrow\b", t)
    if m:
        return today + dt.timedelta(days=1), m.group(0)
    m = re.search(r"\btoday\b", t)
    if m:
        return today, m.group(0)
    m = re.search(r"\b(?:(next|this|on|coming)\s+)?(" + "|".join(WEEKDAYS) + r")\b", t)
    if m:
        wd = WEEKDAYS.index(m.group(2))
        delta = (wd - today.weekday()) % 7
        if delta == 0 or m.group(1) == "next":
            delta = delta or 7
        return today + dt.timedelta(days=delta), m.group(0)
    return None, None


# ============================================================ amounts in speech
def normalize_amounts(t):
    t = t.replace("₹", " rs ")
    t = re.sub(r"(\d),(\d)", r"\1\2", t)
    t = re.sub(r"(\d),(\d)", r"\1\2", t)
    t = re.sub(r"(\d+(?:\.\d+)?)\s*(?:lakhs?|lacs?|lakh)\b", lambda m: str(float(m.group(1)) * 100000).rstrip("0").rstrip("."), t)
    t = re.sub(r"(\d+(?:\.\d+)?)\s*(?:crores?)\b", lambda m: str(float(m.group(1)) * 10000000).rstrip("0").rstrip("."), t)
    t = re.sub(r"(\d+(?:\.\d+)?)\s*(?:thousand|k)\b", lambda m: str(float(m.group(1)) * 1000).rstrip("0").rstrip("."), t)
    return t


# ============================================================ calculator & GST
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.Pow: operator.pow, ast.USub: operator.neg, ast.UAdd: operator.pos, ast.Mod: operator.mod}


def safe_eval(expr):
    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return n.value
        if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
            if isinstance(n.op, ast.Pow) and abs(ev(n.right)) > 10:
                raise ValueError("too big")
            return _OPS[type(n.op)](ev(n.left), ev(n.right))
        if isinstance(n, ast.UnaryOp) and type(n.op) in _OPS:
            return _OPS[type(n.op)](ev(n.operand))
        raise ValueError("bad expression")
    return ev(ast.parse(expr, mode="eval"))


def calculate(text, gst_default=18):
    """Return a spoken/typed answer for maths & GST questions, or None if not maths."""
    t = normalize_amounts(text.lower())
    t = t.replace("per cent", "percent").replace("%", " percent")
    N = r"(\d+(?:\.\d+)?)"
    money = bool(re.search(r"\b(gst|rs|rupees|price|cost|amount|total|bill)\b", t))
    # GST included -> remove
    m = re.search(r"\b(?:remove|exclude|without|minus|inclusive|included|including|reverse|back ?calculate)\b.{0,25}?gst\b.{0,25}?" + N, t) \
        or re.search(N + r"\s*(?:rs|rupees)?\s*(?:is\s+)?(?:inclusive of|including|with|incl)\s+(?:" + N + r"\s*percent\s*)?gst", t)
    if m and re.search(r"\b(remove|exclude|without|inclusive|included|including|reverse|back|incl)\b", t):
        nums = [float(x) for x in re.findall(N, t)]
        rate = next((x for x in nums if x in (3, 5, 12, 18, 28)), gst_default)
        total = max(nums)
        base = total / (1 + rate / 100)
        return (f"{inr(total)} including {num(rate)}% GST = {inr(base)} before GST "
                f"+ {inr(total - base)} GST.")
    # GST add
    m = re.search(r"(?:" + N + r"\s*percent\s*)?gst\s+(?:on|for|of)\s+(?:rs\s*)?" + N, t) or \
        re.search(r"(?:rs\s*)?" + N + r"\s*(?:rs|rupees)?\s*(?:plus|\+|with|add|and)\s*(?:" + N + r"\s*percent\s*)?gst", t)
    if m:
        g = [x for x in m.groups() if x is not None]
        if re.search(r"gst\s+(?:on|for|of)", m.group(0)):
            rate = float(m.group(1)) if m.group(1) else gst_default
            amount = float(m.group(2))
        else:
            amount = float(m.group(1))
            rate = float(m.group(2)) if m.group(2) else gst_default
        gst = amount * rate / 100
        return f"{num(rate)}% GST on {inr(amount)} is {inr(gst)}. Total {inr(amount + gst)}."
    # x percent of y
    m = re.search(N + r"\s*percent\s+of\s+(?:rs\s*)?" + N, t)
    if m:
        p, y = float(m.group(1)), float(m.group(2))
        r = y * p / 100
        return f"{num(p)}% of {inr(y) if money else num(y)} is {inr(r) if money else num(r)}."
    # y plus/minus x percent
    m = re.search(N + r"\s*(plus|\+|minus|-|less|add|discount of)\s*" + N + r"\s*percent", t)
    if m:
        y, p = float(m.group(1)), float(m.group(3))
        sign = -1 if m.group(2) in ("minus", "-", "less", "discount of") else 1
        r = y * (1 + sign * p / 100)
        f = inr if money or y >= 1000 else num
        return f"{f(y)} {'minus' if sign < 0 else 'plus'} {num(p)}% = {f(r)} (difference {f(abs(r - y))})."
    # area: 20 by 10 feet (at 45 per sq ft)
    m = re.search(N + r"\s*(?:feet|ft|foot)?\s*(?:by|x|into|cross)\s*" + N + r"\s*(feet|ft|foot|meters?|metres?|m)?\b", t)
    if m and (re.search(r"\b(area|sq|square|sft|sqft)\b", t) or m.group(3)):
        a, b = float(m.group(1)), float(m.group(2))
        unit = "sq ft" if not m.group(3) or m.group(3).startswith(("f", "ft")) else "sq m"
        area = a * b
        out = f"{num(a)} × {num(b)} = {num(area)} {unit}."
        r = re.search(r"\b(?:at|@|rate)\s*(?:rs\s*)?" + N + r"\s*(?:rs|rupees)?\s*(?:per|/|a)\s*(?:sq|square|sft)", t)
        if r:
            out += f" At {inr(float(r.group(1)))} per {unit}, cost is {inr(area * float(r.group(1)))}."
        return out
    # plain arithmetic
    e = t
    for w, o in ((r"\bmultiplied by\b", "*"), (r"\btimes\b", "*"), (r"\binto\b", "*"), (r"\bx\b", "*"),
                 (r"\bdivided by\b", "/"), (r"\bover\b", "/"), (r"\bplus\b", "+"), (r"\bminus\b", "-"),
                 (r"\bsquared\b", "**2"), (r"\bcubed\b", "**3"), (r"\bmod\b", "%")):
        e = re.sub(w, o, e)
    e = re.sub(r"\b(what is|what's|whats|calculate|calc|how much is|equals|is|rs|rupees|the|of|please|tell me)\b", " ", e)
    e = e.replace("=", " ").replace("?", " ")
    if re.fullmatch(r"[\d\s.+\-*/()%]+", e.strip() or "x") and re.search(r"\d\s*[+\-*/%]\s*\(?\d", e):
        try:
            r = safe_eval(e.strip())
            pretty = re.sub(r"\s+", " ", e.strip()).replace("*", "×").replace("/", "÷")
            return f"{pretty} = {inr(r) if money else num(r)}."
        except Exception:
            return None
    return None


# ============================================================ JSON store helper
class JsonList:
    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.Lock()
        try:
            self.items = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            self.items = []

    def save(self):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.items, indent=1, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)
        try:
            self._mtime = self.path.stat().st_mtime
        except OSError:
            pass

    def refresh(self):
        """Reload if another computer (shared folder) changed the file."""
        try:
            m = self.path.stat().st_mtime
        except OSError:
            return
        if m != getattr(self, "_mtime", None):
            try:
                self.items = json.loads(self.path.read_text(encoding="utf-8"))
                self._mtime = m
            except Exception:
                pass

    def active(self):
        self.refresh()
        return [i for i in self.items if not i.get("deleted_at")]

    def purge_old(self, days=30):
        cut = (dt.datetime.now() - dt.timedelta(days=days)).isoformat()
        with self.lock:
            before = len(self.items)
            self.items = [i for i in self.items if not i.get("deleted_at") or i["deleted_at"] > cut]
            if len(self.items) != before:
                self.save()

    def add(self, item):
        self.refresh()
        item.setdefault("id", uuid.uuid4().hex[:10])
        item.setdefault("created", dt.datetime.now().isoformat(timespec="seconds"))
        with self.lock:
            self.items.append(item)
            self.save()
        return item

    def update(self, iid, **changes):
        with self.lock:
            for i in self.items:
                if i["id"] == iid:
                    i.update(changes)
                    self.save()
                    return i

    def delete(self, iid):
        """Soft delete - kept 30 days so it can be undone."""
        return self.update(iid, deleted_at=dt.datetime.now().isoformat(timespec="seconds"))

    def undo_delete(self, iid):
        with self.lock:
            for i in self.items:
                if i["id"] == iid:
                    i.pop("deleted_at", None)
                    self.save()
                    return i


# ============================================================ customers & events
EVENT_TYPES = ["haldi", "sangeet", "mehendi", "mehndi", "wedding", "reception", "engagement", "birthday",
               "half saree", "half-saree", "dhoti", "naming ceremony", "cradle ceremony", "baby shower",
               "seemantham", "house warming", "housewarming", "gruhapravesam", "anniversary", "corporate",
               "puja", "pooja", "vratham", "retirement", "inauguration", "opening", "store opening",
               "car decoration", "stage", "mandap", "pelli", "pellikuthuru", "pellikoduku", "upanayanam"]

PHONE_RE = re.compile(r"(?:\+?91[\s-]?)?((?:[6-9])(?:[\s-]?\d){9})\b")


def find_phone(text):
    m = PHONE_RE.search(text.replace(".", " "))
    if not m:
        return None, None
    digits = re.sub(r"\D", "", m.group(1))
    return digits if len(digits) == 10 else None, m.group(0)


def pretty_phone(p):
    p = re.sub(r"\D", "", p or "")
    return f"{p[:5]} {p[5:]}" if len(p) == 10 else p


def wa_link(phone):
    p = re.sub(r"\D", "", phone or "")
    if len(p) == 10:
        p = "91" + p
    return f"https://wa.me/{p}"


def parse_customer(text):
    """'save customer Ravi Kumar 98765 43210 haldi on 12 December at Radisson, wants yellow theme'"""
    raw = text.strip()
    t = re.sub(r"^.*?\b(?:save|add|new|create|note)\s+(?:a\s+|the\s+)?(?:new\s+)?(?:customer|client|lead|enquiry|inquiry|contact)\b[:,]?\s*",
               "", raw, flags=re.I)
    rest = t
    phone, ptxt = find_phone(rest)
    if ptxt:
        rest = rest.replace(ptxt, " ")
    d, dtxt = parse_date(rest)
    if dtxt:
        rest = re.sub(r"\b(?:on|for|date)?\s*" + re.escape(dtxt), " ", rest, flags=re.I)
    low = rest.lower()
    event = ""
    for e in sorted(EVENT_TYPES, key=len, reverse=True):
        if re.search(r"\b" + re.escape(e) + r"\b", low):
            event = e.title()
            break
    venue = ""
    m = re.search(r"\b(?:at|venue|in)\s+([A-Za-z][\w&' ]{1,40}?)(?=\s*(?:,|\.|$|\bfor\b|\bon\b|\bphone\b|\bnumber\b|\bwants\b|\bbudget\b))",
                  rest, flags=re.I)
    if m:
        venue = m.group(1).strip().title()
        rest = rest.replace(m.group(0), " ")
    budget = None
    m = re.search(r"\bbudget\s*(?:of|is|around|rs)?\s*(?:rs\s*)?([\d.,]+\s*(?:lakhs?|k|thousand)?)", normalize_amounts(rest.lower()))
    if m:
        try:
            budget = float(re.sub(r"[^\d.]", "", normalize_amounts(m.group(1))))
        except ValueError:
            budget = None
    # name = words before phone/event/keywords
    name_part = re.split(r"\b(?:phone|number|mobile|ph|for|wants|budget|event|from|haldi|sangeet|wedding|birthday|reception|engagement)\b|[,.;:]|\d",
                         rest, maxsplit=1, flags=re.I)[0]
    name = " ".join(w for w in name_part.split() if w.lower() not in ("name", "is", "called", "mr", "mrs", "ms", "garu"))
    name = string.capwords(name.strip())[:40] or "Customer"
    return {"name": name, "phone": phone or "", "event": event, "date": d.isoformat() if d else "",
            "venue": venue, "budget": budget, "notes": raw, "status": "lead"}


class Customers(JsonList):
    def search(self, query, limit=8):
        q = query.lower()
        q = re.sub(r"\b(find|search|show|customer|customers|client|clients|lead|leads|enquiry|enquiries|the|my|for|of|"
                   r"number|phone|details|who|is|what|whats|what's|s|me|list|all|please|booked|booking|call)\b", " ", q)
        words = [w for w in re.findall(r"[a-z0-9]+", q) if len(w) > 1]
        items = self.active()
        if not words:
            return sorted(items, key=lambda c: c.get("created", ""), reverse=True)[:limit]
        scored = []
        for c in items:
            hay = " ".join(str(c.get(k, "")) for k in ("name", "phone", "event", "venue", "notes")).lower()
            name = c.get("name", "").lower()
            s = sum(3 if w in name else (1 if w in hay else 0) for w in words)
            if s:
                scored.append((s, c))
        scored.sort(key=lambda x: (-x[0], x[1].get("date") or "9999"))
        return [c for _, c in scored[:limit]]

    def describe(self, c, today=None):
        parts = [c.get("name") or "Customer"]
        if c.get("event"):
            parts.append(c["event"])
        if c.get("date"):
            try:
                parts.append(friendly_date(dt.date.fromisoformat(c["date"]), today))
            except ValueError:
                pass
        if c.get("venue"):
            parts.append("at " + c["venue"])
        if c.get("phone"):
            parts.append("phone " + pretty_phone(c["phone"]))
        return ", ".join(parts)


class Events(JsonList):
    def all_upcoming(self, customers, days=365, today=None, include_past_days=0):
        today = today or dt.date.today()
        out = []
        for e in self.active():
            out.append({"id": e["id"], "title": e.get("title", "Event"), "date": e.get("date", ""),
                        "venue": e.get("venue", ""), "source": "event"})
        for c in customers.active():
            if c.get("date"):
                title = " ".join(x for x in (c.get("name", ""), c.get("event", "")) if x)
                out.append({"id": c["id"], "title": title, "date": c["date"], "venue": c.get("venue", ""),
                            "source": "customer", "phone": c.get("phone", "")})
        res = []
        for e in out:
            try:
                d = dt.date.fromisoformat(e["date"])
            except ValueError:
                continue
            n = (d - today).days
            if -include_past_days <= n <= days:
                e["days"] = n
                e["d"] = d
                res.append(e)
        return sorted(res, key=lambda e: e["d"])

    def find(self, query, customers):
        q = re.sub(r"\b(how many|days|day|left|to|for|until|till|when|is|the|my|event|of|countdown|remaining|"
                   r"what|date|are|there|it|before)\b", " ", query.lower())
        words = [w for w in re.findall(r"[a-z0-9]+", q) if len(w) > 1]
        if not words:
            return None
        best, bs = None, 0
        for e in self.all_upcoming(customers, days=3650, include_past_days=3):
            hay = (e["title"] + " " + e.get("venue", "")).lower()
            s = sum(1 for w in words if w in hay)
            if s > bs:
                best, bs = e, s
        return best


def parse_event(text):
    t = re.sub(r"^.*?\b(?:add|save|new|create|put)\s+(?:an?\s+)?(?:event|function|booking|programme|program)\b[:,]?\s*",
               "", text.strip(), flags=re.I)
    d, dtxt = parse_date(t)
    if dtxt:
        t = re.sub(r"\b(?:on|for|date)?\s*" + re.escape(dtxt), " ", t, flags=re.I)
    venue = ""
    m = re.search(r"\b(?:at|venue)\s+([A-Za-z][\w&' ]{1,40})$", t.strip(), flags=re.I)
    if m:
        venue = m.group(1).strip().title()
        t = t.replace(m.group(0), " ")
    title = re.sub(r"\s+", " ", t).strip(" ,.-") or "Event"
    return {"title": title[:60].title() if title.islower() else title[:60], "date": d.isoformat() if d else "",
            "venue": venue}


# ============================================================ quotation maker
def load_price_list(path):
    prices = {}
    p = Path(path)
    if not p.exists():
        p.write_text("item,rate\n", encoding="utf-8")
        return prices
    try:
        with open(p, encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                try:
                    prices[row["item"].strip().lower()] = float(str(row["rate"]).replace(",", ""))
                except Exception:
                    pass
    except Exception:
        pass
    return prices


def set_price(path, item, rate):
    prices = load_price_list(path)
    prices[item.strip().lower()] = float(rate)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["item", "rate"])
        for k, v in sorted(prices.items()):
            w.writerow([k, v])


def lookup_price(desc, prices):
    import difflib
    d = desc.lower().strip()
    if d in prices:
        return prices[d], d
    for k in prices:
        if k in d or d in k:
            return prices[k], k
    m = difflib.get_close_matches(d, list(prices), n=1, cutoff=0.6)
    return (prices[m[0]], m[0]) if m else (None, None)


def parse_quotation(text, prices, gst_default=18):
    t = normalize_amounts(text)
    customer = ""
    m = re.search(r"\b(?:quotation|quote|estimate)\b\s*(?:for|to)\s+([A-Za-z][A-Za-z .]{0,40}?)\s*(?::|,|-|\bwith items\b|\bitems\b|$)",
                  t, flags=re.I)
    body = t
    if m:
        customer = m.group(1).strip().title()
        body = t[m.end():]
    else:
        body = re.sub(r"^.*?\b(?:quotation|quote|estimate)\b[:,]?", "", t, flags=re.I)
    low = body.lower()
    gst = None
    mg = re.search(r"\b(?:with|plus|add|including|\+)\s*(?:(\d+(?:\.\d+)?)\s*(?:percent|%)\s*)?gst\b|\bgst\s*(\d+(?:\.\d+)?)\s*(?:percent|%)", low)
    if mg:
        gst = float(mg.group(1) or mg.group(2) or gst_default)
        body = body[:mg.start()] + body[mg.end():]
    discount, disc_pct = 0.0, 0.0
    md = re.search(r"\b(?:discount|less)\s*(?:of\s*)?(?:rs\s*)?(\d+(?:\.\d+)?)\s*(percent|%)?", body, flags=re.I)
    if md:
        if md.group(2):
            disc_pct = float(md.group(1))
        else:
            discount = float(md.group(1))
        body = body[:md.start()] + body[md.end():]
    event, ed = "", None
    d, dtxt = parse_date(body)
    if dtxt and re.search(r"\b(on|for|date)\s+" + re.escape(dtxt), body, flags=re.I):
        ed = d
        body = re.sub(r"\b(on|for|date)\s+" + re.escape(dtxt), " ", body, flags=re.I)
    items, unknown = [], []
    for seg in re.split(r"[,;\n]|\band\b(?=\s+\D)", body):
        s = seg.strip(" .:-")
        if not s:
            continue
        s = re.sub(r"\b(rs\.?|rupees|inr)\b", " ", s, flags=re.I)
        s = re.sub(r"\s+", " ", s).strip()
        m1 = re.match(r"^(.*?)\s*(\d+(?:\.\d+)?)\s*(?:nos?|pcs|pieces|units|sets?|x|qty)?\s*(?:at|@|x|into|times|each at)\s*(\d+(?:\.\d+)?)\s*(?:each|per\s+\w+)?$", s, flags=re.I)
        m2 = re.match(r"^(\d+(?:\.\d+)?)\s+(.+?)\s*(?:at|@)\s*(\d+(?:\.\d+)?)\s*(?:each|per\s+\w+)?$", s, flags=re.I)
        m3 = re.match(r"^(.*?)\s*(?:-|:|for|=)?\s*(\d+(?:\.\d+)?)$", s, flags=re.I)
        if m2:
            items.append({"desc": m2.group(2).strip(), "qty": float(m2.group(1)), "rate": float(m2.group(3))})
        elif m1 and m1.group(1).strip():
            items.append({"desc": m1.group(1).strip(), "qty": float(m1.group(2)), "rate": float(m1.group(3))})
        elif m3 and m3.group(1).strip():
            items.append({"desc": m3.group(1).strip(), "qty": 1.0, "rate": float(m3.group(2))})
        else:
            mq = re.match(r"^(\d+)\s+(.+)$", s)
            qty, desc = (float(mq.group(1)), mq.group(2)) if mq else (1.0, s)
            rate, _ = lookup_price(desc, prices)
            if rate is None:
                if len(desc) > 2 and not re.fullmatch(r"(with|items?|for|the)", desc, flags=re.I):
                    unknown.append(desc)
                continue
            items.append({"desc": desc, "qty": qty, "rate": rate})
    for it in items:
        it["desc"] = it["desc"][:1].upper() + it["desc"][1:]
    low_all = text.lower()
    for e in sorted(EVENT_TYPES, key=len, reverse=True):
        if re.search(r"\b" + re.escape(e) + r"\b", low_all):
            event = e.title()
            break
    return {"customer": customer, "event": event, "event_date": ed.isoformat() if ed else "",
            "items": items, "unknown": unknown, "gst": gst, "discount": discount, "disc_pct": disc_pct}


def quote_totals(q):
    sub = sum(i["qty"] * i["rate"] for i in q["items"])
    disc = q["discount"] + sub * q["disc_pct"] / 100
    taxable = sub - disc
    gst = taxable * (q["gst"] or 0) / 100
    return sub, disc, taxable, gst, taxable + gst


INR_FMT = '[>=10000000]"₹"##\\,##\\,##\\,##0;[>=100000]"₹"##\\,##\\,##0;"₹"#,##0'


def make_quotation_xlsx(q, cfg, out_dir, logo_path=None):
    import openpyxl
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    now = dt.datetime.now()
    qno = f"Q-{now:%y%m%d-%H%M}"
    safe = re.sub(r"[^\w -]", "", q["customer"] or "Customer").strip().replace(" ", "_") or "Customer"
    path = out_dir / f"Quotation_{safe}_{now:%d-%b-%Y_%H%M}.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Quotation"
    brand = cfg.get("brand_color", "8B1D2C").lstrip("#")
    thin = Side(style="thin", color="BBBBBB")
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    for col, w in zip("ABCDE", (6, 46, 8, 14, 16)):
        ws.column_dimensions[col].width = w
    r = 1
    if logo_path and Path(logo_path).exists():
        try:
            from openpyxl.drawing.image import Image as XLImage
            img = XLImage(str(logo_path))
            ratio = 70 / max(1, img.height)
            img.height, img.width = 70, int(img.width * ratio)
            ws.add_image(img, "E1")
        except Exception:
            pass
    ws.merge_cells("A1:D1")
    ws["A1"] = cfg.get("business_name", "")
    ws["A1"].font = Font(size=18, bold=True, color=brand)
    ws.merge_cells("A2:D2")
    ws["A2"] = " | ".join(x for x in (cfg.get("business_address", ""), cfg.get("business_phone", ""),
                                       cfg.get("business_website", "")) if x)
    ws["A2"].font = Font(size=9, color="555555")
    ws.row_dimensions[1].height = 30
    r = 4
    ws.merge_cells(f"A{r}:E{r}")
    ws[f"A{r}"] = "QUOTATION"
    ws[f"A{r}"].font = Font(size=14, bold=True, color="FFFFFF")
    ws[f"A{r}"].fill = PatternFill("solid", fgColor=brand)
    ws[f"A{r}"].alignment = Alignment(horizontal="center")
    r = 6
    ws[f"A{r}"], ws[f"B{r}"] = "To:", q["customer"] or "-"
    ws[f"D{r}"], ws[f"E{r}"] = "No:", qno
    r += 1
    ev = q["event"] or ""
    if q.get("event_date"):
        ev += (" - " if ev else "") + dt.date.fromisoformat(q["event_date"]).strftime("%a %d %b %Y")
    ws[f"A{r}"], ws[f"B{r}"] = "Event:", ev or "-"
    ws[f"D{r}"], ws[f"E{r}"] = "Date:", now.strftime("%d %b %Y")
    for rr in (6, 7):
        ws[f"A{rr}"].font = ws[f"D{rr}"].font = Font(bold=True)
    r = 9
    heads = ["S.No", "Description", "Qty", "Rate", "Amount"]
    for i, h in enumerate(heads):
        c = ws.cell(row=r, column=i + 1, value=h)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="333333")
        c.border = box
        c.alignment = Alignment(horizontal="center")
    first = r + 1
    for n, it in enumerate(q["items"], 1):
        r += 1
        ws.cell(row=r, column=1, value=n).alignment = Alignment(horizontal="center")
        ws.cell(row=r, column=2, value=it["desc"])
        ws.cell(row=r, column=3, value=it["qty"]).alignment = Alignment(horizontal="center")
        ws.cell(row=r, column=4, value=it["rate"]).number_format = INR_FMT
        c = ws.cell(row=r, column=5, value=f"=C{r}*D{r}")
        c.number_format = INR_FMT
        for col in range(1, 6):
            ws.cell(row=r, column=col).border = box
    last = r
    sub, disc, taxable, gst, total = quote_totals(q)

    def line(label, formula, bold=False):
        nonlocal r
        r += 1
        ws.cell(row=r, column=4, value=label).font = Font(bold=bold)
        c = ws.cell(row=r, column=5, value=formula)
        c.number_format = INR_FMT
        c.font = Font(bold=bold)
        c.border = box
        return r

    sr = line("Sub Total", f"=SUM(E{first}:E{last})")
    tr = sr
    if disc:
        dr = line("Discount", f"=-{round(disc, 2)}")
        tr = line("Taxable", f"=E{sr}+E{dr}")
    if q["gst"]:
        gr = line(f"GST {num(q['gst'])}%", f"=ROUND(E{tr}*{q['gst']}/100,2)")
        fr = line("GRAND TOTAL", f"=E{tr}+E{gr}", bold=True)
    else:
        fr = line("GRAND TOTAL", f"=E{tr}", bold=True)
    ws.cell(row=fr, column=5).fill = PatternFill("solid", fgColor="FFF2CC")
    r += 2
    ws.merge_cells(f"A{r}:E{r}")
    ws[f"A{r}"] = "Amount in words: " + words_inr(total)
    ws[f"A{r}"].font = Font(italic=True)
    r += 2
    ws[f"A{r}"] = "Terms:"
    ws[f"A{r}"].font = Font(bold=True)
    for term in cfg.get("quote_terms", []):
        r += 1
        ws.merge_cells(f"A{r}:E{r}")
        ws[f"A{r}"] = "• " + term
    r += 3
    ws[f"D{r}"] = "For " + cfg.get("business_name", "")
    ws[f"D{r}"].font = Font(bold=True)
    ws.page_setup.fitToWidth = 1
    ws.print_options.horizontalCentered = True
    wb.save(path)
    return path, qno, total


# ============================================================ file finder
FILE_EXTS = {".pdf", ".xlsx", ".xls", ".xlsm", ".csv", ".docx", ".doc", ".pptx", ".ppt", ".txt", ".jpg", ".jpeg",
             ".png", ".webp", ".heic", ".gif", ".bmp", ".svg", ".psd", ".ai", ".eps", ".cdr", ".skp", ".dwg",
             ".mp4", ".mov", ".avi", ".mkv", ".mp3", ".m4a", ".wav", ".zip", ".rar", ".7z"}
TYPE_WORDS = {
    "pdf": {".pdf"}, "excel": {".xlsx", ".xls", ".xlsm", ".csv"}, "sheet": {".xlsx", ".xls", ".xlsm", ".csv"},
    "word": {".docx", ".doc"}, "doc": {".docx", ".doc", ".pdf"}, "photo": {".jpg", ".jpeg", ".png", ".heic", ".webp"},
    "photos": {".jpg", ".jpeg", ".png", ".heic", ".webp"}, "image": {".jpg", ".jpeg", ".png", ".heic", ".webp", ".bmp"},
    "picture": {".jpg", ".jpeg", ".png", ".heic", ".webp"}, "pic": {".jpg", ".jpeg", ".png", ".heic", ".webp"},
    "video": {".mp4", ".mov", ".avi", ".mkv"}, "song": {".mp3", ".m4a", ".wav"}, "corel": {".cdr"},
    "cdr": {".cdr"}, "sketchup": {".skp"}, "design": {".cdr", ".psd", ".ai", ".svg", ".eps", ".png"},
    "powerpoint": {".pptx", ".ppt"}, "ppt": {".pptx", ".ppt"}, "presentation": {".pptx", ".ppt"},
    "zip": {".zip", ".rar", ".7z"}, "photoshop": {".psd"},
}
SKIP_DIRS = {"windows", "program files", "program files (x86)", "programdata", "appdata", "$recycle.bin",
             "system volume information", "node_modules", ".git", "__pycache__", ".venv", "venv", "site-packages",
             "temp", "tmp", "cache", "caches", "$windows.~bt", "msocache", "recovery", "perflogs", "windowsapps",
             ".cache", "intel", "amd", "nvidia"}
STOP = {"find", "search", "for", "the", "my", "a", "an", "file", "files", "open", "show", "me", "where", "is",
        "locate", "of", "that", "this", "please", "can", "you", "folder", "document", "documents", "latest", "last",
        "recent", "called", "named", "with", "in", "on", "s", "and"}


class FileIndex:
    def __init__(self, roots, data_dir, log=print):
        self.roots = roots
        self.log = log
        self.files = []  # (name_lower, path, mtime)
        self.cache = Path(data_dir) / "file_index.json"
        self.ready = False
        try:
            self.files = [tuple(x) for x in json.loads(self.cache.read_text(encoding="utf-8"))]
            self.ready = bool(self.files)
        except Exception:
            pass
        threading.Thread(target=self._loop, daemon=True, name="files").start()

    @staticmethod
    def default_roots():
        home = Path.home()
        roots = [str(home / x) for x in ("Desktop", "Documents", "Downloads", "Pictures", "Videos", "Music")]
        for letter in "DEFGHIJKLMNOPQRSTUVWXYZ":
            p = f"{letter}:\\"
            try:
                if os.path.exists(p) and os.path.isdir(p):
                    roots.append(p)
            except Exception:
                pass
        return roots

    def _loop(self):
        time.sleep(20)
        while True:
            try:
                self.scan()
            except Exception as e:
                self.log("file scan error", e)
            time.sleep(3600)

    def scan(self):
        out, seen = [], set()
        for root in self.roots:
            stack = [(root, 0)]
            while stack and len(out) < 250000:
                d, depth = stack.pop()
                try:
                    with os.scandir(d) as it:
                        for e in it:
                            try:
                                if e.is_dir(follow_symlinks=False):
                                    if depth < 7 and not e.name.startswith((".", "$")) and e.name.lower() not in SKIP_DIRS:
                                        stack.append((e.path, depth + 1))
                                elif os.path.splitext(e.name)[1].lower() in FILE_EXTS:
                                    p = os.path.normcase(e.path)
                                    if p not in seen:
                                        seen.add(p)
                                        out.append((e.name.lower(), e.path, e.stat().st_mtime))
                            except OSError:
                                pass
                except OSError:
                    pass
                time.sleep(0)  # be gentle
        self.files = out
        self.ready = True
        try:
            self.cache.write_text(json.dumps(out), encoding="utf-8")
        except Exception:
            pass
        self.log(f"File index: {len(out)} files")

    def search(self, query, limit=8):
        q = query.lower()
        exts = set()
        for w, e in TYPE_WORDS.items():
            if re.search(r"\b" + w + r"s?\b", q):
                exts |= e
                q = re.sub(r"\b" + w + r"s?\b", " ", q)
        words = [w for w in re.findall(r"[a-z0-9]+", q) if w not in STOP and len(w) > 1]
        if not words and not exts:
            return []
        res = []
        for name, path, mtime in self.files:
            if exts and os.path.splitext(name)[1] not in exts:
                continue
            pl = path.lower()
            s = 0
            for w in words:
                if w in name:
                    s += 3
                elif w in pl:
                    s += 1
                else:
                    s = -1
                    break
            if s >= 0 and (s > 0 or not words):
                res.append((s, mtime, path))
        res.sort(key=lambda x: (-x[0], -x[1]))
        return [p for _, _, p in res[:limit]]


# ============================================================ system status
def internet_ok(timeout=2.0):
    for host in (("1.1.1.1", 53), ("8.8.8.8", 53)):
        try:
            with socket.create_connection(host, timeout=timeout):
                return True
        except OSError:
            continue
    return False


def system_status(drives=None):
    try:
        import psutil
    except ImportError:
        return "System status needs an update. Please run install.bat again.", {}
    info = {}
    parts = []
    b = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
    if b:
        info["battery"] = (b.percent, b.power_plugged)
        parts.append(f"Battery {int(b.percent)}%{' and charging' if b.power_plugged else ''}")
    vm = psutil.virtual_memory()
    info["ram"] = vm.percent
    parts.append(f"memory {int(vm.percent)}% used ({vm.available / 1e9:.1f} GB free)")
    parts.append(f"processor {int(psutil.cpu_percent(interval=0.5))}%")
    disks = []
    for p in psutil.disk_partitions(all=False):
        if "cdrom" in p.opts or not p.fstype:
            continue
        try:
            u = psutil.disk_usage(p.mountpoint)
            disks.append((p.mountpoint.rstrip("\\"), u.free / 1e9, u.percent))
        except Exception:
            pass
    info["disks"] = disks
    if disks:
        parts.append("free space " + ", ".join(f"{m} {f:.0f} GB" for m, f, _ in disks))
    online = internet_ok()
    info["online"] = online
    parts.append("internet connected" if online else "no internet")
    return ". ".join(p[0].upper() + p[1:] for p in parts) + ".", info


# ============================================================ weather & news
WMO = {0: "clear sky", 1: "mainly clear", 2: "partly cloudy", 3: "cloudy", 45: "fog", 48: "fog",
       51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 61: "light rain", 63: "rain", 65: "heavy rain",
       66: "freezing rain", 67: "freezing rain", 71: "light snow", 73: "snow", 75: "heavy snow", 80: "rain showers",
       81: "rain showers", 82: "heavy rain showers", 95: "thunderstorm", 96: "thunderstorm with hail",
       99: "thunderstorm with hail"}


def weather(cfg, when="today"):
    import requests
    lat, lon = cfg.get("latitude", 17.6868), cfg.get("longitude", 83.2185)
    city = cfg.get("city", "Visakhapatnam")
    r = requests.get("https://api.open-meteo.com/v1/forecast", timeout=8, params={
        "latitude": lat, "longitude": lon, "timezone": "Asia/Kolkata", "forecast_days": 3,
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max"})
    r.raise_for_status()
    j = r.json()
    d = j["daily"]
    if when == "tomorrow":
        i = 1
        return (f"Tomorrow in {city}: {WMO.get(d['weather_code'][i], 'mixed weather')}, "
                f"{round(d['temperature_2m_min'][i])} to {round(d['temperature_2m_max'][i])}°C, "
                f"{d['precipitation_probability_max'][i] or 0}% chance of rain.")
    c = j["current"]
    return (f"{city} now: {round(c['temperature_2m'])}°C, feels like {round(c['apparent_temperature'])}°C, "
            f"{WMO.get(c['weather_code'], 'mixed weather')}, humidity {c['relative_humidity_2m']}%. "
            f"Today {round(d['temperature_2m_min'][0])} to {round(d['temperature_2m_max'][0])}°C, "
            f"{d['precipitation_probability_max'][0] or 0}% chance of rain.")


def news(topic=None, limit=6):
    import requests
    import xml.etree.ElementTree as ET
    from urllib.parse import quote_plus
    if topic:
        url = f"https://news.google.com/rss/search?q={quote_plus(topic)}&hl=en-IN&gl=IN&ceid=IN:en"
    else:
        url = "https://news.google.com/rss?hl=en-IN&gl=IN&ceid=IN:en"
    r = requests.get(url, timeout=8, headers={"User-Agent": "Mozilla/5.0"})
    r.raise_for_status()
    root = ET.fromstring(r.content)
    out = []
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        src = ""
        if " - " in title:
            title, src = title.rsplit(" - ", 1)
        out.append({"title": title, "source": src, "link": link})
        if len(out) >= limit:
            break
    return out


# ============================================================ backup
BACKUP_NAMES = ("customers.json", "events.json", "reminders.json", "notes.txt", "history.txt", "price_list.csv",
                "whatsapp_drafts.txt", "state.json", "ui.json")


def find_cloud_backup_folder():
    """Google Drive for desktop if installed, else OneDrive, else Documents."""
    home = Path.home()
    cands = []
    for letter in "GHIJKLMNOPQRSTUVWXYZDEF":
        cands.append(Path(f"{letter}:\\") / "My Drive")
    cands += [home / "Google Drive" / "My Drive", home / "My Drive", home / "Google Drive"]
    for c in cands:
        try:
            if c.is_dir():
                return c / "Lalitha Backups", "Google Drive"
        except OSError:
            pass
    od = os.environ.get("OneDrive") or str(home / "OneDrive")
    if os.path.isdir(od):
        return Path(od) / "Lalitha Backups", "OneDrive"
    return home / "Documents" / "Lalitha Backups", "Documents (not online)"


def make_backup(data_dir, config_file, dest, keep=30, tag=""):
    import zipfile
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    name = f"Lalitha_backup_{dt.datetime.now():%Y-%m-%d_%H%M}{tag}.zip"
    path = dest / name
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for n in BACKUP_NAMES:
            p = Path(data_dir) / n
            if p.exists():
                z.write(p, "data/" + n)
        if Path(config_file).exists():
            z.write(config_file, "config.json")
    olds = sorted(dest.glob("Lalitha_backup_*.zip"))
    for o in olds[:-keep]:
        try:
            o.unlink()
        except OSError:
            pass
    return path


def list_backups(dest):
    return sorted(Path(dest).glob("Lalitha_backup_*.zip"), reverse=True)


def restore_backup(zip_path, data_dir, config_file, dest):
    import zipfile
    make_backup(data_dir, config_file, dest, tag="_before-restore")
    with zipfile.ZipFile(zip_path) as z:
        for info in z.infolist():
            if info.filename.startswith("data/") and Path(info.filename).name in BACKUP_NAMES:
                (Path(data_dir) / Path(info.filename).name).write_bytes(z.read(info))
            elif info.filename == "config.json":
                Path(config_file).write_bytes(z.read(info))


# ============================================================ secrets (Windows Credential Manager)
SECRET_SERVICE = "Lalitha-assistant"


def secret_get(key):
    try:
        import keyring
        return keyring.get_password(SECRET_SERVICE, key)
    except Exception:
        return None


def secret_set(key, value):
    import keyring
    if value:
        keyring.set_password(SECRET_SERVICE, key, value)
    else:
        try:
            keyring.delete_password(SECRET_SERVICE, key)
        except Exception:
            pass


# ============================================================ Gmail + Google Calendar
def _decode(h):
    from email.header import decode_header
    out = ""
    for part, enc in decode_header(h or ""):
        out += part.decode(enc or "utf-8", errors="ignore") if isinstance(part, bytes) else part
    return out.strip()


def gmail_unread(address, app_password, limit=5):
    """Unread inbox mails via IMAP (needs a Google App Password). Returns (count, [(from, subject)])."""
    import imaplib
    from email.parser import BytesHeaderParser
    m = imaplib.IMAP4_SSL("imap.gmail.com", 993, timeout=15)
    try:
        m.login(address, app_password.replace(" ", ""))
        m.select("INBOX", readonly=True)
        typ, data = m.search(None, "UNSEEN")
        ids = data[0].split() if data and data[0] else []
        out = []
        for i in reversed(ids[-limit:]):
            typ, msg = m.fetch(i, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT)])")
            if msg and msg[0] and isinstance(msg[0], tuple):
                h = BytesHeaderParser().parsebytes(msg[0][1])
                frm = _decode(h.get("From", ""))
                frm = re.sub(r"\s*<.*?>", "", frm).strip('" ') or frm
                out.append((frm, _decode(h.get("Subject", "(no subject)"))))
        return len(ids), out
    finally:
        try:
            m.logout()
        except Exception:
            pass


def calendar_events(ics_url, day):
    """Events on a given date from a Google Calendar secret iCal address."""
    import requests
    r = requests.get(ics_url, timeout=15)
    r.raise_for_status()
    start = dt.datetime.combine(day, dt.time.min)
    end = start + dt.timedelta(days=1)
    out = []
    try:
        import icalendar
        import recurring_ical_events
        cal = icalendar.Calendar.from_ical(r.content)
        for ev in recurring_ical_events.of(cal).between(start, end):
            s = ev.get("DTSTART").dt
            title = str(ev.get("SUMMARY", "Event"))
            if isinstance(s, dt.datetime):
                if s.tzinfo:
                    s = s.astimezone().replace(tzinfo=None)
                out.append((s.strftime("%I:%M %p").lstrip("0"), title, s))
            else:
                out.append(("All day", title, start))
    except ImportError:
        # simple fallback without repeating events
        for block in r.text.split("BEGIN:VEVENT")[1:]:
            ms = re.search(r"\nDTSTART[^:]*:(\d{8})(T(\d{4}))?", block)
            mt = re.search(r"\nSUMMARY:(.*)", block)
            if ms and ms.group(1) == day.strftime("%Y%m%d"):
                t = ms.group(3)
                label = dt.datetime.strptime(t, "%H%M").strftime("%I:%M %p").lstrip("0") if t else "All day"
                out.append((label, (mt.group(1).strip() if mt else "Event"), start))
    out.sort(key=lambda x: x[2])
    return [(a, b) for a, b, _ in out]
