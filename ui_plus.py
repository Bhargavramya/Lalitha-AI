"""
Lalitha 3.1 widget upgrades: theme colours, live mini-HUD around the reactor, quick-action wheel,
voice wave + live captions, dock anywhere, compact/full size with info card, desktop info card,
suit-up startup animation, HUD on a second screen (TV), billing app form, power-saving reactor.
Mixed into JarvisUI (ui.py).
"""
import datetime as dt
import math
import threading
import time
import tkinter as tk

import features
import plat

WIDGET_THEMES = {
    # name: (idle, listening, thinking, accent2, border)
    "reactor": ("#22d3ee", "#34f5a8", "#fbbf24", "#38bdf8", "#1c4a6e"),
    "ironman": ("#fbbf24", "#f87171", "#fb923c", "#f59e0b", "#7a2e1d"),
    "maroon": ("#f472b6", "#34f5a8", "#fbbf24", "#e11d48", "#6b1d2c"),
    "stealth": ("#e5e7eb", "#a7f3d0", "#fde68a", "#cbd5e1", "#3f4654"),
}
THEME_LABELS = {"reactor": "Arc Reactor (cyan)", "ironman": "Iron Man (red-gold)", "maroon": "Lalitha (maroon)",
                "stealth": "Stealth (white)"}
PLUS_KINDS = ("agent", "caption", "power", "widget_theme", "widget_size", "info_card", "widget_dock", "hud_tv", "billing_form")


def apply_widget_theme(ui_mod, name):
    idle, listen, think, acc2, border = WIDGET_THEMES.get(name, WIDGET_THEMES["reactor"])
    ui_mod.STATUS_COLORS.update({"idle": idle, "listening": listen, "thinking": think, "starting": acc2})
    d = ui_mod.THEMES["dark"]
    d.update(accent=idle, accent2=acc2, border=border)
    lt = ui_mod.THEMES["light"]
    if name == "reactor":
        lt.update(accent="#0891b2", accent2="#0284c7", border="#a9d4ea")
    elif name == "ironman":
        lt.update(accent="#b45309", accent2="#b91c1c", border="#f1c9a5")
    elif name == "maroon":
        lt.update(accent="#8b1d2c", accent2="#be123c", border="#ebc3cb")
    else:
        lt.update(accent="#475569", accent2="#334155", border="#cbd5e1")


def monitors():
    """[(x, y, w, h, primary)] for every screen (Windows); one entry elsewhere."""
    out = []
    if plat.IS_WIN:
        try:
            import ctypes
            import ctypes.wintypes as wt

            class MONITORINFO(ctypes.Structure):
                _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]

            def cb(hmon, hdc, rect, data):
                mi = MONITORINFO()
                mi.cbSize = ctypes.sizeof(MONITORINFO)
                ctypes.windll.user32.GetMonitorInfoW(hmon, ctypes.byref(mi))
                r = mi.rcMonitor
                out.append((r.left, r.top, r.right - r.left, r.bottom - r.top, bool(mi.dwFlags & 1)))
                return True
            proto = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(wt.RECT),
                                       ctypes.c_double)
            ctypes.windll.user32.EnumDisplayMonitors(None, None, proto(cb), 0)
        except Exception:
            pass
    return out


def round_corners(win):
    """Windows 11 rounded corners for a borderless window."""
    if not plat.IS_WIN:
        return
    try:
        import ctypes
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id()) or win.winfo_id()
        pref = ctypes.c_int(2)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(pref), ctypes.sizeof(pref))
    except Exception:
        pass


class UIPlus:
    # ------------------------------------------------------------------ setup (called at the end of __init__)
    def plus_setup(self):
        import sys
        self.ui_mod = sys.modules[type(self).__module__]
        self.power = None
        self.caption_text = ""
        self.caption_until = 0.0
        self.wave = [0.0] * 40
        self.wheel = None
        self.card = None
        self.desk_card = None
        self.card_info = {"t": 0, "weather": "", "events": [], "rem": [], "mail": None}
        self._ring_t = 0
        self.prefs.setdefault("wtheme", getattr(self.app, "saved", {}).get("widget_theme", "reactor"))
        self.prefs.setdefault("full", False)
        self.prefs.setdefault("desk_card", False)
        self.prefs.setdefault("ringhud", True)
        self.bcanvas.bind("<Button-3>", lambda e: self.open_wheel())
        self.bcanvas.bind("<Double-Button-1>", lambda e: self.mic())
        self.build_caption()
        if self.prefs["full"]:
            self.root.after(800, lambda: self.set_full(True, save=False))
        if self.prefs["desk_card"]:
            self.root.after(1000, lambda: self.set_desk_card(True, save=False))
        threading.Thread(target=self.card_fetch_loop, daemon=True, name="card").start()
        if getattr(self.app, "cfg", {}).get("suit_up_startup", True):
            self.root.after(250, self.show_boot)

    # ------------------------------------------------------------------ events from the assistant
    def plus_event(self, kind, data):
        if kind == "agent":
            if data and self.panel_visible:
                self.hide_panel()
            self.flash("SCREEN CONTROL ACTIVE - SAY STOP TO CANCEL" if data else "")
        elif kind == "caption":
            self.set_caption(data or "", 8 if data else 0)
        elif kind == "power":
            self.power = data
        elif kind == "widget_theme":
            self.set_wtheme(data)
        elif kind == "widget_size":
            self.set_full(bool(data))
        elif kind == "info_card":
            self.set_desk_card(bool(data))
        elif kind == "widget_dock":
            self.dock(data)
        elif kind == "hud_tv":
            self.show_hud(bool(data), tv=True)
        elif kind == "billing_form":
            self.set_tab("chat")
            self.show_panel(focus=False)
            self.billing_form()

    def power_low(self):
        p = self.power
        return bool(p and not p.get("plugged") and p.get("pct", 100) <= 20)

    def effective_anim(self):
        anim = self.prefs.get("animation", "full")
        return "subtle" if (anim == "full" and self.power_low()) else anim

    # ------------------------------------------------------------------ theme colours
    def set_wtheme(self, name, save=True):
        apply_widget_theme(self.ui_mod, name)
        self.prefs["wtheme"] = name
        if save:
            self.save_prefs()
        vis = self.panel_visible
        self.build_panel()
        if vis:
            self.show_panel(focus=False)
        self.flash(THEME_LABELS.get(name, name).upper())

    # ------------------------------------------------------------------ mini-HUD ring drawn around the reactor
    def draw_ring_hud(self):
        if not self.prefs.get("ringhud", True):
            return
        cv = self.bcanvas
        cv.delete("ring")
        S, r0 = self.bsize, self.rsize
        cx = cy = S / 2
        col = self.ui_mod.STATUS_COLORS.get("idle")
        dim = "#0e3a4a"
        R = r0 / 2 + self.px(7)
        # battery arc (left side)
        p = self.power
        if p:
            pct = max(0, min(100, p.get("pct", 0)))
            bc = "#f87171" if self.power_low() else ("#34f5a8" if p.get("plugged") else col)
            cv.create_arc(cx - R, cy - R, cx + R, cy + R, start=120, extent=120, style="arc", outline=dim,
                          width=self.px(3), tags="ring")
            cv.create_arc(cx - R, cy - R, cx + R, cy + R, start=240 - 120 * pct / 100, extent=120 * pct / 100,
                          style="arc", outline=bc, width=self.px(3), tags="ring")
        # seconds sweep (right side)
        now = dt.datetime.now()
        cv.create_arc(cx - R, cy - R, cx + R, cy + R, start=-60, extent=120, style="arc", outline=dim,
                      width=self.px(2), tags="ring")
        cv.create_arc(cx - R, cy - R, cx + R, cy + R, start=60 - 120 * (now.second / 60), extent=120 * now.second / 60,
                      style="arc", outline=col, width=self.px(2), tags="ring")
        font = (self.ui_mod.MONO_FONT, max(7, int(self.px(7.5))), "bold")

        def txt(x, y, s, fill=col):
            for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                cv.create_text(x + dx, y + dy, text=s, fill="#02060d", font=font, tags="ring")
            cv.create_text(x, y, text=s, fill=fill, font=font, tags="ring")
        txt(cx, self.px(7), now.strftime("%I:%M").lstrip("0"))
        nxt = self.card_info["events"][0] if self.card_info["events"] else ""
        if nxt:
            txt(cx, S - self.px(7), nxt[:16].upper(), "#bff6ff")
        if p:
            txt(self.px(10), cy, f"{p.get('pct', 0)}", "#f87171" if self.power_low() else col)
        mail = self.card_info.get("mail")
        if mail:
            txt(S - self.px(11), cy, f"{mail if mail < 100 else '99+'}", "#fbbf24")

    # ------------------------------------------------------------------ quick-action wheel
    WHEEL = [("TALK", "mic"), ("HUD", "hud mode"), ("BRIEF", "morning briefing"), ("SNAP", "take a screenshot"),
             ("PEOPLE", "@customers"), ("SCAN", "run diagnostics"), ("LOCK", "lock the pc"), ("CHAT", "@chat")]

    def open_wheel(self):
        if self.wheel is not None:
            self.close_wheel()
            return
        D = self.px(250)
        bx, by = self.bubble.winfo_x() + self.bsize // 2, self.bubble.winfo_y() + self.bsize // 2
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        x, y = min(max(0, bx - D // 2), sw - D), min(max(0, by - D // 2), sh - D)
        w = tk.Toplevel(self.root)
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        key = self.ui_mod.KEY
        if plat.IS_MAC:
            w.configure(bg="systemTransparent")
            try:
                w.attributes("-transparent", True)
            except Exception:
                pass
        else:
            w.configure(bg=key)
            try:
                w.attributes("-transparentcolor", key)
            except Exception:
                pass
        w.geometry(f"{D}x{D}+{x}+{y}")
        cv = tk.Canvas(w, width=D, height=D, bg="systemTransparent" if plat.IS_MAC else key, highlightthickness=0)
        cv.pack()
        self.wheel, self.wcv, self.wD = w, cv, D
        self.wcenter = (D // 2, D // 2)
        self.wstep = 0
        w.bind("<Escape>", lambda e: self.close_wheel())
        w.bind("<FocusOut>", lambda e: self.root.after(150, self.close_wheel))
        w.focus_force()
        self.root.after(6000, lambda ww=w: self.close_wheel() if self.wheel is ww else None)
        self._wheel_anim()

    def _wheel_anim(self):
        if self.wheel is None:
            return
        self.wstep = min(1.0, self.wstep + 0.2)
        cv, D = self.wcv, self.wD
        cx, cy = self.wcenter
        cv.delete("all")
        col = self.ui_mod.STATUS_COLORS.get("idle")
        R = D * 0.38 * (0.4 + 0.6 * self.wstep)
        r = self.px(25)
        cv.create_oval(cx - R - r - 4, cy - R - r - 4, cx + R + r + 4, cy + R + r + 4, outline=col, width=1)
        for i, (lab, act) in enumerate(self.WHEEL):
            a = math.radians(-90 + i * 360 / len(self.WHEEL))
            x, y = cx + math.cos(a) * R, cy + math.sin(a) * R
            tag = f"b{i}"
            cv.create_oval(x - r, y - r, x + r, y + r, fill="#06121f", outline=col, width=2, tags=tag)
            cv.create_text(x, y, text=lab, fill=col, font=(self.ui_mod.MONO_FONT, max(7, int(self.px(7))), "bold"),
                           tags=tag)
            cv.tag_bind(tag, "<Enter>", lambda e, t=tag: self.wcv.itemconfigure(self.wcv.find_withtag(t)[0],
                                                                                fill="#0e3a4a"))
            cv.tag_bind(tag, "<Leave>", lambda e, t=tag: self.wcv.itemconfigure(self.wcv.find_withtag(t)[0],
                                                                                fill="#06121f"))
            cv.tag_bind(tag, "<Button-1>", lambda e, a_=act: self.wheel_do(a_))
        cv.create_oval(cx - 4, cy - 4, cx + 4, cy + 4, fill=col, outline="")
        if self.wstep < 1:
            self.root.after(16, self._wheel_anim)

    def wheel_do(self, act):
        self.close_wheel()
        if act == "mic":
            self.mic()
        elif act == "@customers":
            self.show_panel()
            self.set_tab("customers")
        elif act == "@chat":
            self.show_panel()
            self.set_tab("chat")
        else:
            self.send(act)

    def close_wheel(self):
        if self.wheel is not None:
            try:
                self.wheel.destroy()
            except Exception:
                pass
            self.wheel = None

    # ------------------------------------------------------------------ voice wave + live captions
    def build_caption(self):
        W, Hh = self.px(330), self.px(64)
        c = tk.Toplevel(self.root)
        c.withdraw()
        c.overrideredirect(True)
        c.attributes("-topmost", True)
        try:
            c.attributes("-alpha", 0.93)
        except Exception:
            pass
        c.configure(bg="#04101d")
        cv = tk.Canvas(c, width=W, height=Hh, bg="#04101d", highlightthickness=1,
                       highlightbackground=self.ui_mod.STATUS_COLORS.get("idle"))
        cv.pack()
        self.cap, self.capcv, self.capW, self.capH = c, cv, W, Hh
        self.cap_shown = False
        cv.bind("<Button-1>", lambda e: self.set_caption("", 0))

    def set_caption(self, text, secs=6):
        self.caption_text = text
        self.caption_until = time.time() + secs if text else 0

    def update_caption(self):
        listening = self.status == "listening"
        lv = getattr(self.app.listener, "level", 0.0) if getattr(self.app, "listener", None) else 0.0
        self.wave = self.wave[1:] + [lv if listening else 0.0]
        show = (listening or time.time() < self.caption_until) and not self.panel_visible and \
            self.prefs.get("captions", True)
        if not show:
            if self.cap_shown:
                self.cap.withdraw()
                self.cap_shown = False
            return
        bx, by = self.bubble.winfo_x(), self.bubble.winfo_y()
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        x = min(max(0, bx + self.bsize // 2 - self.capW // 2), sw - self.capW)
        y = by - self.capH - self.px(6) if by > sh / 2 else by + self.bsize + self.px(6)
        if not self.cap_shown:
            self.cap.geometry(f"+{x}+{y}")
            self.cap.deiconify()
            self.cap_shown = True
        else:
            self.cap.geometry(f"+{x}+{y}")
        cv, W, Hh = self.capcv, self.capW, self.capH
        cv.delete("all")
        col = self.ui_mod.STATUS_COLORS.get(self.status, self.ui_mod.STATUS_COLORS["idle"])
        cv.configure(highlightbackground=col)
        if listening:
            n = len(self.wave)
            bw = (W - self.px(20)) / n
            for i, v in enumerate(self.wave):
                h = 2 + v * (Hh * 0.42)
                xx = self.px(10) + i * bw + bw / 2
                cv.create_line(xx, Hh / 2 - h, xx, Hh / 2 + h, fill=col if v > 0.04 else "#0e3a4a",
                               width=max(2, int(bw * 0.55)))
            cv.create_text(W - self.px(8), self.px(9), text="LISTENING", anchor="e", fill=col,
                           font=(self.ui_mod.MONO_FONT, max(7, int(self.px(6.5)))))
        else:
            t = self.caption_text.strip().replace("\n", " ")
            if len(t) > 150:
                t = "..." + t[-147:]
            cv.create_text(self.px(10), Hh / 2, text=t, anchor="w", width=W - self.px(20), fill="#e6f6ff",
                           font=(self.ui_mod.FONT, max(8, self.z(9))))

    # ------------------------------------------------------------------ dock anywhere
    def snap_bubble(self):
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        x, y, s, m = self.bubble.winfo_x(), self.bubble.winfo_y(), self.bsize, self.px(40)
        if x < m:
            x = self.px(6)
        elif x > sw - s - m:
            x = sw - s - self.px(6)
        if y < m:
            y = self.px(6)
        elif y > sh - s - m - self.px(40):
            y = sh - s - self.px(48)
        self.bubble.geometry(f"+{x}+{y}")
        self.prefs["bx"], self.prefs["by"] = x, y
        self.save_prefs()
        self.place_card()

    def dock(self, where):
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        s, m = self.bsize, self.px(6)
        w = where.lower()
        x = m if "left" in w else (sw - s - m if "right" in w else (sw - s) // 2)
        y = m if "top" in w else (sh - s - self.px(48) if "bottom" in w else (sh - s) // 2)
        self.bubble.geometry(f"+{x}+{y}")
        self.prefs["bx"], self.prefs["by"] = x, y
        self.save_prefs()
        if self.panel_visible:
            self.place_panel()
        self.place_card()

    # ------------------------------------------------------------------ info card (full size + desktop card)
    def card_fetch_loop(self):
        while True:
            try:
                ci = self.card_info
                evs = self.app.events.all_upcoming(self.app.customers, days=30)
                ci["events"] = [f"{features.friendly_date(e['d'])}: {e['title']}" for e in evs[:3]]
                ex = self.app.hud_extras() if hasattr(self.app, "hud_extras") else {}
                ci["rem"] = ex.get("reminders", [])
                ci["mail"] = ex.get("mail")
                ci["ticker"] = ex.get("ticker", [])
                if time.time() - ci["t"] > 1800 and features.internet_ok(1.5):
                    ci["t"] = time.time()
                    ci["weather"] = features.weather(self.app.cfg).split(". Today")[0]
                if self.power is None and hasattr(self.app, "power"):
                    self.power = {"pct": self.app.power[0], "plugged": self.app.power[1]}
            except Exception:
                pass
            time.sleep(120)

    def make_card(self, desk=False):
        T = self.T()
        c = tk.Toplevel(self.root)
        c.overrideredirect(True)
        c.attributes("-topmost", not desk)
        try:
            c.attributes("-alpha", 0.94)
        except Exception:
            pass
        c.configure(bg=T["accent"])
        f = tk.Frame(c, bg=T["panel"])
        f.pack(fill="both", expand=True, padx=1, pady=1)
        c.lbls = {}
        for key, fnt, fg in (("time", (self.ui_mod.MONO_FONT, self.z(20), "bold"), T["text"]),
                             ("date", (self.ui_mod.MONO_FONT, self.z(9)), T["accent"]),
                             ("weather", (self.ui_mod.FONT, self.z(9)), T["muted"]),
                             ("events", (self.ui_mod.FONT, self.z(9)), T["text"]),
                             ("rem", (self.ui_mod.FONT, self.z(9)), T["muted"]),
                             ("mail", (self.ui_mod.MONO_FONT, self.z(8)), T["warn"])):
            lb = tk.Label(f, text="", font=fnt, bg=T["panel"], fg=fg, justify="left", anchor="w",
                          wraplength=self.px(230))
            lb.pack(fill="x", padx=self.px(10), pady=(self.px(6) if key == "time" else 0, 0))
            c.lbls[key] = lb
        tk.Frame(f, bg=T["panel"], height=self.px(6)).pack()
        for w in (c, f, *c.lbls.values()):
            w.bind("<Button-1>", lambda e: self.show_panel())
            w.bind("<Button-3>", lambda e, d=desk: self.set_desk_card(False) if d else self.set_full(False))
        round_corners(c)
        if desk:
            c.after(200, lambda: c.lower())
        return c

    def fill_card(self, c):
        if c is None:
            return
        ci, now = self.card_info, dt.datetime.now()
        L = c.lbls
        L["time"].config(text=now.strftime("%I:%M %p").lstrip("0"))
        L["date"].config(text=now.strftime("%A %d %B").upper())
        L["weather"].config(text=ci.get("weather", "")[:90])
        L["events"].config(text="\n".join(ci["events"]) if ci["events"] else "No events in the next 30 days")
        L["rem"].config(text=("Reminders: " + " · ".join(ci["rem"])) if ci.get("rem") else "")
        p = self.power
        bits = []
        if ci.get("mail"):
            bits.append(f"{ci['mail']} UNREAD EMAILS")
        if p:
            bits.append(f"POWER {p.get('pct')}%{' CHARGING' if p.get('plugged') else ''}")
        L["mail"].config(text="  ·  ".join(bits))

    def place_card(self):
        if self.card is None:
            return
        self.card.update_idletasks()
        cw, ch = self.card.winfo_reqwidth(), self.card.winfo_reqheight()
        bx, by = self.bubble.winfo_x(), self.bubble.winfo_y()
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        x = bx - cw - self.px(6) if bx > sw / 2 else bx + self.bsize + self.px(6)
        y = min(max(0, by + self.bsize // 2 - ch // 2), sh - ch - self.px(48))
        self.card.geometry(f"+{max(0, x)}+{y}")

    def set_full(self, on, save=True):
        if on and self.card is None:
            self.card = self.make_card()
            self.fill_card(self.card)
            self.place_card()
        elif not on and self.card is not None:
            self.card.destroy()
            self.card = None
        if save:
            self.prefs["full"] = on
            self.save_prefs()

    def set_desk_card(self, on, save=True):
        if on and self.desk_card is None:
            c = self.make_card(desk=True)
            self.fill_card(c)
            c.update_idletasks()
            sw = self.root.winfo_screenwidth()
            c.geometry(f"+{sw - c.winfo_reqwidth() - self.px(24)}+{self.px(24)}")
            self.desk_card = c
        elif not on and self.desk_card is not None:
            self.desk_card.destroy()
            self.desk_card = None
        if save:
            self.prefs["desk_card"] = on
            self.save_prefs()

    # ------------------------------------------------------------------ called from animate()
    def plus_tick(self):
        self.update_caption()
        if self.card is not None:
            vis = self.card.winfo_viewable()
            if self.panel_visible and vis:
                self.card.withdraw()
            elif not self.panel_visible and not vis:
                self.card.deiconify()
                self.place_card()
        now = time.time()
        if now - self._ring_t > 0.5:
            self._ring_t = now
            self.draw_ring_hud()
            if int(now) % 15 == 0:
                self.fill_card(self.card)
                self.fill_card(self.desk_card)

    # ------------------------------------------------------------------ suit-up startup animation
    def show_boot(self):
        o = tk.Toplevel(self.root)
        o.overrideredirect(True)
        o.attributes("-topmost", True)
        sw, sh = o.winfo_screenwidth(), o.winfo_screenheight()
        o.geometry(f"{sw}x{sh}+0+0")
        try:
            o.attributes("-alpha", 0.94)
        except Exception:
            pass
        o.configure(bg="#02060d")
        cv = tk.Canvas(o, width=sw, height=sh, bg="#02060d", highlightthickness=0)
        cv.pack()
        o.bind("<Button-1>", lambda e: self._boot_end())
        o.bind("<Escape>", lambda e: self._boot_end())
        o.focus_force()
        self.boot_win, self.boot_cv, self.boot_t0 = o, cv, time.time()
        self.boot_lines = None

        def checks():
            try:
                self.boot_lines = self.app.boot_checks()
            except Exception:
                self.boot_lines = [("CORE SYSTEMS", True)]
        threading.Thread(target=checks, daemon=True).start()
        self._boot_tick()

    def _boot_end(self):
        w = getattr(self, "boot_win", None)
        if w is not None:
            try:
                w.destroy()
            except Exception:
                pass
            self.boot_win = None

    def _boot_tick(self):
        o = getattr(self, "boot_win", None)
        if o is None:
            return
        cv = self.boot_cv
        t = time.time() - self.boot_t0
        sw, sh = o.winfo_width() or o.winfo_screenwidth(), o.winfo_height() or o.winfo_screenheight()
        col = self.ui_mod.STATUS_COLORS.get("idle")
        dim = "#0e3a4a"
        M = self.ui_mod.MONO_FONT
        cv.delete("all")
        cx, cy = sw * 0.36, sh / 2
        # expanding rings
        for i in range(5):
            r = (t * 220 + i * 70) % (min(sw, sh) * 0.55)
            cv.create_oval(cx - r, cy - r, cx + r, cy + r, outline=col if i % 2 == 0 else dim, width=1)
        # rotating arcs
        for k, (rr, sp, ext) in enumerate(((150, 90, 70), (115, -140, 110), (80, 220, 50))):
            for j in range(3):
                cv.create_arc(cx - rr, cy - rr, cx + rr, cy + rr, start=(t * sp + j * 120) % 360, extent=ext,
                              style="arc", outline=col, width=3 if k == 0 else 2)
        core = 34 + 6 * math.sin(t * 6)
        cv.create_oval(cx - core, cy - core, cx + core, cy + core, fill=col, outline="")
        cv.create_oval(cx - core * 0.45, cy - core * 0.45, cx + core * 0.45, cy + core * 0.45, fill="#ffffff", outline="")
        # scan line
        y = (t * 500) % sh
        cv.create_line(0, y, sw, y, fill=dim, width=2)
        # title + checks
        tx = sw * 0.6
        cv.create_text(tx, sh * 0.2, text=".".join(self.name.upper()), anchor="w", fill=col,
                       font=(M, self.z(30), "bold"))
        cv.create_text(tx, sh * 0.2 + self.px(42), text=f"SUIT-UP SEQUENCE  ·  v{self.version}", anchor="w", fill=dim,
                       font=(M, self.z(11)))
        lines = self.boot_lines or []
        shown = int(max(0, t - 0.6) / 0.32)
        for i, (lab, ok) in enumerate(lines[:shown]):
            yy = sh * 0.32 + i * self.px(30)
            cv.create_text(tx, yy, text=f"{'[ OK ]' if ok else '[ !! ]'}  {lab}", anchor="w",
                           fill=col if ok else "#fbbf24", font=(M, self.z(12)))
        total = max(len(lines), 8)
        prog = min(1.0, shown / total) if lines else min(0.3, t / 4)
        bw = sw * 0.3
        cv.create_rectangle(tx, sh * 0.8, tx + bw, sh * 0.8 + 8, outline=dim)
        cv.create_rectangle(tx, sh * 0.8, tx + bw * prog, sh * 0.8 + 8, fill=col, outline="")
        done = lines and shown >= len(lines)
        if done:
            cv.create_text(tx, sh * 0.8 + self.px(30), text="ALL SYSTEMS ONLINE", anchor="w", fill=col,
                           font=(M, self.z(14), "bold"))
        cv.create_text(sw / 2, sh - self.px(30), text="CLICK TO SKIP", fill=dim, font=(M, self.z(9)))
        if (done and t > 0.6 + len(lines) * 0.32 + 1.2) or t > 12:
            a = 0.94
            try:
                a = float(o.attributes("-alpha"))
            except Exception:
                pass
            if a <= 0.1:
                self._boot_end()
                return
            try:
                o.attributes("-alpha", a - 0.12)
            except Exception:
                self._boot_end()
                return
        self.root.after(33, self._boot_tick)

    # ------------------------------------------------------------------ billing app form
    def billing_form(self):
        T = self.T()
        F = features
        fr = tk.Frame(self.chat, bg=T["card"], highlightthickness=1, highlightbackground=T["border"])
        tk.Label(fr, text="Connect your billing app", font=(self.ui_mod.FONT, self.z(10), "bold"), bg=T["card"],
                 fg=T["accent"]).pack(anchor="w", padx=self.px(8), pady=(self.px(6), 0))
        tk.Label(fr, text="Your app needs the small Lalitha API (see BILLING_API_SPEC.txt in the Lalitha folder).\n"
                          "Create a secret API key in your app, then paste the address and key here.\n"
                          "The key is saved safely in the system password store, never in a file.",
                 font=(self.ui_mod.FONT, self.z(8)), bg=T["card"], fg=T["muted"], wraplength=self.px(330),
                 justify="left").pack(anchor="w", padx=self.px(8))
        e_url = self._field(fr, "App address", self.app.cfg.get("billing_url", "https://www.app.bbhargav.com"))
        e_key = self._field(fr, "API key")
        e_key.configure(show="•")
        msg = tk.Label(fr, text="", font=(self.ui_mod.FONT, self.z(8)), bg=T["card"], fg=T["danger"])
        msg.pack(anchor="w", padx=self.px(8))
        br = tk.Frame(fr, bg=T["card"])
        br.pack(fill="x", padx=self.px(8), pady=(self.px(2), self.px(8)))

        def save():
            url, key = e_url.get().strip(), e_key.get().strip()
            if not url or len(key) < 12:
                msg.config(text="Please enter the address and the full key.")
                return
            F.secret_set("billing_api_key", key)
            self.app.cfg["billing_url"] = url
            try:
                import json
                cfgp = self.app_dir_config()
                data = json.loads(cfgp.read_text(encoding="utf-8")) if cfgp.exists() else {}
                data["billing_url"] = url
                cfgp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
            except Exception:
                pass
            fr.destroy()
            self.flash("BILLING APP SAVED")
            self.send("sales today")

        def remove():
            F.secret_set("billing_api_key", "")
            fr.destroy()
            self.add_message("sys", "Billing app disconnected.")

        self.btn(br, "Save", save, "accent").pack(side="left")
        self.btn(br, "Cancel", fr.destroy).pack(side="left", padx=self.px(6))
        if F.secret_get("billing_api_key"):
            self.btn(br, "Disconnect", remove, "ghost").pack(side="right")
        self._embed(fr)
        self.chat.see("end")
        e_key.focus_set()

    def app_dir_config(self):
        from pathlib import Path
        return Path(self.prefs_path).parent.parent / "config.json"

    # ------------------------------------------------------------------ menus
    def add_plus_menus(self, m):
        wm = self._menu()
        for k, lab in THEME_LABELS.items():
            wm.add_radiobutton(label=lab, value=k, variable=self._wtheme_var(), command=lambda k=k: self.set_wtheme(k))
        wm.add_separator()
        wm.add_command(label="Compact (reactor only)" if self.prefs.get("full") else "Full (reactor + info card)",
                       command=lambda: self.set_full(not self.prefs.get("full")))
        wm.add_command(label="Hide desktop info card" if self.prefs.get("desk_card") else "Show desktop info card",
                       command=lambda: self.set_desk_card(not self.prefs.get("desk_card")))
        wm.add_command(label="Hide mini-HUD ring" if self.prefs.get("ringhud", True) else "Show mini-HUD ring",
                       command=self._toggle_ring)
        wm.add_command(label="Hide live captions" if self.prefs.get("captions", True) else "Show live captions",
                       command=self._toggle_captions)
        dm = self._menu()
        for w in ("top left", "top right", "bottom left", "bottom right", "left", "right"):
            dm.add_command(label=w.capitalize(), command=lambda w=w: self.dock(w))
        wm.add_cascade(label="Dock widget", menu=dm)
        wm.add_separator()
        wm.add_command(label="Play suit-up animation", command=self.show_boot)
        wm.add_command(label="HUD on second screen / TV", command=lambda: self.show_hud(True, tv=True))
        m.add_cascade(label="Widget style", menu=wm)

    def _wtheme_var(self):
        if not hasattr(self, "_wtv"):
            self._wtv = tk.StringVar(master=self.root)
        self._wtv.set(self.prefs.get("wtheme", "reactor"))
        return self._wtv

    def _toggle_ring(self):
        self.prefs["ringhud"] = not self.prefs.get("ringhud", True)
        self.save_prefs()
        self.bcanvas.delete("ring")

    def _toggle_captions(self):
        self.prefs["captions"] = not self.prefs.get("captions", True)
        self.save_prefs()

    def add_tools_menus(self, m):
        tm = self._menu()
        for lab, cmd in (("Run diagnostics (threat scan)", "run diagnostics"), ("Business report", "business report"),
                         ("Check competitors", "check competitors"), ("Pending payments (billing app)", "pending payments"),
                         ("Expenses this month", "expenses this month"), ("Birthdays this week", "birthdays this week"),
                         ("Gold and market prices", "market update"), ("Send tomorrow's job sheet to the team",
                                                                       "send tomorrow's job sheet to the team")):
            tm.add_command(label=lab, command=lambda c=cmd: self.send(c))
        tm.add_separator()
        for lab, pre in (("Mission mode for an event...", "prepare for "), ("Decor ideas...", "decor ideas for "),
                         ("Find photos...", "find photos of "), ("Instagram post...", "instagram post for "),
                         ("Explain a document...", "explain the "), ("Translate...", "how do you say ")):
            tm.add_command(label=lab, command=lambda p=pre: self.prefill(p))
        tm.add_command(label="Explain the copied document", command=lambda: self.send("explain the copied document"))
        tm.add_separator()
        a = self.app
        tog = (("Call notes", "call_rec", "stop call notes", "start call notes", None),
               ("Live translator", "translator", "stop translator", "start translator", None),
               ("Telugu voice commands", "telugu_voice", "telugu voice off", "telugu voice on", "opt"),
               ("Intruder alert", "intruder_alert", "intruder alert off", "intruder alert on", "opt"),
               ("Night watch", "night_watch", "night watch off", "night watch on", "opt"))
        for lab, key, off, on, kind in tog:
            cur = a.opt(key, False) if kind == "opt" else bool(getattr(a, key, None))
            tm.add_command(label=f"{lab}: {'ON (turn off)' if cur else 'OFF (turn on)'}",
                           command=lambda c=(off if cur else on): self.send(c))
        tm.add_separator()
        tm.add_separator()
        tm.add_command(label="Update Lalitha (get the latest)", command=lambda: self.send("update yourself"))
        tm.add_command(label="Set up iPhone push alerts", command=lambda: self.send("set up phone alerts"))
        tm.add_command(label="Use Lalitha away from home", command=lambda: self.send("remote access"))
        tm.add_command(label="Connect billing app...", command=lambda: self.send("connect my billing app"))
        tm.add_command(label="Emergency contacts", command=lambda: self.send("list my emergency contacts"))
        m.add_cascade(label="v3.1 powers", menu=tm)
