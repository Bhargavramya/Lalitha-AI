"""
Lalitha floating widget: HUD-style animated reactor bubble (with your logo) + panel
with Chat, Customers and Events tabs.
Runs on the main thread (Tkinter). Other threads talk to it only through post().
"""
import datetime as dt
import json
import math
import os
import queue
import re
import threading
import tkinter as tk
from pathlib import Path

import datetime as _dt  # noqa: F401
import features
import plat
import ui_plus

UI_FILE_NAME = "ui.json"

THEMES = {
    "dark": dict(bg="#060d1a", panel="#0a1426", card="#0f1e36", card2="#13284a", text="#e6f6ff",
                 muted="#7aa3bf", accent="#22d3ee", accent2="#38bdf8", you="#123a5c", you_text="#e6f6ff",
                 entry="#050b16", border="#1c4a6e", danger="#ef4444", ok="#34d399", warn="#fbbf24"),
    "light": dict(bg="#eef6fb", panel="#ffffff", card="#e6f1f8", card2="#d6e9f5", text="#0b2236",
                  muted="#4f6f86", accent="#0891b2", accent2="#0284c7", you="#cdeefe", you_text="#0b2236",
                  entry="#ffffff", border="#a9d4ea", danger="#dc2626", ok="#059669", warn="#d97706"),
}
STATUS_COLORS = {"idle": "#22d3ee", "listening": "#34f5a8", "thinking": "#fbbf24",
                 "paused": "#64748b", "starting": "#38bdf8"}
KEY = "#010203"  # transparent colour key for the round bubble
FONT = "Nirmala UI" if plat.IS_WIN else "Helvetica Neue"  # English + Telugu letters
MONO_FONT = "Consolas" if plat.IS_WIN else "Menlo"


def windows_light_mode():
    return plat.light_mode()


def time_ok(info):
    """Refresh HUD data at most every 10 minutes."""
    import time as _t
    if _t.time() - info.get("t", 0) > 600:
        info["t"] = _t.time()
        return True
    return False


def mix(c1, c2, t):
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def open_target(t):
    try:
        plat.open_path(t)
    except Exception:
        import webbrowser
        webbrowser.open(t)


# ====================================================================== reactor animation
class Reactor:
    """Animated HUD rings drawn on a Tk canvas, with an optional logo in the centre."""

    def __init__(self, canvas, size, bg, logo=None):
        self.c, self.s, self.bg, self.logo = canvas, size, bg, logo
        self.angle = 0.0
        self.pulse = 0.0
        self.level = 0.0
        self.boot = 0.0
        self.status = "starting"

    def draw(self, anim="full"):
        c, s = self.c, self.s
        c.delete("all")
        cx = cy = s / 2
        col = STATUS_COLORS.get(self.status, STATUS_COLORS["idle"])
        boot = min(1.0, self.boot)
        R = s / 2 - 2
        for i, t in enumerate((0.55, 0.35, 0.18)):
            r = R - i
            c.create_oval(cx - r, cy - r, cx + r, cy + r, outline=mix(self.bg, col, t * boot), width=1)
        c.create_oval(cx - R + 3, cy - R + 3, cx + R - 3, cy + R - 3, fill="#050b14", outline="")
        rt = R - 5
        for k in range(24):
            if k / 24 > boot:
                continue
            a = math.radians(k * 15 + (self.angle * 0.15 if anim == "full" else 0))
            ln = 3 if k % 2 else 5
            c.create_line(cx + math.cos(a) * rt, cy + math.sin(a) * rt,
                          cx + math.cos(a) * (rt - ln), cy + math.sin(a) * (rt - ln),
                          fill=mix("#050b14", col, 0.55), width=1)
        r1 = R * 0.74
        for k in range(3):
            c.create_arc(cx - r1, cy - r1, cx + r1, cy + r1, start=(self.angle + k * 120) % 360,
                         extent=70 * boot, style="arc", outline=col, width=max(2, s // 28))
        r2 = R * 0.58
        for k in range(2):
            c.create_arc(cx - r2, cy - r2, cx + r2, cy + r2, start=(-self.angle * 1.6 + k * 180) % 360,
                         extent=110 * boot, style="arc", outline=mix(col, "#ffffff", 0.25), width=max(1, s // 40))
        p = 0.08 * math.sin(self.pulse)
        if self.status == "listening":
            p += min(0.35, self.level * 0.35)
        if self.logo is not None:
            rl = R * 0.46
            glow = rl * (1.08 + p)
            for i, t in enumerate((0.25, 0.5)):
                rr = glow + (2 - i) * 2
                c.create_oval(cx - rr, cy - rr, cx + rr, cy + rr, fill=mix("#050b14", col, t), outline="")
            c.create_oval(cx - glow, cy - glow, cx + glow, cy + glow, fill=col, outline="")
            if boot > 0.3:
                c.create_image(cx, cy, image=self.logo)
            return
        base = R * 0.26
        rc = base * (1 + p) * (0.3 + 0.7 * boot)
        for i, t in enumerate((0.25, 0.5)):
            rr = rc + (2 - i) * 3
            c.create_oval(cx - rr, cy - rr, cx + rr, cy + rr, fill=mix("#050b14", col, t), outline="")
        c.create_oval(cx - rc, cy - rc, cx + rc, cy + rc, fill=col, outline="")
        rw = rc * 0.45
        c.create_oval(cx - rw, cy - rw, cx + rw, cy + rw, fill=mix(col, "#ffffff", 0.7), outline="")

    def step(self, anim):
        speed = {"idle": 1.2, "listening": 3.0, "thinking": 9.0, "paused": 0.0, "starting": 6.0}.get(self.status, 1)
        if anim == "subtle":
            speed *= 0.4
        if anim == "off":
            speed = 0
        self.angle = (self.angle + speed) % 360
        self.pulse += 0.12 if self.status != "listening" else 0.25
        if self.boot < 1:
            self.boot += 0.03 if anim != "off" else 1


# ====================================================================== scrollable list
class ScrollList:
    def __init__(self, parent, bg, k):
        self.outer = tk.Frame(parent, bg=bg)
        self.canvas = tk.Canvas(self.outer, bg=bg, highlightthickness=0, bd=0)
        sb = tk.Scrollbar(self.outer, orient="vertical", command=self.canvas.yview, width=int(10 * k))
        self.inner = tk.Frame(self.canvas, bg=bg)
        self.win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self.win, width=e.width))
        for w in (self.canvas, self.inner):
            w.bind("<Enter>", lambda e: self.canvas.bind_all("<MouseWheel>", self._wheel))
            w.bind("<Leave>", lambda e: self.canvas.unbind_all("<MouseWheel>"))

    def _wheel(self, e):
        self.canvas.yview_scroll(int(-e.delta / 120), "units")

    def clear(self):
        for w in self.inner.winfo_children():
            w.destroy()
        self.canvas.yview_moveto(0)


# ====================================================================== the widget
class JarvisUI(ui_plus.UIPlus):
    def __init__(self, app, data_dir, version):
        self.app = app
        self.name = getattr(app, "name", "Lalitha")
        self.version = version
        self.q = queue.Queue()
        self.prefs_path = Path(data_dir) / UI_FILE_NAME
        try:
            self.prefs = json.loads(self.prefs_path.read_text(encoding="utf-8"))
        except Exception:
            self.prefs = {}
        self.prefs.setdefault("theme", "auto")
        self.prefs.setdefault("animation", "full")
        self.prefs.setdefault("text_size", "normal")
        self.messages = []
        self.stream_text = None
        self.status = "starting"
        self.panel_visible = False
        self.tab = "chat"
        self.hotkey_label = "Ctrl+Space"
        self.editing = None
        self.confirm_id = None
        self.undo = None
        if plat.IS_WIN:
            try:
                import ctypes
                ctypes.windll.shcore.SetProcessDpiAwareness(1)
            except Exception:
                pass
        import sys as _sys
        ui_plus.apply_widget_theme(_sys.modules[__name__], self.prefs.get("wtheme") or getattr(app, "saved", {}).get("widget_theme", "reactor"))
        self.root = tk.Tk()
        self.root.withdraw()
        self.k = max(1.0, self.root.winfo_fpixels("1i") / 96.0)
        self.logo_big = self._logo(int(96 * self.k * 0.44))
        self.logo_small = self._logo(int(32 * self.k * 0.44))
        self.build_bubble()
        self.panel = None
        self.build_panel()
        self.plus_setup()
        self.root.after(30, self.poll)
        self.root.after(40, self.animate)
        threading.Thread(target=self.hotkey_loop, daemon=True, name="hotkey").start()

    # ---------------------------------------------------------------- helpers
    def px(self, v):
        return int(v * self.k)

    def z(self, n):
        """Font size with the user's text size setting."""
        scale = {"small": 0.9, "normal": 1.0, "large": 1.2, "extra large": 1.4}.get(self.prefs.get("text_size"), 1.0)
        return max(7, int(round(n * scale)))

    def _logo(self, size):
        try:
            import sys
            fn = getattr(sys.modules.get("__main__"), "logo_disc", None)
            if fn is None:
                import jarvis
                fn = jarvis.logo_disc
            img = fn(size)
            if img is None:
                return None
            from PIL import ImageTk
            return ImageTk.PhotoImage(img, master=self.root)
        except Exception:
            return None

    def T(self):
        name = self.prefs["theme"]
        if name == "auto":
            name = "light" if windows_light_mode() else "dark"
        return THEMES[name]

    def save_prefs(self):
        try:
            self.prefs_path.write_text(json.dumps(self.prefs), encoding="utf-8")
        except Exception:
            pass

    def post(self, kind, data=None):
        self.q.put((kind, data))

    def run(self):
        self.root.mainloop()

    def btn(self, parent, text, cmd, kind="normal", small=False, **kw):
        T = self.T()
        bg, fg = T["card"], T["text"]
        if kind == "accent":
            bg, fg = T["accent"], "#04121f"
        elif kind == "danger":
            bg, fg = T["danger"], "#ffffff"
        elif kind == "ghost":
            bg, fg = T["card2"], T["muted"]
        return tk.Button(parent, text=text, command=cmd, relief="flat", bd=0, cursor="hand2",
                         font=(FONT, self.z(8) if small else 9), padx=self.px(6 if small else 8),
                         pady=self.px(1 if small else 5), bg=bg, fg=fg,
                         activebackground=T["accent2"], activeforeground="#04121f", **kw)

    def status_text(self, st):
        wake = self.app.cfg.get("wake_phrase", "Hey Jarvis").upper() if hasattr(self.app, "cfg") else "HEY JARVIS"
        return {"idle": f"ONLINE · \"{wake}\"", "listening": "LISTENING ...", "thinking": "PROCESSING ...",
                "paused": "PAUSED  ·  CLICK MIC TO TALK", "starting": "BOOTING SYSTEMS ..."}.get(st, st.upper())

    # ---------------------------------------------------------------- bubble
    def build_bubble(self):
        rsize = self.px(96)
        size = rsize + 2 * self.px(18)
        self.bsize, self.rsize = size, rsize
        b = tk.Toplevel(self.root)
        b.overrideredirect(True)
        b.attributes("-topmost", True)
        if plat.IS_MAC:
            b.configure(bg="systemTransparent")
            try:
                b.attributes("-transparent", True)
            except Exception:
                pass
        else:
            b.configure(bg=KEY)
            try:
                b.attributes("-transparentcolor", KEY)
            except Exception:
                pass
        sw, sh = b.winfo_screenwidth(), b.winfo_screenheight()
        x = self.prefs.get("bx", sw - size - self.px(24))
        y = self.prefs.get("by", sh - size - self.px(90))
        x, y = min(max(0, x), sw - size), min(max(0, y), sh - size)
        b.geometry(f"{size}x{size}+{x}+{y}")
        tbg = "systemTransparent" if plat.IS_MAC else KEY
        cv = tk.Canvas(b, width=size, height=size, bg=tbg, highlightthickness=0, cursor="hand2")
        cv.pack()
        rc = tk.Canvas(cv, width=rsize, height=rsize, bg=tbg, highlightthickness=0, cursor="hand2")
        cv.create_window(size // 2, size // 2, window=rc)
        self.bubble, self.bcanvas, self.rcanvas = b, cv, rc
        self.reactor = Reactor(rc, rsize, KEY, self.logo_big)
        for w in (cv, rc):
            w.bind("<ButtonPress-1>", self._b_press)
            w.bind("<B1-Motion>", self._b_drag)
            w.bind("<ButtonRelease-1>", self._b_release)
            w.bind("<Button-3>", lambda e: self.open_wheel())

    def _b_press(self, e):
        self._drag = (e.x_root, e.y_root, self.bubble.winfo_x(), self.bubble.winfo_y(), False)

    def _b_drag(self, e):
        sx, sy, bx, by, moved = self._drag
        dx, dy = e.x_root - sx, e.y_root - sy
        if abs(dx) + abs(dy) > 4:
            moved = True
        self._drag = (sx, sy, bx, by, moved)
        if moved:
            self.bubble.geometry(f"+{bx + dx}+{by + dy}")
            if self.panel_visible:
                self.place_panel()
            self.place_card()

    def _b_release(self, e):
        if self._drag[4]:
            self.snap_bubble()
            if self.panel_visible:
                self.place_panel()
        else:
            self.toggle_panel()

    # ---------------------------------------------------------------- panel
    def build_panel(self):
        if self.panel is not None:
            self.panel.destroy()
        T = self.T()
        grow = {"large": 1.1, "extra large": 1.22}.get(self.prefs.get("text_size"), 1.0)
        w, h = self.px(410 * grow), self.px(620 * grow)
        p = tk.Toplevel(self.root)
        p.withdraw()
        p.overrideredirect(True)
        p.attributes("-topmost", True)
        p.configure(bg=mix(T["border"], T["accent"], 0.55))
        self.panel, self.pw, self.ph = p, w, h
        p.after(50, lambda: ui_plus.round_corners(p))
        inner = tk.Frame(p, bg=T["panel"])
        inner.pack(fill="both", expand=True, padx=1, pady=1)
        self.inner = inner
        MONO = (MONO_FONT, self.z(9))

        # header
        hd = tk.Frame(inner, bg=T["panel"])
        hd.pack(fill="x", padx=self.px(10), pady=(self.px(8), self.px(2)))
        self.btn(hd, "Hide", self.hide_panel).pack(side="right")
        self.menu_btn = self.btn(hd, "Menu", self.show_menu)
        self.menu_btn.pack(side="right", padx=self.px(4))
        self.voice_btn = self.btn(hd, "", self.toggle_voice)
        self.voice_btn.pack(side="right")
        ms = self.px(32)
        self.mini = tk.Canvas(hd, width=ms, height=ms, bg=T["panel"], highlightthickness=0)
        self.mini.pack(side="left")
        self.mini_reactor = Reactor(self.mini, ms, T["panel"], self.logo_small)
        tt = tk.Frame(hd, bg=T["panel"])
        tt.pack(side="left", padx=self.px(8))
        tk.Label(tt, text=".".join(self.name.upper()), font=("Segoe UI Semibold", self.z(11)), bg=T["panel"],
                 fg=T["accent"]).pack(anchor="w")
        self.status_lbl = tk.Label(tt, text=self.status_text(self.status), font=MONO, bg=T["panel"], fg=T["muted"])
        self.status_lbl.pack(anchor="w")
        for wdg in (hd, tt, self.mini):
            wdg.bind("<ButtonPress-1>", self._p_press)
            wdg.bind("<B1-Motion>", self._p_drag)
        self.scan = tk.Canvas(inner, height=2, bg=T["panel"], highlightthickness=0)
        self.scan.pack(fill="x", padx=self.px(10))
        self.scan_x = 0

        # tabs
        tb = tk.Frame(inner, bg=T["panel"])
        tb.pack(fill="x", padx=self.px(10), pady=(self.px(6), 0))
        self.tab_btns = {}
        for i, (key, label) in enumerate((("chat", "Chat"), ("chats", "Chats"), ("customers", "Customers"),
                                          ("events", "Events"), ("memory", "Memory"))):
            b = tk.Button(tb, text=label, relief="flat", bd=0, cursor="hand2", font=(FONT, self.z(8), "bold"),
                          pady=self.px(4), command=lambda k=key: self.set_tab(k))
            b.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else self.px(3), 0))
            tb.grid_columnconfigure(i, weight=1)
            self.tab_btns[key] = b

        # footer + input (packed bottom-up so the middle gets the rest)
        self.foot = tk.Label(inner, text="", font=(FONT, self.z(8)), bg=T["panel"], fg=T["muted"])
        self.foot.pack(side="bottom", fill="x", padx=self.px(10), pady=(0, self.px(6)))
        ib = tk.Frame(inner, bg=T["panel"])
        ib.pack(side="bottom", fill="x", padx=self.px(10), pady=(self.px(6), self.px(4)))
        ef = tk.Frame(ib, bg=T["border"])
        ef.pack(side="left", fill="x", expand=True)
        self.entry = tk.Entry(ef, font=(FONT, self.z(12)), relief="flat", bd=0, bg=T["entry"], fg=T["text"],
                              insertbackground=T["accent"])
        self.entry.pack(fill="x", padx=1, pady=1, ipady=self.px(7), ipadx=self.px(6))
        self.entry.bind("<Return>", lambda e: self.send_entry())
        self.entry.bind("<Escape>", lambda e: self.hide_panel())
        self.btn(ib, "Mic", self.mic).pack(side="left", padx=(self.px(6), 0), ipady=self.px(3))
        self.btn(ib, "Send", self.send_entry, "accent").pack(side="left", padx=(self.px(4), 0), ipady=self.px(3))

        # views
        self.body = tk.Frame(inner, bg=T["panel"])
        self.body.pack(fill="both", expand=True)
        self.build_chat_view()
        self.build_chats_view()
        self.build_customers_view()
        self.build_events_view()
        self.build_memory_view()
        self.update_voice_btn()
        self.update_footer()
        if not self.messages and getattr(self.app, "current_chat", None):
            self.load_chat(self.app.current_chat, render=False)
        for m in self.messages:
            self._render(*m)
        self.update_chat_title()
        self.set_tab(self.tab)

    def build_chat_view(self):
        T = self.T()
        v = tk.Frame(self.body, bg=T["panel"])
        self.chat_view = v
        top = tk.Frame(v, bg=T["panel"])
        top.pack(fill="x", padx=self.px(10), pady=(self.px(6), 0))
        self.btn(top, "+ New chat", self.new_chat, "ghost", small=True).pack(side="right")
        self.chat_title = tk.Label(top, text="New chat", font=(FONT, self.z(9), "bold"), bg=T["panel"], fg=T["text"],
                                   anchor="w", width=1)
        self.chat_title.pack(side="left", fill="x", expand=True)
        qa = tk.Frame(v, bg=T["panel"])
        qa.pack(side="bottom", fill="x", padx=self.px(10))
        for i, (label, cmd) in enumerate([
                ("Read screen", lambda: self.send("what's on my screen")),
                ("WhatsApp", self.prefill_whatsapp),
                ("Quotation", self.prefill_quote),
                ("Tools", None)]):
            b = self.btn(qa, label, cmd)
            if cmd is None:
                b.configure(command=lambda bb=b: self.show_tools(bb))
            b.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else self.px(4), 0))
            qa.grid_columnconfigure(i, weight=1)
        mid = tk.Frame(v, bg=T["bg"])
        mid.pack(fill="both", expand=True, padx=self.px(10), pady=self.px(6))
        sb = tk.Scrollbar(mid, width=self.px(10), relief="flat", bd=0, highlightthickness=0)
        sb.pack(side="right", fill="y")
        self.chat = tk.Text(mid, wrap="word", bg=T["bg"], fg=T["text"], font=(FONT, self.z(10)), relief="flat", bd=0,
                            padx=self.px(8), pady=self.px(8), yscrollcommand=sb.set, cursor="arrow",
                            spacing1=self.px(2), spacing3=self.px(2), insertwidth=0, height=1, highlightthickness=0)
        self.chat.pack(side="left", fill="both", expand=True)
        sb.config(command=self.chat.yview)
        c = self.chat
        c.tag_configure("you_lbl", justify="right", foreground=T["muted"], font=(FONT, self.z(8)), rmargin=self.px(4),
                        spacing1=self.px(8))
        c.tag_configure("you", justify="right", background=T["you"], foreground=T["you_text"],
                        lmargin1=self.px(60), lmargin2=self.px(60), rmargin=self.px(4))
        c.tag_configure("j_lbl", foreground=T["accent"], font=(MONO_FONT, self.z(8), "bold"), spacing1=self.px(8))
        c.tag_configure("jarvis", background=T["card"], foreground=T["text"], lmargin1=self.px(4),
                        lmargin2=self.px(4), rmargin=self.px(40))
        c.tag_configure("sys", foreground=T["muted"], font=(MONO_FONT, self.z(8)), justify="center", spacing1=self.px(6))
        c.bind("<Key>", lambda e: None if (e.state & 4 and e.keysym.lower() in ("c", "a")) else "break")

    # ---------------------------------------------------------------- customers view
    def build_customers_view(self):
        T = self.T()
        v = tk.Frame(self.body, bg=T["panel"])
        self.cust_view = v
        top = tk.Frame(v, bg=T["panel"])
        top.pack(fill="x", padx=self.px(10), pady=(self.px(6), self.px(4)))
        sf = tk.Frame(top, bg=T["border"])
        sf.pack(side="left", fill="x", expand=True)
        self.cust_search = tk.Entry(sf, font=(FONT, self.z(11)), relief="flat", bd=0, bg=T["entry"], fg=T["text"],
                                    insertbackground=T["accent"])
        self.cust_search.pack(fill="x", padx=1, pady=1, ipady=self.px(5), ipadx=self.px(6))
        self.cust_search.bind("<KeyRelease>", lambda e: self.refresh_customers())
        self.btn(top, "+ Add", lambda: self.open_cust_form(None), "accent").pack(side="left", padx=(self.px(6), 0))
        self.cust_form = tk.Frame(v, bg=T["card"])
        self.cust_undo = tk.Frame(v, bg=T["panel"])
        self.cust_list = ScrollList(v, T["panel"], self.k)
        self.cust_list.outer.pack(fill="both", expand=True, padx=self.px(10), pady=(0, self.px(4)))

    def _field(self, parent, label, value=""):
        T = self.T()
        row = tk.Frame(parent, bg=T["card"])
        row.pack(fill="x", padx=self.px(8), pady=self.px(2))
        tk.Label(row, text=label, width=8, anchor="w", font=(FONT, self.z(9)), bg=T["card"], fg=T["muted"]).pack(side="left")
        e = tk.Entry(row, font=(FONT, self.z(11)), relief="flat", bd=0, bg=T["entry"], fg=T["text"],
                     insertbackground=T["accent"])
        e.pack(side="left", fill="x", expand=True, ipady=self.px(3), ipadx=self.px(4))
        if value:
            e.insert(0, value)
        return e

    def open_cust_form(self, cust):
        T = self.T()
        f = self.cust_form
        for w in f.winfo_children():
            w.destroy()
        self.editing = cust["id"] if cust else None
        tk.Label(f, text="Edit customer" if cust else "New customer", font=(FONT, self.z(10), "bold"), bg=T["card"],
                 fg=T["accent"]).pack(anchor="w", padx=self.px(8), pady=(self.px(6), self.px(2)))
        c = cust or {}
        date_txt = ""
        if c.get("date"):
            try:
                date_txt = dt.date.fromisoformat(c["date"]).strftime("%d %b %Y")
            except ValueError:
                pass
        fields = {
            "name": self._field(f, "Name", c.get("name", "")),
            "phone": self._field(f, "Phone", c.get("phone", "")),
            "event": self._field(f, "Event", c.get("event", "")),
            "date": self._field(f, "Date", date_txt),
            "venue": self._field(f, "Venue", c.get("venue", "")),
            "notes": self._field(f, "Notes", (c.get("notes", "") or "").replace("\n", " | ")[:200]),
        }
        fields["phone"].configure(validate="key")
        err = tk.Label(f, text="", font=(FONT, self.z(8)), bg=T["card"], fg=T["danger"])
        err.pack(anchor="w", padx=self.px(8))
        br = tk.Frame(f, bg=T["card"])
        br.pack(fill="x", padx=self.px(8), pady=(self.px(2), self.px(8)))

        def save():
            name = fields["name"].get().strip()
            if not name:
                err.config(text="Please enter a name.")
                fields["name"].focus_set()
                return
            phone = re.sub(r"\D", "", fields["phone"].get())[-10:]
            if fields["phone"].get().strip() and len(phone) != 10:
                err.config(text="Phone should have 10 digits.")
                fields["phone"].focus_set()
                return
            dtext = fields["date"].get().strip()
            d = None
            if dtext:
                d, _ = features.parse_date(dtext)
                if not d:
                    err.config(text="Date not understood. Try 12 Dec 2026.")
                    fields["date"].focus_set()
                    return
            rec = {"name": name, "phone": phone, "event": fields["event"].get().strip(),
                   "date": d.isoformat() if d else "", "venue": fields["venue"].get().strip(),
                   "notes": fields["notes"].get().strip()}
            if self.editing:
                self.app.customers.update(self.editing, **rec)
            else:
                rec["status"] = "lead"
                self.app.customers.add(rec)
            self.close_cust_form()
            self.refresh_all()
            self.flash("SAVED")

        self.btn(br, "Save", save, "accent").pack(side="left")
        self.btn(br, "Cancel", self.close_cust_form).pack(side="left", padx=self.px(6))
        f.pack(fill="x", padx=self.px(10), pady=(0, self.px(6)), before=self.cust_list.outer)
        fields["name"].focus_set()

    def close_cust_form(self):
        self.editing = None
        self.cust_form.pack_forget()

    def customer_card(self, parent, c, in_chat=False):
        T = self.T()
        bg = T["card"]
        card = tk.Frame(parent, bg=bg, highlightthickness=1, highlightbackground=T["border"])
        top = tk.Frame(card, bg=bg)
        top.pack(fill="x", padx=self.px(8), pady=(self.px(6), 0))
        tk.Label(top, text=c.get("name", "Customer"), font=(FONT, self.z(10), "bold"), bg=bg, fg=T["text"]).pack(side="left")
        if c.get("date"):
            try:
                d = dt.date.fromisoformat(c["date"])
                n = (d - dt.date.today()).days
                col = T["warn"] if 0 <= n <= 7 else (T["muted"] if n < 0 else T["accent"])
                tk.Label(top, text=features.friendly_date(d), font=(FONT, self.z(8), "bold"), bg=bg, fg=col).pack(side="right")
            except ValueError:
                pass
        line = " · ".join(x for x in (c.get("event", ""), c.get("venue", ""),
                                      features.pretty_phone(c.get("phone", ""))) if x)
        if line:
            tk.Label(card, text=line, font=(FONT, self.z(9)), bg=bg, fg=T["muted"], anchor="w", justify="left",
                     wraplength=self.px(330)).pack(fill="x", padx=self.px(8))
        acts = tk.Frame(card, bg=bg)
        acts.pack(fill="x", padx=self.px(8), pady=(self.px(4), self.px(6)))
        if c.get("phone"):
            self.btn(acts, "Call", lambda: open_target("tel:+91" + c["phone"]), small=True).pack(side="left")
            self.btn(acts, "WhatsApp", lambda: open_target(features.wa_link(c["phone"])), small=True).pack(
                side="left", padx=self.px(4))
        if not in_chat:
            self.btn(acts, "Edit", lambda: self.open_cust_form(c), small=True).pack(side="left")
            if self.confirm_id == c["id"]:
                conf = tk.Frame(card, bg=bg)
                conf.pack(fill="x", padx=self.px(8), pady=(0, self.px(6)))
                tk.Label(conf, text=f"Delete {c.get('name')}? Their phone, event and notes will be removed.",
                         font=(FONT, self.z(8)), bg=bg, fg=T["danger"], wraplength=self.px(330), justify="left").pack(anchor="w")
                cb = tk.Frame(conf, bg=bg)
                cb.pack(anchor="w", pady=(self.px(3), 0))
                self.btn(cb, "Cancel", self.cancel_confirm, small=True).pack(side="left")
                tk.Frame(cb, bg=bg, width=self.px(60)).pack(side="left")
                self.btn(cb, "Yes, delete", lambda: self.do_delete("customer", c), "danger", small=True).pack(side="left")
            else:
                self.btn(acts, "Delete", lambda: self.ask_confirm(c["id"]), "ghost", small=True).pack(side="right")
        else:
            self.btn(acts, "Open in Customers", lambda: (self.set_tab("customers")), "ghost", small=True).pack(side="right")
        return card

    def refresh_customers(self):
        q = self.cust_search.get().strip() if hasattr(self, "cust_search") else ""
        items = self.app.customers.search(q, limit=200) if q else sorted(
            self.app.customers.active(), key=lambda c: c.get("created", ""), reverse=True)
        self.cust_list.clear()
        T = self.T()
        if not items:
            tk.Label(self.cust_list.inner, text=("No match." if q else "No customers yet.\nTap + Add, or say:\n"
                     "\"save customer Ravi 98765 43210 Haldi on 12 December\""), font=(FONT, self.z(9)),
                     bg=T["panel"], fg=T["muted"], justify="center").pack(pady=self.px(30))
            return
        for c in items:
            self.customer_card(self.cust_list.inner, c).pack(fill="x", pady=self.px(3))

    # ---------------------------------------------------------------- events view
    def build_events_view(self):
        T = self.T()
        v = tk.Frame(self.body, bg=T["panel"])
        self.ev_view = v
        top = tk.Frame(v, bg=T["panel"])
        top.pack(fill="x", padx=self.px(10), pady=(self.px(6), self.px(4)))
        tk.Label(top, text="Upcoming events and bookings", font=(FONT, self.z(9)), bg=T["panel"], fg=T["muted"]).pack(side="left")
        self.btn(top, "+ Add", self.open_event_form, "accent").pack(side="right")
        self.ev_form = tk.Frame(v, bg=T["card"])
        self.ev_list = ScrollList(v, T["panel"], self.k)
        self.ev_list.outer.pack(fill="both", expand=True, padx=self.px(10), pady=(0, self.px(4)))

    def open_event_form(self):
        T = self.T()
        f = self.ev_form
        for w in f.winfo_children():
            w.destroy()
        tk.Label(f, text="New event", font=(FONT, self.z(10), "bold"), bg=T["card"], fg=T["accent"]).pack(
            anchor="w", padx=self.px(8), pady=(self.px(6), self.px(2)))
        title = self._field(f, "Title")
        date = self._field(f, "Date")
        venue = self._field(f, "Venue")
        err = tk.Label(f, text="", font=(FONT, self.z(8)), bg=T["card"], fg=T["danger"])
        err.pack(anchor="w", padx=self.px(8))
        br = tk.Frame(f, bg=T["card"])
        br.pack(fill="x", padx=self.px(8), pady=(self.px(2), self.px(8)))

        def save():
            if not title.get().strip():
                err.config(text="Please enter a title.")
                title.focus_set()
                return
            d, _ = features.parse_date(date.get().strip())
            if not d:
                err.config(text="Please enter a date like 23 Feb 2027.")
                date.focus_set()
                return
            self.app.events.add({"title": title.get().strip(), "date": d.isoformat(), "venue": venue.get().strip()})
            f.pack_forget()
            self.refresh_all()
            self.flash("SAVED")

        self.btn(br, "Save", save, "accent").pack(side="left")
        self.btn(br, "Cancel", f.pack_forget).pack(side="left", padx=self.px(6))
        f.pack(fill="x", padx=self.px(10), pady=(0, self.px(6)), before=self.ev_list.outer)
        title.focus_set()

    def event_card(self, parent, e, in_chat=False):
        T = self.T()
        bg = T["card"]
        card = tk.Frame(parent, bg=bg, highlightthickness=1, highlightbackground=T["border"])
        n = e["days"]
        badge_col = T["danger"] if n == 0 else (T["warn"] if n <= 7 else T["accent"])
        badge = "TODAY" if n == 0 else ("TOMORROW" if n == 1 else (f"{n} DAYS" if n > 0 else "DONE"))
        row = tk.Frame(card, bg=bg)
        row.pack(fill="x", padx=self.px(8), pady=self.px(6))
        tk.Label(row, text=badge, font=(MONO_FONT, self.z(9), "bold"), bg=bg, fg=badge_col, width=9).pack(side="left")
        info = tk.Frame(row, bg=bg)
        info.pack(side="left", fill="x", expand=True)
        tk.Label(info, text=e["title"], font=(FONT, self.z(10), "bold"), bg=bg, fg=T["text"], anchor="w").pack(fill="x")
        sub = features.friendly_date(e["d"]) + (f" · {e['venue']}" if e.get("venue") else "")
        tk.Label(info, text=sub, font=(FONT, self.z(8)), bg=bg, fg=T["muted"], anchor="w").pack(fill="x")
        if not in_chat:
            if e.get("phone"):
                self.btn(row, "WhatsApp", lambda: open_target(features.wa_link(e["phone"])), small=True).pack(side="right")
            if e["source"] == "event":
                if self.confirm_id == e["id"]:
                    conf = tk.Frame(card, bg=bg)
                    conf.pack(fill="x", padx=self.px(8), pady=(0, self.px(6)))
                    tk.Label(conf, text=f"Delete {e['title']}? It will be removed from your events.",
                             font=(FONT, self.z(8)), bg=bg, fg=T["danger"]).pack(anchor="w")
                    cb = tk.Frame(conf, bg=bg)
                    cb.pack(anchor="w", pady=(self.px(3), 0))
                    self.btn(cb, "Cancel", self.cancel_confirm, small=True).pack(side="left")
                    tk.Frame(cb, bg=bg, width=self.px(60)).pack(side="left")
                    self.btn(cb, "Yes, delete", lambda: self.do_delete("event", e), "danger", small=True).pack(side="left")
                else:
                    self.btn(row, "Delete", lambda: self.ask_confirm(e["id"]), "ghost", small=True).pack(side="right")
        return card

    def refresh_events(self):
        evs = self.app.events.all_upcoming(self.app.customers, days=3650)
        self.ev_list.clear()
        T = self.T()
        if not evs:
            tk.Label(self.ev_list.inner, text="No upcoming events.\nTap + Add, or say:\n"
                     "\"add event Radisson wedding on 23 February at Radisson Blu\"", font=(FONT, self.z(9)),
                     bg=T["panel"], fg=T["muted"], justify="center").pack(pady=self.px(30))
            return
        for e in evs:
            self.event_card(self.ev_list.inner, e).pack(fill="x", pady=self.px(3))

    # ---------------------------------------------------------------- delete (two-step + undo)
    def ask_confirm(self, iid):
        self.confirm_id = iid
        plat.alert_beep()
        self.refresh_all()

    def cancel_confirm(self):
        self.confirm_id = None
        self.refresh_all()

    def do_delete(self, kind, item):
        store = self.app.customers if kind == "customer" else self.app.events
        store.delete(item["id"])
        self.confirm_id = None
        label = item.get("name") or item.get("title") or "item"
        self.refresh_all()
        self.show_undo(store, item["id"], label)

    def show_undo(self, store, iid, label):
        T = self.T()
        parent = self.cust_view if self.tab == "customers" else self.ev_view
        bar = tk.Frame(parent, bg=T["card2"])
        tk.Label(bar, text=f"Deleted {label}", font=(FONT, self.z(9)), bg=T["card2"], fg=T["text"]).pack(
            side="left", padx=self.px(8), pady=self.px(4))

        def undo():
            store.undo_delete(iid)
            bar.destroy()
            self.refresh_all()
            self.flash("RESTORED")

        self.btn(bar, "Undo", undo, "accent", small=True).pack(side="right", padx=self.px(6))
        bar.pack(side="bottom", fill="x", padx=self.px(10), pady=self.px(4))
        self.root.after(5000, lambda: bar.winfo_exists() and bar.destroy())

    def refresh_all(self):
        try:
            if self.tab == "chats":
                self.refresh_chats()
            elif self.tab == "memory":
                self.refresh_memory()
            elif self.tab == "customers":
                self.refresh_customers()
            elif self.tab == "events":
                self.refresh_events()
        except Exception:
            pass

    # ---------------------------------------------------------------- tabs & panel placement
    def set_tab(self, key):
        T = self.T()
        self.tab = key
        for k, b in self.tab_btns.items():
            on = k == key
            b.configure(bg=T["accent"] if on else T["card"], fg="#04121f" if on else T["text"],
                        activebackground=T["accent2"])
        for v in (self.chat_view, self.chats_view, self.cust_view, self.ev_view, self.mem_view):
            v.pack_forget()
        {"chat": self.chat_view, "chats": self.chats_view, "customers": self.cust_view, "events": self.ev_view,
         "memory": self.mem_view}[key].pack(fill="both", expand=True)
        self.confirm_id = None
        self.refresh_all()

    def update_footer(self):
        self.foot.config(text=f"{self.hotkey_label} opens this  ·  Esc hides  ·  v{self.version}")

    def update_voice_btn(self):
        self.voice_btn.config(text="Voice: Off" if self.app.speaker.muted else "Voice: On")

    def _p_press(self, e):
        self._pdrag = (e.x_root, e.y_root, self.panel.winfo_x(), self.panel.winfo_y())

    def _p_drag(self, e):
        sx, sy, px, py = self._pdrag
        self.panel.geometry(f"+{px + e.x_root - sx}+{py + e.y_root - sy}")

    def place_panel(self):
        bx, by = self.bubble.winfo_x(), self.bubble.winfo_y()
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        x = bx + self.bsize - self.pw if bx > sw / 2 else bx
        y = by - self.ph - self.px(8) if by > sh / 2 else by + self.bsize + self.px(8)
        x = min(max(self.px(8), x), sw - self.pw - self.px(8))
        y = min(max(self.px(8), y), sh - self.ph - self.px(48))
        self.panel.geometry(f"{self.pw}x{self.ph}+{x}+{y}")

    def show_panel(self, focus=True):
        self.place_panel()
        anim = self.prefs.get("animation", "full")
        try:
            self.panel.attributes("-alpha", 0.0 if anim != "off" else 0.97)
        except Exception:
            pass
        self.panel.deiconify()
        self.panel.lift()
        self.panel_visible = True
        self.refresh_all()
        if anim != "off":
            self._slide_y = self.panel.winfo_y() if hasattr(self, "panel") else 0
            self._fade(0.0)
        if focus:
            self.panel.focus_force()
            self.entry.focus_set()

    def _fade(self, a):
        a = min(0.95, a + 0.12)
        try:
            self.panel.attributes("-alpha", a)
            y0 = getattr(self, "_slide_y", None)
            if y0 is not None:
                off = int(self.px(18) * (1 - a / 0.95) ** 2)
                self.panel.geometry(f"+{self.panel.winfo_x()}+{y0 + off}")
        except Exception:
            return
        if a < 0.95:
            self.root.after(16, lambda: self._fade(a))

    def hide_panel(self):
        self.panel.withdraw()
        self.panel_visible = False

    def toggle_panel(self):
        if self.panel_visible:
            self.hide_panel()
        else:
            self.show_panel()

    # ---------------------------------------------------------------- menus
    def _menu(self):
        T = self.T()
        return tk.Menu(self.root, tearoff=0, bg=T["card"], fg=T["text"], activebackground=T["accent"],
                       activeforeground="#04121f", font=(FONT, self.z(9)))

    def show_menu(self):
        m = self._menu()
        self._theme_var = tk.StringVar(value=self.prefs["theme"])
        self._anim_var = tk.StringVar(value=self.prefs["animation"])
        for name in ("auto", "dark", "light"):
            m.add_radiobutton(label=f"Theme: {name.title()}", value=name, variable=self._theme_var,
                              command=lambda n=name: self.set_theme(n))
        m.add_separator()
        for name in ("full", "subtle", "off"):
            m.add_radiobutton(label=f"Animation: {name.title()}", value=name, variable=self._anim_var,
                              command=lambda n=name: self.set_anim(n))
        m.add_separator()
        self._size_var = tk.StringVar(value=self.prefs.get("text_size", "normal"))
        for name in ("small", "normal", "large", "extra large"):
            m.add_radiobutton(label=f"Text size: {name.title()}", value=name, variable=self._size_var,
                              command=lambda n=name: self.set_size(n))
        m.add_separator()
        brain = "offline" if self.app.saved.get("online_ai_off") else self.app.brain()
        self._ai_var = tk.StringVar(value=brain)
        for val, label in (("auto", "AI: Best available (Claude if key added, else free Gemini)"),
                           ("gemini", "AI: Free Gemini when online"),
                           ("claude", "AI: Claude (paid, pay per question)"),
                           ("offline", "AI: Always offline (private)")):
            m.add_radiobutton(label=label, value=val, variable=self._ai_var, command=lambda v=val: self._set_brain(v))
        self._priv_var = tk.StringVar(value=self.app.cfg.get("privacy", "smart"))
        m.add_radiobutton(label="Privacy: keep customers and money offline", value="smart",
                          variable=self._priv_var, command=lambda: self._set_priv("smart"))
        m.add_radiobutton(label="Privacy: everything may go online", value="off",
                          variable=self._priv_var, command=lambda: self._set_priv("off"))
        m.add_command(label="Connect free Google AI (Gemini key)...", command=lambda: (self.set_tab("chat"), self.gemini_form()))
        m.add_command(label="Add Claude API key (paid)...", command=lambda: (self.set_tab("chat"), self.claude_form()))
        m.add_command(label="Connect billing app...", command=lambda: (self.set_tab("chat"), self.billing_form()))
        m.add_separator()
        self.add_plus_menus(m)
        m.add_separator()
        vm = self._menu()
        cfg = self.app.cfg
        self._veng = tk.StringVar(value=cfg.get("voice_engine", "neural"))
        self._veff = tk.StringVar(value=cfg.get("voice_effect", "hud"))
        self._vspd = tk.StringVar(value="fast" if float(cfg.get("voice_speed", 1.0)) > 1.02 else "normal")
        vm.add_radiobutton(label="Cori - natural British female (offline)", value="neural", variable=self._veng,
                           command=lambda: self._voice(engine="neural"))
        vm.add_radiobutton(label="Windows voice (old)", value="windows", variable=self._veng,
                           command=lambda: self._voice(engine="windows"))
        vm.add_separator()
        vm.add_radiobutton(label="Effect: AI HUD sound", value="hud", variable=self._veff,
                           command=lambda: self._voice(effect="hud"))
        vm.add_radiobutton(label="Effect: Clean", value="clean", variable=self._veff,
                           command=lambda: self._voice(effect="clean"))
        vm.add_separator()
        vm.add_radiobutton(label="Speed: Normal", value="normal", variable=self._vspd,
                           command=lambda: self._voice(speed=1.0))
        vm.add_radiobutton(label="Speed: Faster", value="fast", variable=self._vspd,
                           command=lambda: self._voice(speed=1.1))
        vm.add_separator()
        vm.add_command(label="Test voice", command=self._voice_test)
        m.add_cascade(label="Voice", menu=vm)
        m.add_command(label="Phone access (address and PIN)", command=lambda: self.send("phone access"))
        m.add_command(label="Connect Gmail and Google Calendar", command=lambda: (self.set_tab("chat"), self.google_form()))
        m.add_command(label="Backup now", command=lambda: self.send("backup now"))
        m.add_command(label="Restore from a backup...", command=lambda: self.send("restore backup"))
        m.add_separator()
        m.add_command(label="New chat (old one stays saved)", command=self.new_chat)
        m.add_command(label="Pause / resume listening", command=self.toggle_pause)
        x, y = self.menu_btn.winfo_rootx(), self.menu_btn.winfo_rooty() + self.menu_btn.winfo_height()
        m.tk_popup(x, y)

    def show_tools(self, anchor):
        m = self._menu()
        m.add_command(label="Morning briefing", command=lambda: self.send("morning briefing"))
        m.add_command(label="Weather", command=lambda: self.send("what's the weather"))
        m.add_command(label="News headlines", command=lambda: self.send("news"))
        m.add_command(label="PC health (battery, memory, disk)", command=lambda: self.send("system status"))
        m.add_command(label="Check my email", command=lambda: self.send("check my email"))
        m.add_command(label="Today's calendar", command=lambda: self.send("what's on my calendar today"))
        m.add_command(label="Agent: do a task step by step...", command=lambda: self.prefill("agent: "))
        jm = self._menu()
        jm.add_command(label="HUD mode (full screen)", command=lambda: self.send("hud mode"))
        jm.add_command(label="Start dictation", command=lambda: self.send("start dictation"))
        jm.add_command(label="Watch an area of the screen", command=lambda: self.send("watch this area"))
        jm.add_command(label="Protocols", command=lambda: self.send("list my protocols"))
        jm.add_separator()
        jm.add_command(label="Learn my voice (voice ID)", command=lambda: self.send("learn my voice"))
        jm.add_command(label="Learn my face", command=lambda: self.send("learn my face"))
        jm.add_command(label="Face recognition on/off", command=lambda: self.send(
            "face recognition off" if self.app.opt("face_mode", False) else "face recognition on"))
        jm.add_command(label="Gestures on/off", command=lambda: self.send(
            "gestures off" if self.app.opt("gestures", False) else "gestures on"))
        jm.add_command(label="Conversation mode on/off", command=lambda: self.send(
            "conversation mode off" if self.app.opt("conversation_mode", True) else "conversation mode on"))
        jm.add_command(label="Quiet mode on/off", command=lambda: self.send(
            "quiet mode off" if self.app.opt("quiet_mode", False) else "quiet mode on"))
        m.add_cascade(label="JARVIS powers", menu=jm)
        self.add_tools_menus(m)
        m.add_separator()
        m.add_command(label="Take a screenshot", command=lambda: self.send("take a screenshot"))
        m.add_command(label="Copy text from the screen", command=lambda: self.send("grab text from the screen"))
        m.add_command(label="Copy text from a copied image", command=lambda: self.send("text from the copied image"))
        cm = self._menu()
        cm.add_command(label="Fix English", command=lambda: self.send("fix the copied text"))
        cm.add_command(label="Make it shorter", command=lambda: self.send("shorten the copied text"))
        cm.add_command(label="Translate to Telugu", command=lambda: self.send("translate the copied text to telugu"))
        cm.add_command(label="Translate to English", command=lambda: self.send("translate the copied text to english"))
        cm.add_command(label="Write a reply to it", command=lambda: self.send("reply to the copied message"))
        cm.add_command(label="Explain it", command=lambda: self.send("explain the copied text"))
        m.add_cascade(label="Copied text", menu=cm)
        m.add_separator()
        m.add_command(label="Set a timer...", command=lambda: self.prefill("set a timer for "))
        m.add_command(label="Set an alarm...", command=lambda: self.prefill("set an alarm for "))
        m.add_command(label="Remind me...", command=lambda: self.prefill("remind me at "))
        m.add_command(label="Calculate / GST...", command=lambda: self.prefill("18% GST on "))
        m.add_command(label="Find a file...", command=lambda: self.prefill("find "))
        m.add_command(label="Save a customer...", command=lambda: self.prefill("save customer "))
        m.add_separator()
        m.add_command(label="My notes", command=lambda: self.send("read my notes"))
        m.add_command(label="My reminders", command=lambda: self.send("what are my reminders"))
        m.add_command(label="Upcoming events", command=lambda: self.send("upcoming events"))
        te = getattr(self.app, "lang", "en") == "te"
        m.add_command(label=("Telugu mode: ON (switch off)" if te else "Telugu mode: OFF (switch on)"),
                      command=lambda: self.send("telugu mode off" if te else "telugu mode on"))
        m.tk_popup(anchor.winfo_rootx(), anchor.winfo_rooty() - self.px(10))

    def set_theme(self, name):
        self.prefs["theme"] = name
        self.save_prefs()
        vis = self.panel_visible
        self.build_panel()
        if vis:
            self.show_panel()

    def _set_brain(self, v):
        self.app.set_brain(v)
        self.flash({"auto": "AI: BEST AVAILABLE", "gemini": "AI: FREE GEMINI", "claude": "AI: CLAUDE (PAID)",
                    "offline": "AI: OFFLINE ONLY"}[v])
        import features as F
        if v == "claude" and not F.secret_get("claude_api_key"):
            self.set_tab("chat")
            self.claude_form()

    def claude_form(self):
        T = self.T()
        import features as F
        import datetime as d_
        fr = tk.Frame(self.chat, bg=T["card"], highlightthickness=1, highlightbackground=T["border"])
        tk.Label(fr, text="Claude API key (paid)", font=(FONT, self.z(10), "bold"), bg=T["card"],
                 fg=T["accent"]).pack(anchor="w", padx=self.px(8), pady=(self.px(6), 0))
        month = d_.date.today().strftime("%Y-%m")
        spent = self.app.saved.get("claude_spent", 0.0) if self.app.saved.get("claude_month") == month else 0.0
        cap = float(self.app.cfg.get("claude_monthly_limit_usd", 2.0))
        tk.Label(fr, text="NOT free: Claude API is pay-per-question (about 3 paise per normal question with Claude "
                          "Haiku; minimum top-up USD 5). Get a key at console.anthropic.com > API keys.\n"
                          f"Safety limit: stops at USD {cap:.2f} a month (now used: USD {spent:.3f}), then uses "
                          "free Gemini / offline. Change 'claude_monthly_limit_usd' in Settings.",
                 font=(FONT, self.z(8)), bg=T["card"], fg=T["muted"], wraplength=self.px(330), justify="left").pack(
            anchor="w", padx=self.px(8))
        br0 = tk.Frame(fr, bg=T["card"])
        br0.pack(fill="x", padx=self.px(8), pady=(self.px(4), 0))
        self.btn(br0, "Open the key page", lambda: open_target("https://console.anthropic.com/settings/keys"),
                 small=True).pack(side="left")
        e_key = self._field(fr, "API key")
        e_key.configure(show="•")
        msg = tk.Label(fr, text="", font=(FONT, self.z(8)), bg=T["card"], fg=T["danger"])
        msg.pack(anchor="w", padx=self.px(8))
        br = tk.Frame(fr, bg=T["card"])
        br.pack(fill="x", padx=self.px(8), pady=(self.px(2), self.px(8)))

        def save():
            k = e_key.get().strip()
            if not k.startswith("sk-ant-"):
                msg.config(text="A Claude key starts with sk-ant-. Copy it again from the key page.")
                e_key.focus_set()
                return
            try:
                F.secret_set("claude_api_key", k)
            except Exception as ex:
                msg.config(text=f"Could not save: {ex}")
                return
            fr.destroy()
            self.app.set_brain("claude")
            self.flash("SAVED")
            self.send("hello, which AI is answering?")

        def remove():
            F.secret_set("claude_api_key", "")
            self.app.set_brain("auto")
            fr.destroy()
            self.add_message("sys", "Claude key removed. Using free Gemini when online, else offline.")

        self.btn(br, "Save", save, "accent").pack(side="left")
        self.btn(br, "Cancel", fr.destroy).pack(side="left", padx=self.px(6))
        if F.secret_get("claude_api_key"):
            self.btn(br, "Remove key", remove, "ghost").pack(side="right")
        self._embed(fr)
        self.chat.see("end")
        e_key.focus_set()

    def _voice(self, **kw):
        self.app.set_voice(**kw)
        self.flash("VOICE UPDATED")
        self.root.after(600, self._voice_test)

    def _voice_test(self):
        sp = self.app.speaker
        if sp.en_status == "downloading":
            self.add_message("sys", "Downloading the new voice (about 60 MB, once). It will speak when ready.")
        elif self.app.cfg.get("voice_engine") == "neural" and sp.en_status not in ("ready",):
            self.add_message("sys", f"Natural voice not ready ({sp.en_status}). Using the Windows voice.")
        sp.say(f"Hello {self.app.cfg.get('your_name', '')}. All systems are online. How can I help?",
               wait=False, force=True)

    def _set_priv(self, mode):
        self.app.set_privacy(mode)
        self.flash("PRIVACY: " + ("SMART" if mode == "smart" else "ONLINE ALLOWED"))

    def gemini_form(self):
        T = self.T()
        import features as F
        fr = tk.Frame(self.chat, bg=T["card"], highlightthickness=1, highlightbackground=T["border"])
        tk.Label(fr, text="Connect free Google AI (Gemini)", font=(FONT, self.z(10), "bold"), bg=T["card"],
                 fg=T["accent"]).pack(anchor="w", padx=self.px(8), pady=(self.px(6), 0))
        tk.Label(fr, text="1. Open aistudio.google.com/apikey in Chrome and sign in with Google.\n"
                          "2. Click 'Create API key', copy it, paste it below.\n"
                          "Free, no card needed. Saved safely in Windows Credential Manager.\n"
                          "Note: on the free plan Google may use questions to improve its AI, so with "
                          "'smart privacy' customer and money questions stay offline.",
                 font=(FONT, self.z(8)), bg=T["card"], fg=T["muted"], wraplength=self.px(330), justify="left").pack(
            anchor="w", padx=self.px(8))
        br0 = tk.Frame(fr, bg=T["card"])
        br0.pack(fill="x", padx=self.px(8), pady=(self.px(4), 0))
        self.btn(br0, "Open the key page", lambda: open_target("https://aistudio.google.com/apikey"), small=True).pack(side="left")
        e_key = self._field(fr, "API key")
        e_key.configure(show="•")
        msg = tk.Label(fr, text="", font=(FONT, self.z(8)), bg=T["card"], fg=T["danger"])
        msg.pack(anchor="w", padx=self.px(8))
        br = tk.Frame(fr, bg=T["card"])
        br.pack(fill="x", padx=self.px(8), pady=(self.px(2), self.px(8)))

        def save():
            k = e_key.get().strip()
            if len(k) < 20:
                msg.config(text="That doesn't look like a full key. Copy it again from the key page.")
                e_key.focus_set()
                return
            try:
                F.secret_set("gemini_api_key", k)
            except Exception as ex:
                msg.config(text=f"Could not save: {ex}. Run install.bat again.")
                return
            fr.destroy()
            self.flash("SAVED")
            self.app.saved["online_ai_off"] = False
            self.app.save_state()
            self.send("hello, are you online?")

        def remove():
            try:
                F.secret_set("gemini_api_key", "")
            except Exception:
                pass
            fr.destroy()
            self.add_message("sys", "Gemini key removed. Lalitha is fully offline.")

        self.btn(br, "Save", save, "accent").pack(side="left")
        self.btn(br, "Cancel", fr.destroy).pack(side="left", padx=self.px(6))
        if F.secret_get("gemini_api_key"):
            self.btn(br, "Remove key", remove, "ghost").pack(side="right")
        self._embed(fr)
        self.chat.see("end")
        e_key.focus_set()

    def set_size(self, name):
        self.prefs["text_size"] = name
        self.save_prefs()
        vis = self.panel_visible
        self.build_panel()
        if vis:
            self.show_panel()

    def set_anim(self, name):
        self.prefs["animation"] = name
        self.save_prefs()

    def clear_chat(self):
        self.messages = []
        self.chat.delete("1.0", "end")

    def toggle_pause(self):
        self.app.paused = not self.app.paused
        self.app.set_status("paused" if self.app.paused else "idle")

    def toggle_voice(self):
        self.app.speaker.muted = not self.app.speaker.muted
        if self.app.speaker.muted:
            self.app.speaker.stop()
        self.update_voice_btn()

    # ---------------------------------------------------------------- actions
    def send(self, text):
        text = text.strip()
        if text:
            if self.tab != "chat":
                self.set_tab("chat")
            self.app.submit(text=text)

    def send_entry(self):
        t = self.entry.get().strip()
        if not t:
            return
        self.entry.delete(0, "end")
        self.send(t)

    def prefill(self, text):
        self.set_tab("chat")
        self.entry.delete(0, "end")
        self.entry.insert(0, text)
        self.entry.focus_set()
        self.entry.icursor("end")

    def prefill_whatsapp(self):
        self.prefill("WhatsApp reply to a customer: ")

    def prefill_quote(self):
        self.prefill("quotation for ")
        if not any(r == "sys" and isinstance(d, str) and "quotation for Ravi" in d for r, d in self.messages):
            self.add_message("sys", "Example: quotation for Ravi: haldi backdrop 15000, marigold garland 20 at 450 "
                                    "each, lights 4 at 800, with GST")

    def mic(self):
        if self.app.listener:
            self.app.listener.request()
        else:
            self.add_message("sys", "Microphone is still starting, try again in a few seconds.")

    def copy(self, text):
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.flash("COPIED TO CLIPBOARD")

    def speak(self, text):
        self.app.speaker.say(text, wait=False, force=True)

    def flash(self, text):
        try:
            self.status_lbl.config(text=text)
            self.root.after(1500, lambda: self.status_lbl.config(text=self.status_text(self.status)))
        except Exception:
            pass

    # ---------------------------------------------------------------- chat rendering
    def _embed(self, widget):
        self.chat.window_create("end", window=widget)
        self.chat.insert("end", "\n")

    def _render(self, role, data, engine=None):
        c = self.chat
        T = self.T()
        if role == "you":
            c.insert("end", "\nYOU\n", "you_lbl")
            c.insert("end", f" {data} \n", "you")
        elif role == "jarvis":
            tag = {"online": "  ·  ONLINE AI", "offline": "  ·  OFFLINE AI", "claude": "  ·  CLAUDE"}.get(engine or "", "")
            c.insert("end", f"\n{self.name.upper()}{tag}\n", "j_lbl")
            c.insert("end", f" {data} \n", "jarvis")
            fr = tk.Frame(c, bg=T["bg"])
            self.btn(fr, "Copy", lambda t=data: self.copy(t), "ghost", small=True).pack(side="left", padx=(0, self.px(4)))
            self.btn(fr, "Speak", lambda t=data: self.speak(t), "ghost", small=True).pack(side="left")
            self._embed(fr)
        elif role == "customers":
            for cu in data[:6]:
                self._embed(self.customer_card(c, cu, in_chat=True))
        elif role == "events":
            for e in data[:8]:
                self._embed(self.event_card(c, e, in_chat=True))
        elif role == "files":
            for path in data[:8]:
                fr = tk.Frame(c, bg=T["card"], highlightthickness=1, highlightbackground=T["border"])
                nm = Path(path).name
                tk.Label(fr, text=nm if len(nm) < 42 else nm[:39] + "...", font=(FONT, self.z(9), "bold"), bg=T["card"],
                         fg=T["text"], anchor="w").pack(fill="x", padx=self.px(6), pady=(self.px(4), 0))
                par = str(Path(path).parent)
                tk.Label(fr, text=par if len(par) < 55 else "..." + par[-52:], font=(FONT, self.z(8)), bg=T["card"],
                         fg=T["muted"], anchor="w").pack(fill="x", padx=self.px(6))
                br = tk.Frame(fr, bg=T["card"])
                br.pack(fill="x", padx=self.px(6), pady=(self.px(2), self.px(5)))
                self.btn(br, "Open", lambda p=path: open_target(p), "accent", small=True).pack(side="left")
                self.btn(br, "Show in folder", lambda p=path: self.show_in_folder(p), small=True).pack(
                    side="left", padx=self.px(4))
                self._embed(fr)
        elif role == "links":
            for title, url in data[:8]:
                fr = tk.Frame(c, bg=T["card"], highlightthickness=1, highlightbackground=T["border"])
                tk.Label(fr, text=title, font=(FONT, self.z(9)), bg=T["card"], fg=T["text"], anchor="w", justify="left",
                         wraplength=self.px(300)).pack(side="left", fill="x", expand=True, padx=self.px(6),
                                                       pady=self.px(4))
                self.btn(fr, "Open", lambda u=url: open_target(u), small=True).pack(side="right", padx=self.px(4))
                self._embed(fr)
        elif role == "phone_qr":
            self._embed(self.phone_card(c, data))
        elif role == "restore_list":
            for path in data[:5]:
                self._embed(self.restore_card(c, path))
        else:
            c.insert("end", f"\n{data}\n", "sys")
        c.see("end")

    def phone_card(self, parent, info):
        T = self.T()
        fr = tk.Frame(parent, bg=T["card"], highlightthickness=1, highlightbackground=T["border"])
        tk.Label(fr, text="Open on your iPhone (same Wi-Fi)", font=(FONT, self.z(9), "bold"), bg=T["card"],
                 fg=T["accent"]).pack(anchor="w", padx=self.px(8), pady=(self.px(6), 0))
        try:
            import qrcode
            from PIL import ImageTk
            img = qrcode.make(info["url"]).convert("RGB").resize((self.px(150), self.px(150)))
            self._qr = ImageTk.PhotoImage(img, master=self.root)
            tk.Label(fr, image=self._qr, bg=T["card"]).pack(pady=self.px(4))
            tip = "Scan with the iPhone camera"
        except Exception:
            tip = "Type this address in Safari"
        tk.Label(fr, text=f"{tip}:\n{info['url']}\nPIN: {info['pin']}", font=(FONT, self.z(11)), bg=T["card"],
                 fg=T["text"], justify="center").pack(padx=self.px(8))
        tk.Label(fr, text="Then Share > Add to Home Screen. Works while this PC is on.\n"
                          "If Windows asks about the firewall, click Allow.", font=(FONT, self.z(8)), bg=T["card"],
                 fg=T["muted"], justify="center").pack(padx=self.px(8), pady=(self.px(2), self.px(8)))
        return fr

    def restore_card(self, parent, path):
        T = self.T()
        fr = tk.Frame(parent, bg=T["card"], highlightthickness=1, highlightbackground=T["border"])
        tk.Label(fr, text=Path(path).name, font=(FONT, self.z(9)), bg=T["card"], fg=T["text"]).pack(
            side="left", padx=self.px(6), pady=self.px(4))
        holder = tk.Frame(fr, bg=T["card"])
        holder.pack(side="right", padx=self.px(4))

        def step1():
            for w in holder.winfo_children():
                w.destroy()
            tk.Label(holder, text="Replace today's data?", font=(FONT, self.z(8)), bg=T["card"], fg=T["danger"]).pack(side="left")
            self.btn(holder, "Cancel", step0, small=True).pack(side="left", padx=self.px(4))
            tk.Frame(holder, bg=T["card"], width=self.px(30)).pack(side="left")
            self.btn(holder, "Yes, restore", do, "danger", small=True).pack(side="left")

        def step0():
            for w in holder.winfo_children():
                w.destroy()
            self.btn(holder, "Restore", step1, small=True).pack()

        def do():
            try:
                self.app.restore_from(path)
                self.add_message("sys", "Restored. Your current data was saved first as a 'before-restore' backup.")
                self.refresh_all()
            except Exception as e:
                self.add_message("sys", f"Restore failed: {e}")
            step0()

        step0()
        return fr

    def google_form(self):
        T = self.T()
        import features as F
        fr = tk.Frame(self.chat, bg=T["card"], highlightthickness=1, highlightbackground=T["border"])
        tk.Label(fr, text="Connect Gmail and Google Calendar (free)", font=(FONT, self.z(10), "bold"), bg=T["card"],
                 fg=T["accent"]).pack(anchor="w", padx=self.px(8), pady=(self.px(6), 0))
        tk.Label(fr, text="Gmail: needs a Google App Password (Google Account > Security > 2-Step Verification "
                          "> App passwords). Calendar: Google Calendar on a computer > Settings > your calendar "
                          "> 'Secret address in iCal format'. Saved safely in Windows Credential Manager.",
                 font=(FONT, self.z(8)), bg=T["card"], fg=T["muted"], wraplength=self.px(330), justify="left").pack(
            anchor="w", padx=self.px(8))
        e_addr = self._field(fr, "Gmail", F.secret_get("gmail_address") or "")
        e_pw = self._field(fr, "App pass")
        e_pw.configure(show="•")
        e_ics = self._field(fr, "Calendar")
        msg = tk.Label(fr, text="", font=(FONT, self.z(8)), bg=T["card"], fg=T["danger"])
        msg.pack(anchor="w", padx=self.px(8))
        br = tk.Frame(fr, bg=T["card"])
        br.pack(fill="x", padx=self.px(8), pady=(self.px(2), self.px(8)))

        def save():
            addr, pw, ics = e_addr.get().strip(), e_pw.get().strip(), e_ics.get().strip()
            if addr and "@" not in addr:
                msg.config(text="Please enter the full Gmail address.")
                e_addr.focus_set()
                return
            if ics and not ics.startswith("https://"):
                msg.config(text="The calendar address should start with https://")
                e_ics.focus_set()
                return
            try:
                if addr:
                    F.secret_set("gmail_address", addr)
                if pw:
                    F.secret_set("gmail_app_password", pw)
                if ics:
                    F.secret_set("calendar_ics_url", ics)
            except Exception as ex:
                msg.config(text=f"Could not save: {ex}. Run install.bat again.")
                return
            fr.destroy()
            self.flash("SAVED")
            if addr or pw:
                self.send("check my email")
            if ics:
                self.send("what's on my calendar today")

        self.btn(br, "Save", save, "accent").pack(side="left")
        self.btn(br, "Cancel", fr.destroy).pack(side="left", padx=self.px(6))
        self._embed(fr)
        self.chat.see("end")
        e_addr.focus_set()

    @staticmethod
    def show_in_folder(path):
        try:
            plat.show_in_folder(path)
        except Exception:
            open_target(str(Path(path).parent))

    def add_message(self, role, data, engine=None):
        self.messages.append((role, data, engine))
        self.messages = self.messages[-150:]
        self._render(role, data, engine)

    def stream_piece(self, piece):
        if self.stream_text is None:
            self.chat.mark_set("s0", "end-1c")
            self.chat.mark_gravity("s0", "left")
            self.chat.insert("end", f"\n{self.name.upper()}  ·  ...\n", "j_lbl")
            self.chat.insert("end", " ", "jarvis")
            self.stream_text = ""
        self.stream_text += piece
        self.chat.insert("end", piece, "jarvis")
        self.chat.see("end")

    def stream_end(self, full, engine=None):
        if self.stream_text is not None:
            try:
                self.chat.delete("s0", "end")
            except Exception:
                pass
            self.stream_text = None
        if full:
            self.add_message("jarvis", full, engine)

    # ---------------------------------------------------------------- full-screen HUD
    def show_hud(self, on=True, tv=False):
        if not on:
            if getattr(self, "hud", None):
                self.hud.destroy()
                self.hud = None
            return
        if getattr(self, "hud", None):
            self.hud.destroy()
            self.hud = None
        bg = "#02060d"
        h = tk.Toplevel(self.root)
        h.configure(bg=bg)
        mons = ui_plus.monitors() if tv else []
        other = [m for m in mons if not m[4]]
        if tv and other:
            x, y, sw, sh, _ = other[0]
            h.overrideredirect(True)
            h.geometry(f"{sw}x{sh}+{x}+{y}")
            self.hud_tv = True
        else:
            if tv:
                self.flash("NO SECOND SCREEN - SHOWING HERE")
            h.attributes("-topmost", True)
            try:
                h.attributes("-fullscreen", True)
            except Exception:
                h.state("zoomed")
            sw, sh = h.winfo_screenwidth(), h.winfo_screenheight()
            self.hud_tv = False
        self.hud = h
        size = int(min(sw, sh) * 0.42)
        cv = tk.Canvas(h, width=sw, height=sh, bg=bg, highlightthickness=0)
        cv.pack(fill="both", expand=True)
        self.hud_cv = cv
        rc = tk.Canvas(h, width=size, height=size, bg=bg, highlightthickness=0)
        cv.create_window(sw // 2, int(sh * 0.47), window=rc)
        self.hud_size = size
        self.hud_reactor = Reactor(rc, size, bg, self._logo(int(size * 0.44)))
        self.hud_reactor.boot = 0.0
        self.hud_wave = [0.0] * 120
        self.hud_info = {"weather": "", "events": [], "radar": [], "t": 0, "ticker": [], "rem": [], "mail": None}
        self.hud_tick_x = 0.0
        h.bind("<Escape>", lambda e: self.show_hud(False))
        h.bind("<Button-3>", lambda e: self.show_hud(False))
        rc.bind("<Button-1>", lambda e: self.mic())
        h.focus_force()
        threading.Thread(target=self._hud_fetch, daemon=True).start()
        self._hud_tick()

    def _hud_fetch(self):
        try:
            evs = self.app.events.all_upcoming(self.app.customers, days=30)
            self.hud_info["events"] = [f"{features.friendly_date(e['d']).upper():<12} {e['title'][:28]}" for e in evs[:6]]
            self.hud_info["radar"] = [(e["title"], e["days"]) for e in evs[:12]]
        except Exception:
            pass
        try:
            ex = self.app.hud_extras() if hasattr(self.app, "hud_extras") else {}
            self.hud_info["ticker"] = ex.get("ticker", [])
            self.hud_info["rem"] = ex.get("reminders", [])
            self.hud_info["mail"] = ex.get("mail")
        except Exception:
            pass
        try:
            if features.internet_ok(1.5):
                self.hud_info["weather"] = features.weather(self.app.cfg).split(". Today")[0]
        except Exception:
            pass

    def _hud_tick(self):
        h = getattr(self, "hud", None)
        if not h:
            return
        cv = self.hud_cv
        sw, sh = h.winfo_width() or h.winfo_screenwidth(), h.winfo_height() or h.winfo_screenheight()
        col, dim, txt = STATUS_COLORS.get(self.status, STATUS_COLORS["idle"]), "#0e3a4a", "#bff6ff"
        r = self.hud_reactor
        r.status = self.status
        r.step("full")
        r.level = getattr(self.app.listener, "level", 0.0) if self.app.listener else 0.0
        r.draw("full")
        cv.delete("hud")
        now = dt.datetime.now()
        M = MONO_FONT
        ang = r.angle
        cx, cy = sw // 2, int(sh * 0.47)
        # holographic rings around the reactor
        R0 = self.hud_size / 2
        for i, (k, sp, ext, wdt) in enumerate(((1.12, 0.6, 50, 2), (1.22, -0.35, 80, 1), (1.34, 0.25, 30, 3))):
            rr = R0 * k
            for j in range(4 if i != 1 else 3):
                cv.create_arc(cx - rr, cy - rr, cx + rr, cy + rr, start=(ang * sp + j * (360 / (4 if i != 1 else 3))) % 360,
                              extent=ext, style="arc", outline=col if i != 1 else dim, width=wdt, tags="hud")
        rr = R0 * 1.42
        for k in range(72):
            a = math.radians(k * 5 - ang * 0.2)
            ln = 10 if k % 6 == 0 else 4
            cv.create_line(cx + math.cos(a) * rr, cy + math.sin(a) * rr, cx + math.cos(a) * (rr + ln),
                           cy + math.sin(a) * (rr + ln), fill=dim if k % 6 else col, tags="hud")
        # frame corners
        for (x0, y0, dx, dy) in ((30, 30, 1, 1), (sw - 30, 30, -1, 1), (30, sh - 30, 1, -1), (sw - 30, sh - 30, -1, -1)):
            cv.create_line(x0, y0, x0 + 80 * dx, y0, fill=col, width=2, tags="hud")
            cv.create_line(x0, y0, x0, y0 + 80 * dy, fill=col, width=2, tags="hud")
        # clock + date + weather
        cv.create_text(70, 90, text=now.strftime("%I:%M").lstrip("0"), anchor="w", fill=txt,
                       font=(M, self.z(54), "bold"), tags="hud")
        cv.create_text(74, 150, text=now.strftime("%S  %p   ·   %A %d %B %Y").upper(), anchor="w", fill=col,
                       font=(M, self.z(12)), tags="hud")
        cv.create_text(74, 185, text=self.hud_info.get("weather", "").upper()[:70], anchor="w", fill=txt,
                       font=(M, self.z(11)), tags="hud")
        # comms panel (left middle): mail + reminders
        y0 = int(sh * 0.34)
        cv.create_text(70, y0, text="COMMS", anchor="w", fill=col, font=(M, self.z(12), "bold"), tags="hud")
        mail = self.hud_info.get("mail")
        cv.create_text(70, y0 + 30, text=f"UNREAD MAIL   {mail if mail is not None else '--'}", anchor="w", fill=txt,
                       font=(M, self.z(11)), tags="hud")
        for i, rm in enumerate((self.hud_info.get("rem") or ["NO REMINDERS"])[:3]):
            cv.create_text(70, y0 + 60 + i * 26, text=("REMINDER  " if i == 0 else "          ") + rm.upper()[:34],
                           anchor="w", fill=txt, font=(M, self.z(10)), tags="hud")
        # title
        cv.create_text(sw // 2, 60, text=".".join(self.name.upper()) + "   ·   " + self.status_text(self.status),
                       fill=col, font=(M, self.z(14), "bold"), tags="hud")
        # events (right)
        cv.create_text(sw - 70, 90, text="UPCOMING", anchor="e", fill=col, font=(M, self.z(12), "bold"), tags="hud")
        for i, line in enumerate(self.hud_info.get("events") or ["NO EVENTS IN 30 DAYS"]):
            cv.create_text(sw - 70, 125 + i * 28, text=line, anchor="e", fill=txt, font=(M, self.z(11)), tags="hud")
        # event radar (right bottom): distance = days away, sweep line
        rx, ry, RR = sw - 190, sh - 230, 120
        for k in (1, 2, 3):
            cv.create_oval(rx - RR * k / 3, ry - RR * k / 3, rx + RR * k / 3, ry + RR * k / 3, outline=dim, tags="hud")
        cv.create_line(rx - RR, ry, rx + RR, ry, fill=dim, tags="hud")
        cv.create_line(rx, ry - RR, rx, ry + RR, fill=dim, tags="hud")
        sa = math.radians(ang * 2)
        cv.create_line(rx, ry, rx + math.cos(sa) * RR, ry + math.sin(sa) * RR, fill=col, width=2, tags="hud")
        for i, (title, days) in enumerate(self.hud_info.get("radar") or []):
            a = math.radians((sum(map(ord, title)) * 37) % 360)
            d = RR * min(1.0, max(0.08, days / 30))
            px_, py_ = rx + math.cos(a) * d, ry + math.sin(a) * d
            hot = days <= 3
            cv.create_oval(px_ - 4, py_ - 4, px_ + 4, py_ + 4, fill="#f87171" if hot else col, outline="", tags="hud")
            if i < 4:
                cv.create_text(px_ + 8, py_, text=title.upper()[:14], anchor="w", fill=txt if hot else dim,
                               font=(M, self.z(7)), tags="hud")
        cv.create_text(rx, ry + RR + 18, text="EVENT RADAR · 30 DAYS", fill=col, font=(M, self.z(9)), tags="hud")
        # system (left bottom)
        try:
            import psutil
            cpu, ram = psutil.cpu_percent(), psutil.virtual_memory().percent
            bat = psutil.sensors_battery()
            stats = [("CPU", cpu), ("MEMORY", ram)] + ([("POWER", bat.percent)] if bat else [])
        except Exception:
            stats = []
        for i, (lab, v) in enumerate(stats):
            y = sh - 210 + i * 44
            low = lab == "POWER" and v <= 20
            cv.create_text(70, y, text=f"{lab:<8}{int(v):>3}%", anchor="w", fill=txt, font=(M, self.z(11)), tags="hud")
            cv.create_rectangle(250, y - 7, 250 + 220, y + 7, outline=dim, tags="hud")
            good = (v < 85) if lab != "POWER" else not low
            cv.create_rectangle(250, y - 7, 250 + 220 * v / 100, y + 7, fill=col if good else "#f87171",
                                outline="", tags="hud")
        # voice waveform (bottom centre)
        self.hud_wave = self.hud_wave[1:] + [r.level]
        w0, wy = sw // 2 - 300, sh - 125
        for i, v in enumerate(self.hud_wave):
            hh = 3 + v * 50
            x = w0 + i * 5
            cv.create_line(x, wy - hh, x, wy + hh, fill=col if v > 0.05 else dim, width=2, tags="hud")
        # last exchange
        last = next(((r_, d) for r_, d, *_ in reversed(self.messages) if r_ in ("you", "jarvis")), None)
        if last:
            who = "YOU" if last[0] == "you" else self.name.upper()
            cv.create_text(sw // 2, sh - 75, text=f"{who}: {str(last[1])[:110]}", fill=txt, font=(M, self.z(11)),
                           tags="hud")
        # scrolling ticker (gold, flower prices, headlines)
        items = self.hud_info.get("ticker") or []
        if items:
            line = "      ◆      ".join(items)
            self.hud_tick_x = (self.hud_tick_x + 2) % (len(line) * self.z(10) * 0.75 + sw)
            cv.create_line(30, sh - 48, sw - 30, sh - 48, fill=dim, tags="hud")
            cv.create_text(sw - self.hud_tick_x, sh - 32, text=line.upper(), anchor="w", fill=col,
                           font=(M, self.z(10)), tags="hud")
        cv.create_text(sw // 2, 88, text="ESC TO CLOSE  ·  CLICK REACTOR TO TALK", fill=dim,
                       font=(M, self.z(9)), tags="hud")
        if now.second == 0 and time_ok(self.hud_info):
            threading.Thread(target=self._hud_fetch, daemon=True).start()
        self.root.after(50, self._hud_tick)

    # ---------------------------------------------------------------- select an area of the screen
    def select_area(self, ev, box):
        o = tk.Toplevel(self.root)
        o.attributes("-topmost", True)
        try:
            o.attributes("-fullscreen", True)
        except Exception:
            o.state("zoomed")
        try:
            o.attributes("-alpha", 0.3)
        except Exception:
            pass
        o.configure(bg="black")
        cv = tk.Canvas(o, bg="black", highlightthickness=0, cursor="crosshair")
        cv.pack(fill="both", expand=True)
        cv.create_text(o.winfo_screenwidth() // 2, 60, text="Drag a box around the area to watch  ·  Esc = cancel",
                       fill="white", font=(FONT, 16, "bold"))
        st = {}

        def down(e):
            st["x0"], st["y0"] = e.x_root, e.y_root
            st["r"] = cv.create_rectangle(e.x, e.y, e.x, e.y, outline="#22d3ee", width=3)

        def move(e):
            if "r" in st:
                cv.coords(st["r"], st["x0"] - o.winfo_rootx(), st["y0"] - o.winfo_rooty(), e.x, e.y)

        def up(e):
            if "x0" in st:
                x0, y0, x1, y1 = st["x0"], st["y0"], e.x_root, e.y_root
                if abs(x1 - x0) > 10 and abs(y1 - y0) > 10:
                    sc = plat.screen_scale() if plat.IS_MAC else 1.0
                    box["rect"] = (min(x0, x1) * sc, min(y0, y1) * sc, abs(x1 - x0) * sc, abs(y1 - y0) * sc)
            o.destroy()
            ev.set()

        def cancel(e=None):
            o.destroy()
            ev.set()

        cv.bind("<ButtonPress-1>", down)
        cv.bind("<B1-Motion>", move)
        cv.bind("<ButtonRelease-1>", up)
        o.bind("<Escape>", cancel)
        o.focus_force()

    # ---------------------------------------------------------------- memory
    def build_memory_view(self):
        T = self.T()
        v = tk.Frame(self.body, bg=T["panel"])
        self.mem_view = v
        opts = tk.Frame(v, bg=T["panel"])
        opts.pack(fill="x", padx=self.px(10), pady=(self.px(6), 0))
        self._learn_var = tk.BooleanVar(value=bool(self.app.mem_opt("memory_learn")))
        self._usechats_var = tk.BooleanVar(value=bool(self.app.mem_opt("memory_use_chats")))
        for var, key, label in ((self._learn_var, "memory_learn", "Learn facts from chats"),
                                (self._usechats_var, "memory_use_chats", "Use my other chats in replies")):
            tk.Checkbutton(opts, text=label, variable=var, font=(FONT, self.z(9)), bg=T["panel"], fg=T["text"],
                           selectcolor=T["card"], activebackground=T["panel"], activeforeground=T["text"],
                           command=lambda vv=var, kk=key: self._mem_toggle(kk, vv)).pack(anchor="w")
        top = tk.Frame(v, bg=T["panel"])
        top.pack(fill="x", padx=self.px(10), pady=(self.px(4), self.px(4)))
        sf = tk.Frame(top, bg=T["border"])
        sf.pack(side="left", fill="x", expand=True)
        self.mem_search = tk.Entry(sf, font=(FONT, self.z(11)), relief="flat", bd=0, bg=T["entry"], fg=T["text"],
                                   insertbackground=T["accent"])
        self.mem_search.pack(fill="x", padx=1, pady=1, ipady=self.px(5), ipadx=self.px(6))
        self.mem_search.bind("<KeyRelease>", lambda e: self.refresh_memory())
        self.btn(top, "+ Add", lambda: self.mem_edit(None), "accent", small=True).pack(side="left", padx=(self.px(6), 0))
        self.mem_form = tk.Frame(v, bg=T["card"])
        self.mem_list = ScrollList(v, T["panel"], self.k)
        self.mem_list.outer.pack(fill="both", expand=True, padx=self.px(10), pady=(0, self.px(4)))
        self.mem_confirm = None

    def _mem_toggle(self, key, var):
        self.app.saved[key] = bool(var.get())
        self.app.save_state()
        self.flash("SAVED")

    def mem_edit(self, fact):
        T = self.T()
        f = self.mem_form
        for w in f.winfo_children():
            w.destroy()
        tk.Label(f, text="Edit memory" if fact else "Add to memory", font=(FONT, self.z(9), "bold"), bg=T["card"],
                 fg=T["accent"]).pack(anchor="w", padx=self.px(8), pady=(self.px(4), 0))
        tk.Label(f, text="Example: Marigold garland is ₹450 a kg from Gajuwaka market", font=(FONT, self.z(8)),
                 bg=T["card"], fg=T["muted"]).pack(anchor="w", padx=self.px(8))
        e = self._field(f, "Fact", fact["text"] if fact else "")
        br = tk.Frame(f, bg=T["card"])
        br.pack(fill="x", padx=self.px(8), pady=self.px(6))

        def save():
            t = e.get().strip()
            if len(t) < 3:
                e.focus_set()
                return
            if fact:
                self.app.memory.edit(fact["id"], t)
            else:
                self.app.memory.add(t, "you", self.app.current_chat)
            f.pack_forget()
            self.refresh_memory()
            self.flash("SAVED")

        e.bind("<Return>", lambda ev: save())
        self.btn(br, "Save", save, "accent", small=True).pack(side="left")
        self.btn(br, "Cancel", f.pack_forget, small=True).pack(side="left", padx=self.px(6))
        f.pack(fill="x", padx=self.px(10), pady=(0, self.px(6)), before=self.mem_list.outer)
        e.focus_set()

    def refresh_memory(self):
        if not hasattr(self, "mem_list"):
            return
        T = self.T()
        self.mem_list.clear()
        inner = self.mem_list.inner
        q = self.mem_search.get().strip().lower()
        facts = [f for f in reversed(self.app.memory.active()) if not q or q in f["text"].lower()]
        if not facts:
            tk.Label(inner, text=("No match." if q else "Nothing remembered yet.\nSay: remember that marigold is "
                                  "₹450 a kg\nor let her learn from your chats."), font=(FONT, self.z(9)),
                     bg=T["panel"], fg=T["muted"], justify="center").pack(pady=self.px(30))
            return
        for fct in facts:
            card = tk.Frame(inner, bg=T["card"], highlightthickness=1, highlightbackground=T["border"])
            card.pack(fill="x", pady=self.px(2))
            tk.Label(card, text=fct["text"], font=(FONT, self.z(10)), bg=T["card"], fg=T["text"], anchor="w",
                     justify="left", wraplength=self.px(330)).pack(fill="x", padx=self.px(8), pady=(self.px(5), 0))
            src = "You told me" if fct.get("source") == "you" else "Learned from a chat"
            when = ""
            try:
                when = features.friendly_date(dt.datetime.fromisoformat(fct.get("updated") or fct["created"]))
            except Exception:
                pass
            row = tk.Frame(card, bg=T["card"])
            row.pack(fill="x", padx=self.px(8), pady=(self.px(2), self.px(5)))
            tk.Label(row, text=f"{src} · {when}", font=(FONT, self.z(8)), bg=T["card"], fg=T["muted"]).pack(side="left")
            if self.mem_confirm == fct["id"]:
                self.btn(row, "Yes, delete", lambda ff=fct: self.mem_delete(ff), "danger", small=True).pack(side="right")
                tk.Frame(row, bg=T["card"], width=self.px(30)).pack(side="right")
                self.btn(row, "Cancel", lambda: self._mem_conf(None), small=True).pack(side="right")
                tk.Label(card, text="Delete this memory? Lalitha will stop using it.", font=(FONT, self.z(8)),
                         bg=T["card"], fg=T["danger"], anchor="w").pack(fill="x", padx=self.px(8), pady=(0, self.px(4)))
            else:
                self.btn(row, "Delete", lambda ff=fct: self._mem_conf(ff["id"]), "ghost", small=True).pack(side="right")
                self.btn(row, "Edit", lambda ff=fct: self.mem_edit(ff), small=True).pack(side="right", padx=self.px(4))

    def _mem_conf(self, fid):
        self.mem_confirm = fid
        if fid:
            plat.alert_beep()
        self.refresh_memory()

    def mem_delete(self, fct):
        self.app.memory.delete(fct["id"])
        self.mem_confirm = None
        self.refresh_memory()
        self.show_undo_generic(f"Forgot: {fct['text'][:30]}", lambda: (self.app.memory.undo(fct["id"]),
                                                                      self.refresh_memory()), self.mem_view)

    # ---------------------------------------------------------------- saved chats
    def update_chat_title(self):
        try:
            c = self.app.chats.get(self.app.current_chat)
            t = c["title"] if c else "New chat"
            fname = self.app.chats.folder_name(c.get("folder_id")) if c else None
            self.chat_title.config(text=(f"{fname}  /  " if fname else "") + t)
        except Exception:
            pass

    def load_chat(self, cid, render=True):
        c = self.app.chats.get(cid)
        if not c:
            return
        self.messages = [(m["role"], m["data"], m.get("engine")) for m in c["messages"][-150:]
                         if m["role"] in ("you", "jarvis", "sys", "customers", "events", "files", "links")]
        self.stream_text = None
        if render:
            self.chat.delete("1.0", "end")
            for m in self.messages:
                self._render(*m)
            if not self.messages:
                self._render("sys", "New chat. Type below or say \"Hey Jarvis\".")
            self.update_chat_title()

    def new_chat(self):
        self.app.new_chat()
        self.set_tab("chat")
        self.entry.focus_set()

    def open_chat(self, cid):
        self.app.open_chat(cid)
        self.set_tab("chat")

    def build_chats_view(self):
        T = self.T()
        v = tk.Frame(self.body, bg=T["panel"])
        self.chats_view = v
        top = tk.Frame(v, bg=T["panel"])
        top.pack(fill="x", padx=self.px(10), pady=(self.px(6), self.px(4)))
        sf = tk.Frame(top, bg=T["border"])
        sf.pack(side="left", fill="x", expand=True)
        self.chat_search = tk.Entry(sf, font=(FONT, self.z(11)), relief="flat", bd=0, bg=T["entry"], fg=T["text"],
                                    insertbackground=T["accent"])
        self.chat_search.pack(fill="x", padx=1, pady=1, ipady=self.px(5), ipadx=self.px(6))
        self.chat_search.bind("<KeyRelease>", lambda e: self.refresh_chats())
        self.btn(top, "+ Folder", self.add_folder_row, small=True).pack(side="left", padx=(self.px(6), 0))
        self.btn(top, "+ New", self.new_chat, "accent", small=True).pack(side="left", padx=(self.px(4), 0))
        self.folder_form = tk.Frame(v, bg=T["card"])
        self.chat_list = ScrollList(v, T["panel"], self.k)
        self.chat_list.outer.pack(fill="both", expand=True, padx=self.px(10), pady=(0, self.px(4)))
        self.collapsed = set(self.prefs.get("collapsed_folders", []))
        self.show_archived = False
        self.chat_confirm = None
        self.renaming = None

    def add_folder_row(self, rename_id=None):
        T = self.T()
        f = self.folder_form
        for w in f.winfo_children():
            w.destroy()
        tk.Label(f, text="Rename folder" if rename_id else "New folder", font=(FONT, self.z(9), "bold"), bg=T["card"],
                 fg=T["accent"]).pack(anchor="w", padx=self.px(8), pady=(self.px(4), 0))
        e = self._field(f, "Name", self.app.chats.folder_name(rename_id) if rename_id else "")
        br = tk.Frame(f, bg=T["card"])
        br.pack(fill="x", padx=self.px(8), pady=self.px(6))

        def save():
            name = e.get().strip()
            if not name:
                e.focus_set()
                return
            if rename_id:
                self.app.chats.folder_rename(rename_id, name)
            else:
                self.app.chats.folder_add(name)
            f.pack_forget()
            self.refresh_chats()
            self.update_chat_title()
            self.flash("SAVED")

        e.bind("<Return>", lambda ev: save())
        self.btn(br, "Save", save, "accent", small=True).pack(side="left")
        self.btn(br, "Cancel", f.pack_forget, small=True).pack(side="left", padx=self.px(6))
        f.pack(fill="x", padx=self.px(10), pady=(0, self.px(6)), before=self.chat_list.outer)
        e.focus_set()

    def _section(self, parent, text, folder=None, count=0):
        T = self.T()
        row = tk.Frame(parent, bg=T["panel"])
        row.pack(fill="x", pady=(self.px(8), self.px(2)))
        if folder:
            fid = folder["id"]
            arrow = "+" if fid in self.collapsed else "-"
            lbl = tk.Label(row, text=f"{arrow}  {folder['name'].upper()}  ({count})", font=(MONO_FONT, self.z(9), "bold"),
                           bg=T["panel"], fg=T["accent"], cursor="hand2")
            lbl.pack(side="left")
            lbl.bind("<Button-1>", lambda e: self.toggle_folder(fid))
            if self.chat_confirm == ("folder", fid):
                self.btn(row, "Yes, delete folder", lambda: self.delete_folder(folder), "danger", small=True).pack(side="right")
                tk.Frame(row, bg=T["panel"], width=self.px(30)).pack(side="right")
                self.btn(row, "Cancel", self.cancel_chat_confirm, small=True).pack(side="right")
                tk.Label(parent, text=f"Delete folder {folder['name']}? Its chats are kept and move to 'No folder'.",
                         font=(FONT, self.z(8)), bg=T["panel"], fg=T["danger"], anchor="w").pack(fill="x")
            else:
                self.btn(row, "Delete", lambda: self.ask_chat_confirm(("folder", fid)), "ghost", small=True).pack(side="right")
                self.btn(row, "Rename", lambda: self.add_folder_row(fid), "ghost", small=True).pack(
                    side="right", padx=self.px(4))
        else:
            tk.Label(row, text=text, font=(MONO_FONT, self.z(9), "bold"), bg=T["panel"], fg=T["muted"]).pack(side="left")
        return row

    def toggle_folder(self, fid):
        if fid in self.collapsed:
            self.collapsed.discard(fid)
        else:
            self.collapsed.add(fid)
        self.prefs["collapsed_folders"] = list(self.collapsed)
        self.save_prefs()
        self.refresh_chats()

    def ask_chat_confirm(self, key):
        self.chat_confirm = key
        plat.alert_beep()
        self.refresh_chats()

    def cancel_chat_confirm(self):
        self.chat_confirm = None
        self.refresh_chats()

    def delete_folder(self, folder):
        self.app.chats.folder_delete(folder["id"])
        self.chat_confirm = None
        self.refresh_chats()
        self.update_chat_title()
        self.show_undo_generic(f"Deleted folder {folder['name']}", lambda: self.app.chats.folder_undo(folder["id"]),
                               self.chats_view)

    def show_undo_generic(self, text, undo_fn, parent):
        T = self.T()
        bar = tk.Frame(parent, bg=T["card2"])
        tk.Label(bar, text=text, font=(FONT, self.z(9)), bg=T["card2"], fg=T["text"]).pack(
            side="left", padx=self.px(8), pady=self.px(4))

        def undo():
            undo_fn()
            bar.destroy()
            self.refresh_chats()
            self.update_chat_title()
            self.flash("RESTORED")

        self.btn(bar, "Undo", undo, "accent", small=True).pack(side="right", padx=self.px(6))
        bar.pack(side="bottom", fill="x", padx=self.px(10), pady=self.px(4))
        self.root.after(5000, lambda: bar.winfo_exists() and bar.destroy())

    def chat_row(self, parent, m):
        T = self.T()
        cur = m["id"] == getattr(self.app, "current_chat", None)
        bg = T["card2"] if cur else T["card"]
        card = tk.Frame(parent, bg=bg, highlightthickness=1, highlightbackground=T["accent"] if cur else T["border"])
        card.pack(fill="x", pady=self.px(2))
        top = tk.Frame(card, bg=bg)
        top.pack(fill="x", padx=self.px(8), pady=(self.px(5), 0))
        if self.renaming == m["id"]:
            e = tk.Entry(top, font=(FONT, self.z(10)), relief="flat", bg=T["entry"], fg=T["text"],
                         insertbackground=T["accent"])
            e.insert(0, m["title"])
            e.pack(side="left", fill="x", expand=True, ipady=self.px(3))

            def save(ev=None):
                self.app.chats.update(m["id"], title=e.get())
                self.renaming = None
                self.refresh_chats()
                self.update_chat_title()
                self.app.emit("chats_changed")

            e.bind("<Return>", save)
            e.bind("<Escape>", lambda ev: (setattr(self, "renaming", None), self.refresh_chats()))
            self.btn(top, "Save", save, "accent", small=True).pack(side="left", padx=self.px(4))
            self.btn(top, "Cancel", lambda: (setattr(self, "renaming", None), self.refresh_chats()), small=True).pack(side="left")
            self.root.after(50, e.focus_set)
            return card
        pin = "[Pinned] " if m.get("pinned") else ""
        t = tk.Label(top, text=pin + m["title"], font=(FONT, self.z(10), "bold"), bg=bg, fg=T["text"], anchor="w",
                     cursor="hand2")
        t.pack(side="left", fill="x", expand=True)
        when = ""
        try:
            when = features.friendly_date(dt.datetime.fromisoformat(m["updated"]))
        except Exception:
            pass
        tk.Label(top, text=when, font=(FONT, self.z(8)), bg=bg, fg=T["muted"]).pack(side="right")
        sub = m.get("snippet") or m.get("preview") or ""
        if sub:
            tk.Label(card, text=sub[:90], font=(FONT, self.z(8)), bg=bg, fg=T["muted"], anchor="w",
                     wraplength=self.px(330), justify="left").pack(fill="x", padx=self.px(8))
        acts = tk.Frame(card, bg=bg)
        acts.pack(fill="x", padx=self.px(8), pady=(self.px(3), self.px(5)))
        self.btn(acts, "Open", lambda: self.open_chat(m["id"]), "accent", small=True).pack(side="left")
        if self.chat_confirm == ("chat", m["id"]):
            tk.Label(card, text=f"Delete \"{m['title']}\"? All {m['count']} messages in it will be removed "
                                f"(kept 30 days, Undo for 5 seconds).", font=(FONT, self.z(8)), bg=bg, fg=T["danger"],
                     wraplength=self.px(330), justify="left").pack(fill="x", padx=self.px(8))
            cb = tk.Frame(card, bg=bg)
            cb.pack(anchor="w", padx=self.px(8), pady=(self.px(2), self.px(6)))
            self.btn(cb, "Cancel", self.cancel_chat_confirm, small=True).pack(side="left")
            tk.Frame(cb, bg=bg, width=self.px(60)).pack(side="left")
            self.btn(cb, "Yes, delete", lambda: self.delete_chat(m), "danger", small=True).pack(side="left")
        else:
            more = self.btn(acts, "More", None, small=True)
            more.configure(command=lambda b=more: self.chat_menu(m, b))
            more.pack(side="left", padx=self.px(4))
        for w in (t, card):
            w.bind("<Button-1>", lambda e: self.open_chat(m["id"]))
        return card

    def chat_menu(self, m, anchor):
        menu = self._menu()
        menu.add_command(label="Rename", command=lambda: (setattr(self, "renaming", m["id"]), self.refresh_chats()))
        mv = self._menu()
        mv.add_command(label="No folder", command=lambda: self.move_chat(m, None))
        for f in self.app.chats.folder_list():
            mv.add_command(label=f["name"], command=lambda fid=f["id"]: self.move_chat(m, fid))
        mv.add_separator()
        mv.add_command(label="New folder...", command=self.add_folder_row)
        menu.add_cascade(label="Move to folder", menu=mv)
        menu.add_command(label="Unpin" if m.get("pinned") else "Pin to top",
                         command=lambda: self._chat_update(m, pinned=not m.get("pinned")))
        menu.add_command(label="Unarchive" if m.get("archived") else "Archive",
                         command=lambda: self._chat_update(m, archived=not m.get("archived")))
        menu.add_separator()
        menu.add_command(label="Delete...", command=lambda: self.ask_chat_confirm(("chat", m["id"])))
        menu.tk_popup(anchor.winfo_rootx(), anchor.winfo_rooty() + anchor.winfo_height())

    def _chat_update(self, m, **ch):
        self.app.chats.update(m["id"], **ch)
        self.refresh_chats()
        self.app.emit("chats_changed")
        self.flash("ARCHIVED" if ch.get("archived") else ("PINNED" if ch.get("pinned") else "SAVED"))

    def move_chat(self, m, fid):
        self.app.chats.update(m["id"], folder_id=fid)
        self.refresh_chats()
        self.update_chat_title()
        self.app.emit("chats_changed")
        self.flash("MOVED")

    def delete_chat(self, m):
        self.app.chats.delete(m["id"])
        self.chat_confirm = None
        if m["id"] == self.app.current_chat:
            self.app.new_chat()
        self.refresh_chats()
        self.app.emit("chats_changed")
        self.show_undo_generic(f"Deleted {m['title'][:30]}", lambda: self.app.chats.undo_delete(m["id"]), self.chats_view)

    def refresh_chats(self):
        if not hasattr(self, "chat_list"):
            return
        st = self.app.chats
        self.chat_list.clear()
        inner = self.chat_list.inner
        T = self.T()
        q = self.chat_search.get().strip()
        if q:
            res = st.search(q)
            self._section(inner, f"RESULTS ({len(res)})")
            for m in res:
                self.chat_row(inner, m)
            if not res:
                tk.Label(inner, text="No chat contains that.", font=(FONT, self.z(9)), bg=T["panel"],
                         fg=T["muted"]).pack(pady=self.px(20))
            return
        items = st.listing()
        folders = st.folder_list()
        fids = {f["id"] for f in folders}
        pinned = [m for m in items if m["pinned"]]
        if pinned:
            self._section(inner, "PINNED")
            for m in pinned:
                self.chat_row(inner, m)
        for f in folders:
            its = [m for m in items if m["folder_id"] == f["id"] and not m["pinned"]]
            self._section(inner, "", folder=f, count=len(its))
            if f["id"] not in self.collapsed:
                for m in its:
                    self.chat_row(inner, m)
                if not its:
                    tk.Label(inner, text="Empty. Use More > Move to folder on any chat.", font=(FONT, self.z(8)),
                             bg=T["panel"], fg=T["muted"], anchor="w").pack(fill="x")
        loose = [m for m in items if not m["pinned"] and m["folder_id"] not in fids]
        self._section(inner, "NO FOLDER" if folders else "CHATS")
        for m in loose:
            self.chat_row(inner, m)
        if not items:
            tk.Label(inner, text="No saved chats yet. Everything you ask is saved here automatically.",
                     font=(FONT, self.z(9)), bg=T["panel"], fg=T["muted"], wraplength=self.px(320)).pack(pady=self.px(20))
        arch = st.listing(archived=True)
        if arch:
            row = self._section(inner, f"ARCHIVED ({len(arch)})")
            self.btn(row, "Hide" if self.show_archived else "Show", self.toggle_archived, "ghost", small=True).pack(side="right")
            if self.show_archived:
                for m in arch:
                    self.chat_row(inner, m)

    def toggle_archived(self):
        self.show_archived = not self.show_archived
        self.refresh_chats()

    # ---------------------------------------------------------------- status
    def set_status(self, status):
        self.status = status
        self.reactor.status = status
        self.mini_reactor.status = status
        try:
            self.status_lbl.config(text=self.status_text(status))
        except Exception:
            pass

    # ---------------------------------------------------------------- event loop
    def poll(self):
        try:
            while True:
                kind, data = self.q.get_nowait()
                if kind == "status":
                    self.set_status(data)
                elif kind == "connect_gemini":
                    self.set_tab("chat")
                    self.gemini_form()
                elif kind == "connect_google":
                    self.set_tab("chat")
                    self.google_form()
                elif kind in ("you", "jarvis", "sys", "customers", "events", "files", "links", "phone_qr",
                              "restore_list"):
                    if kind != "you" and self.tab != "chat" and kind in ("jarvis",):
                        pass
                    self.add_message(kind, data)
                elif kind == "jarvis_e":
                    self.add_message("jarvis", data[0], data[1])
                    self.set_caption(str(data[0]), 8)
                elif kind in ui_plus.PLUS_KINDS:
                    self.plus_event(kind, data)
                elif kind == "stream_piece":
                    self.stream_piece(data)
                    self.set_caption((self.stream_text or "")[-300:], 8)
                elif kind == "stream_end_e":
                    self.stream_end(data[0], data[1])
                elif kind == "stream_end":
                    self.stream_end(data)
                elif kind == "load_chat":
                    self.load_chat(data)
                    self.refresh_all()
                elif kind == "hud":
                    self.show_hud(bool(data))
                elif kind == "select_area":
                    self.select_area(*data)
                elif kind == "memory_changed":
                    if self.tab == "memory":
                        self.refresh_memory()
                elif kind == "chats_changed":
                    self.update_chat_title()
                    if self.tab == "chats":
                        self.refresh_chats()
                elif kind == "heard_nothing":
                    self.flash("DIDN'T CATCH THAT - TRY AGAIN")
                elif kind == "hotkey":
                    self.toggle_panel()
                elif kind == "show":
                    if not self.panel_visible:
                        self.show_panel(focus=False)
                elif kind == "tab":
                    self.set_tab(data)
                elif kind == "data_changed":
                    self.refresh_all()
                elif kind == "hide_capture":
                    self._was_visible = self.panel_visible
                    self.panel.withdraw()
                    self.bubble.withdraw()
                    self.root.update_idletasks()
                    self.root.after(250, data.set)
                elif kind == "restore":
                    self.bubble.deiconify()
                    if getattr(self, "_was_visible", False):
                        self.panel.deiconify()
                elif kind == "voice":
                    self.update_voice_btn()
                elif kind == "hotkey_label":
                    self.hotkey_label = data
                    self.update_footer()
        except queue.Empty:
            pass
        self.root.after(30, self.poll)

    def animate(self):
        anim = self.effective_anim()
        self.reactor.step(anim)
        self.reactor.draw(anim)
        if self.panel_visible:
            mr = self.mini_reactor
            mr.angle, mr.pulse, mr.boot, mr.level = (self.reactor.angle, self.reactor.pulse,
                                                     self.reactor.boot, self.reactor.level)
            mr.draw(anim)
            if anim != "off":
                T = self.T()
                w = max(1, self.scan.winfo_width())
                self.scan.delete("all")
                self.scan_x = (self.scan_x + (6 if self.status == "thinking" else 2)) % (w + 120)
                x = self.scan_x - 120
                self.scan.create_line(0, 1, w, 1, fill=T["border"])
                self.scan.create_line(max(0, x), 1, max(0, x + 120), 1,
                                      fill=STATUS_COLORS.get(self.status, T["accent"]), width=2)
        if self.status == "listening" and self.app.listener:
            self.reactor.level = self.reactor.level * 0.7 + self.app.listener.level * 0.3
        try:
            self.plus_tick()
        except Exception:
            pass
        busy = self.status in ("listening", "thinking", "starting") or self.reactor.boot < 1
        delay = 40 if (busy and anim == "full") else (70 if anim != "off" else 250)
        self.root.after(delay, self.animate)

    # ---------------------------------------------------------------- global hotkey
    def hotkey_loop(self):
        if plat.IS_MAC:
            # pynput's global hotkey must run on the main thread on macOS (it queries the
            # keyboard input source via Carbon TSM); on a background thread it crashes the app.
            # So on Mac we skip the global hotkey - use "Hey Jarvis" or click the reactor.
            self.post("hotkey_label", "say Hey Jarvis")
            return
        try:
            import ctypes
            import ctypes.wintypes as wt
        except Exception:
            return
        if not hasattr(ctypes, "windll"):
            return
        user32 = ctypes.windll.user32
        MOD_ALT, MOD_CONTROL, MOD_NOREPEAT = 0x1, 0x2, 0x4000
        label = "Ctrl+Space"
        ok = user32.RegisterHotKey(None, 1, MOD_CONTROL | MOD_NOREPEAT, 0x20)
        if not ok:
            label = "Ctrl+Alt+J"
            ok = user32.RegisterHotKey(None, 1, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, 0x4A)
        if not ok:
            return
        self.post("hotkey_label", label)
        msg = wt.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
            if msg.message == 0x0312:
                self.post("hotkey")
