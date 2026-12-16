"""Wardrobe VII window, the FF7 costume manager.

Three pages: Costumes (every costume of either game; everything you do to a costume is on its
right-click menu), Setup and Help. Every long job runs on a worker thread and reports through one
queue, so the window never freezes.
"""
import os, sys, glob, threading, queue, traceback, re, shutil
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import tkinter.font as tkfont
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wardrobe
from character_filter import matches_character_filter, update_character_selection
import costume_menu
import manage
import remakemods
import stability
from physics_names import physics_label

APP = getattr(wardrobe, "APP_NAME", "Wardrobe VII")
TAGLINE = getattr(wardrobe, "APP_TAGLINE", "FF7 Costume Manager")
VERSION = getattr(wardrobe, "VERSION", "1.0")
OLD, NEW = getattr(wardrobe, "OLD_FORMAT", "1.004"), getattr(wardrobe, "NEW_FORMAT", "1.005")
AUTO = "Auto-detect"

# Rebirth-inspired field console: cool steel surfaces, cyan focus, restrained alerts.
BG, SIDE, CARD, CARD2, LINE = "#0b111b", "#0a1421", "#111d2b", "#172638", "#2a3d52"
TEXT, MUTED, FAINT = "#edf4fa", "#b3c3d2", "#8298ad"
ACCENT, ACCENT_HI, ACCENT_LO = "#55c8ed", "#8be0f7", "#1c536b"
WARN, ERR, OK, INFO = "#f1bd62", "#f27c78", "#61d5b8", "#91c5f5"
# one spacing scale for the whole window: GAP between controls, SECTION between cards, PAGE around pages
GAP, SECTION, PAGE = 8, 16, 32


def _url_parts(text):
    """Split setup help text into display text and clickable URL segments."""
    parts = []
    end = 0
    for match in re.finditer(r"https?://[^\s]+", text):
        url = match.group().rstrip(".,;:)")
        if match.start() > end:
            parts.append((text[end:match.start()], None))
        if url:
            parts.append((url, url))
            end = match.start() + len(url)
        else:
            end = match.end()
    if end < len(text):
        parts.append((text[end:], None))
    return parts


def _dpi():
    try:
        import ctypes; ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass


class App(tk.Tk):
    def __init__(self):
        _dpi()
        super().__init__()
        self.title(f"{APP}  ·  {TAGLINE}  ·  {VERSION}")
        self.configure(bg=BG)
        self.geometry("1320x900"); self.minsize(1080, 820)
        self.q = queue.Queue(); self.jobs = 0; self._busy_buttons = set()
        self._fonts(); self._style()
        self.pages = {}; self.nav = {}
        side = tk.Frame(self, bg=SIDE, width=220); side.pack(side="left", fill="y"); side.pack_propagate(False)
        self.body = tk.Frame(self, bg=BG); self.body.pack(side="left", fill="both", expand=True)
        self._sidebar(side)
        self.page_costumes(); self.page_setup(); self.page_help()
        self.show("costumes")
        self.after(80, self.pump)
        self.after(400, self.health)

    # ------------------------------------------------------------ look and feel
    def _fonts(self):
        have = set(tkfont.families())
        fam = next((f for f in ("Segoe UI", "Noto Sans", "DejaVu Sans") if f in have), tkfont.nametofont("TkDefaultFont").actual("family"))
        semi = "Segoe UI Semibold" if "Segoe UI Semibold" in have else fam
        bold = "normal" if semi != fam else "bold"
        self.f_body = (fam, 10); self.f_small = (fam, 9); self.f_label = (semi, 10, bold)
        self.f_title = (semi, 20, bold); self.f_sub = (fam, 10); self.f_card = (semi, 11, bold)
        self.f_brand = (semi, 15, bold); self.f_nav = (fam, 11); self.f_caps = (fam, 8, "bold")
        self.f_mono = (next((f for f in ("Cascadia Mono", "Consolas", "DejaVu Sans Mono") if f in have), "TkFixedFont"), 9)
        self.option_add("*Font", self.f_body)

    def _style(self):
        s = ttk.Style(self); s.theme_use("clam")
        s.configure(".", background=BG, foreground=TEXT, fieldbackground=CARD2, bordercolor=LINE,
                    lightcolor=LINE, darkcolor=LINE, troughcolor=CARD2, focuscolor=ACCENT, font=self.f_body)
        s.configure("Card.TFrame", background=CARD)
        s.configure("TLabel", background=CARD, foreground=TEXT)
        s.configure("Muted.TLabel", background=CARD, foreground=MUTED, font=self.f_small)
        s.configure("Field.TLabel", background=CARD, foreground=MUTED, font=self.f_label)
        s.configure("TEntry", fieldbackground=CARD2, foreground=TEXT, insertcolor=TEXT, padding=(10, 6), bordercolor=LINE)
        s.map("TEntry", bordercolor=[("focus", ACCENT)], lightcolor=[("focus", ACCENT)])
        s.configure("TCombobox", fieldbackground=CARD2, background=CARD2, foreground=TEXT, arrowcolor=MUTED, padding=(10, 6))
        s.map("TCombobox", fieldbackground=[("readonly", CARD2)], foreground=[("readonly", TEXT)],
              selectbackground=[("readonly", CARD2)], selectforeground=[("readonly", TEXT)],
              bordercolor=[("focus", ACCENT)], arrowcolor=[("hover", TEXT)])
        self.option_add("*TCombobox*Listbox.background", CARD2); self.option_add("*TCombobox*Listbox.foreground", TEXT)
        self.option_add("*TCombobox*Listbox.selectBackground", ACCENT_LO); self.option_add("*TCombobox*Listbox.font", self.f_body)
        for name, bg, fg, hi in (("Accent", ACCENT, "#071b26", ACCENT_HI), ("Ghost", CARD2, TEXT, LINE), ("Danger", "#3b2228", "#ffd0ca", "#593039")):
            s.configure(f"{name}.TButton", background=bg, foreground=fg, bordercolor=bg, lightcolor=bg, darkcolor=bg,
                        padding=(16, 6), font=self.f_label, focusthickness=0, width=-10, anchor="center")
            s.map(f"{name}.TButton", background=[("disabled", CARD2), ("pressed", hi), ("active", hi)],
                  foreground=[("disabled", FAINT)], bordercolor=[("active", hi)], lightcolor=[("active", hi)], darkcolor=[("active", hi)])
        s.configure("Small.Ghost.TButton", padding=(12, 4), font=self.f_small, width=-8)
        s.configure("TCheckbutton", background=CARD, foreground=TEXT, indicatorbackground=CARD2, indicatorforeground="#071b26",
                    indicatormargin=(0, 0, 8, 0), padding=(0, 4), font=self.f_label)
        s.map("TCheckbutton", indicatorbackground=[("disabled", CARD), ("selected", ACCENT), ("active", LINE)],
              foreground=[("disabled", FAINT)], background=[("active", CARD)])
        s.configure("Horizontal.TProgressbar", troughcolor=BG, background=ACCENT, bordercolor=BG, lightcolor=ACCENT, darkcolor=ACCENT, thickness=4)
        s.configure("Treeview", background=CARD, fieldbackground=CARD, foreground=TEXT, rowheight=34, bordercolor=CARD, font=self.f_body)
        s.map("Treeview", background=[("selected", ACCENT_LO)], foreground=[("selected", TEXT)])
        s.configure("Thumb.Treeview", rowheight=46)
        s.map("Thumb.Treeview", background=[("selected", ACCENT_LO)], foreground=[("selected", TEXT)])
        s.configure("Treeview.Heading", background=CARD2, foreground=MUTED, font=self.f_label, relief="flat", padding=(8, 6))
        s.map("Treeview.Heading", background=[("active", LINE)])
        # slim arrowless scrollbar
        s.layout("Vertical.TScrollbar", [("Vertical.Scrollbar.trough", {"sticky": "ns", "children":
                 [("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})])
        s.configure("Vertical.TScrollbar", background=LINE, troughcolor=CARD, bordercolor=CARD, lightcolor=LINE, darkcolor=LINE,
                    width=8, gripcount=0, relief="flat")
        s.map("Vertical.TScrollbar", background=[("active", FAINT)], lightcolor=[("active", FAINT)], darkcolor=[("active", FAINT)])
        s.configure("Horizontal.TScrollbar", background=LINE, troughcolor=CARD, bordercolor=CARD, lightcolor=LINE, darkcolor=LINE,
                    width=8, gripcount=0, relief="flat")
        s.map("Horizontal.TScrollbar", background=[("active", FAINT)], lightcolor=[("active", FAINT)], darkcolor=[("active", FAINT)])
        # drawn check boxes (clam's default is an X)
        self._img = {k: self._box(*v) for k, v in dict(off=(CARD2, LINE, False), on=(ACCENT, ACCENT, True),
                     hov=(CARD2, MUTED, False), dis=(CARD, LINE, False), dison=(ACCENT_LO, ACCENT_LO, True)).items()}
        s.element_create("Slick.indicator", "image", self._img["off"], ("disabled", "selected", self._img["dison"]),
                         ("disabled", self._img["dis"]), ("selected", self._img["on"]), ("active", self._img["hov"]), sticky="w")
        s.layout("TCheckbutton", [("Checkbutton.padding", {"sticky": "nswe", "children": [
            ("Slick.indicator", {"side": "left", "sticky": ""}),
            ("Checkbutton.label", {"side": "left", "sticky": "nswe", "children": [("Checkbutton.text", {"sticky": "nswe"})]})]})])
        s.configure("TCheckbutton", padding=(0, 4, 0, 4))
        s.configure("Bg.TCheckbutton", background=BG); s.map("Bg.TCheckbutton", background=[("active", BG)])

    def _box(self, fill, edge, tick, n=18):
        img = tk.PhotoImage(width=n + 10, height=n)
        for y in range(n):
            row = []
            for x in range(n):
                border = x in (0, n - 1) or y in (0, n - 1)
                row.append(edge if border else fill)
            img.put("{" + " ".join(row) + "}", to=(0, y))
        for x, y in ((0, 0), (n - 1, 0), (0, n - 1), (n - 1, n - 1)): img.transparency_set(x, y, True)
        if tick:
            pts = [(4, 9), (7, 12), (13, 5)]
            for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
                for i in range(41):
                    x = round(x0 + (x1 - x0) * i / 40); y = round(y0 + (y1 - y0) * i / 40)
                    img.put("#071b26", to=(x, y, x + 2, y + 2))
        return img

    def _sidebar(self, side):
        b = tk.Frame(side, bg=SIDE); b.pack(fill="x", padx=22, pady=(24, 20))
        r = tk.Frame(b, bg=SIDE); r.pack(anchor="w")
        tk.Label(r, text="Wardrobe", font=self.f_brand, fg=TEXT, bg=SIDE).pack(side="left")
        tk.Label(r, text=" VII", font=self.f_brand, fg=ACCENT, bg=SIDE).pack(side="left")
        tk.Label(b, text=TAGLINE.upper(), font=self.f_caps, fg=FAINT, bg=SIDE).pack(anchor="w", pady=(3, 0))
        tk.Frame(b, bg=ACCENT, height=2, width=46).pack(anchor="w", pady=(10, 0))
        tk.Frame(side, bg=SIDE, height=10).pack(fill="x")
        self._navitem(side, "costumes", "Costumes")
        self._navitem(side, "setup", "Setup")
        self._navitem(side, "help", "Help")
        foot = tk.Frame(side, bg=SIDE); foot.pack(side="bottom", fill="x", padx=22, pady=18)
        self.health_lbl = tk.Label(foot, text="●  Checking setup…", font=self.f_small, fg=MUTED, bg=SIDE, anchor="w", cursor="hand2")
        self.health_lbl.pack(fill="x"); self.health_lbl.bind("<Button-1>", lambda e: self.show("setup"))
        tk.Label(foot, text=f"{APP} {VERSION}", font=self.f_small, fg=FAINT, bg=SIDE, anchor="w").pack(fill="x", pady=(4, 0))

    def _navhead(self, side, text):
        tk.Label(side, text=text, font=self.f_caps, fg=FAINT, bg=SIDE, anchor="w").pack(fill="x", padx=24, pady=(14, 4))

    def _navitem(self, side, key, text):
        row = tk.Frame(side, bg=SIDE, cursor="hand2"); row.pack(fill="x", padx=12, pady=1)
        bar = tk.Frame(row, bg=SIDE, width=3); bar.pack(side="left", fill="y")
        lbl = tk.Label(row, text=text, font=self.f_nav, fg=MUTED, bg=SIDE, anchor="w", padx=12, pady=9, cursor="hand2")
        lbl.pack(side="left", fill="x", expand=True)
        def paint(on, hover=False):
            c = CARD if on else (CARD2 if hover else SIDE)
            row["bg"] = c; lbl["bg"] = c; lbl["fg"] = TEXT if on or hover else MUTED; bar["bg"] = ACCENT if on else c
        for w in (row, lbl):
            w.bind("<Button-1>", lambda e: self.show(key))
            w.bind("<Enter>", lambda e: paint(self.current == key, True))
            w.bind("<Leave>", lambda e: paint(self.current == key))
        self.nav[key] = paint

    def show(self, key):
        self.current = key
        if key == "costumes" and not getattr(self, "jscanned", False): self.jscanned = True; self.after(50, self.do_jscan)
        if key == "setup": self.after(50, self.fill_setup)
        for k, p in self.pages.items():
            if k == key: p.pack(fill="both", expand=True)
            else: p.pack_forget()
        for k, paint in self.nav.items(): paint(k == key)

    # ------------------------------------------------------------ building blocks
    def page(self, key, title, subtitle):
        p = tk.Frame(self.body, bg=BG); self.pages[key] = p
        h = tk.Frame(p, bg=BG); h.pack(fill="x", padx=PAGE, pady=(24, SECTION))
        tk.Label(h, text=title, font=self.f_title, fg=TEXT, bg=BG, anchor="w").pack(fill="x")
        desc = tk.Label(h, text=subtitle, font=self.f_sub, fg=MUTED, bg=BG, anchor="w", justify="left", wraplength=900)
        desc.pack(fill="x", pady=(4, 0)); desc.bind("<Configure>", self._fit_wrap)
        c = tk.Frame(p, bg=BG); c.pack(fill="both", expand=True, padx=PAGE, pady=(0, 24))
        return c

    def _fit_wrap(self, event):
        width = max(240, event.width - 8)
        if int(event.widget.cget("wraplength")) != width:
            event.widget.configure(wraplength=width)

    def card(self, parent, title=None, hint=None, wrap=480, **pack):
        """A bordered card. Returns its body; body.head is the title row, for buttons on the right."""
        outer = tk.Frame(parent, bg=LINE); outer.pack(**({"fill": "x", "pady": (0, SECTION)} | pack))
        f = ttk.Frame(outer, style="Card.TFrame", padding=(20, 16)); f.pack(fill="both", expand=True, padx=1, pady=1)
        head = None
        if title:
            head = ttk.Frame(f, style="Card.TFrame"); head.pack(fill="x")
            ttk.Label(head, text=title, font=self.f_card).pack(side="left", anchor="w")
            if hint: ttk.Label(f, text=hint, style="Muted.TLabel", wraplength=wrap, justify="left").pack(anchor="w", pady=(4, 0))
        body = ttk.Frame(f, style="Card.TFrame"); body.pack(fill="both", expand=True, pady=(12 if title else 0, 0))
        body.head = head
        return body

    def menu(self, parent):
        """A drop-down or right-click menu in the window's colours."""
        return tk.Menu(parent, tearoff=False, bg=CARD2, fg=TEXT, activebackground=ACCENT_LO, activeforeground=TEXT,
                       disabledforeground=FAINT, font=self.f_body, borderwidth=1, activeborderwidth=0, relief="flat")

    def scrolled(self, parent):
        """A vertically scrolling frame; returns the inner frame to fill."""
        cv = tk.Canvas(parent, bg=CARD, highlightthickness=0, borderwidth=0)
        sb = ttk.Scrollbar(parent, command=cv.yview, style="Vertical.TScrollbar"); cv["yscrollcommand"] = sb.set
        sb.pack(side="right", fill="y", padx=(GAP, 0)); cv.pack(side="left", fill="both", expand=True)
        inner = tk.Frame(cv, bg=CARD); win = cv.create_window(0, 0, window=inner, anchor="nw")
        inner.bind("<Configure>", lambda e: cv.configure(scrollregion=cv.bbox("all")))
        cv.bind("<Configure>", lambda e: cv.itemconfigure(win, width=e.width))
        def wheel(e):
            if cv.yview() != (0.0, 1.0): cv.yview_scroll(-1 if (e.delta > 0 or e.num == 4) else 1, "units")
        for w in (cv, inner):
            w.bind("<Enter>", lambda e: (cv.bind_all("<MouseWheel>", wheel), cv.bind_all("<Button-4>", wheel), cv.bind_all("<Button-5>", wheel)))
            w.bind("<Leave>", lambda e: (cv.unbind_all("<MouseWheel>"), cv.unbind_all("<Button-4>"), cv.unbind_all("<Button-5>")))
        return inner

    def buttons(self, parent, *specs):
        """A right-aligned dialog button row: specs are (text, style, command), primary first."""
        row = tk.Frame(parent, bg=CARD); row.pack(fill="x", side="bottom", padx=20, pady=(SECTION, 20))
        made = [ttk.Button(row, text=t, style=st, command=cmd) for t, st, cmd in specs]
        for i, b in enumerate(reversed(made)): b.pack(side="right", padx=(GAP if i else 0, 0))
        return made

    def field(self, parent, r, label, widget, *buttons, hint=None):
        ttk.Label(parent, text=label, style="Field.TLabel").grid(row=r, column=0, sticky="w", pady=(GAP if r else 0, 4), columnspan=2)
        widget.grid(row=r + 1, column=0, sticky="ew")
        if buttons:
            bf = ttk.Frame(parent, style="Card.TFrame"); bf.grid(row=r + 1, column=1, sticky="nse", padx=(GAP, 0))
            for i, b in enumerate(buttons): b.pack(in_=bf, side="left", fill="y", padx=(GAP if i else 0, 0)); b.lift(bf)
        if hint:
            ttk.Label(parent, text=hint, style="Muted.TLabel").grid(row=r + 2, column=0, columnspan=2, sticky="w")
        parent.columnconfigure(0, weight=1)
        return r + (3 if hint else 2)

    def logbox(self, parent, height=10, title="Activity"):
        body = self.card(parent, title, fill="both", expand=True, pady=0)
        t = tk.Text(body, height=height, wrap="word", font=self.f_mono, bg=CARD, fg=TEXT, insertbackground=TEXT,
                    relief="flat", highlightthickness=0, padx=2, pady=2, spacing1=1, spacing3=1, borderwidth=0)
        sb = ttk.Scrollbar(body, command=t.yview, style="Vertical.TScrollbar"); t["yscrollcommand"] = sb.set
        sb.pack(side="right", fill="y"); t.pack(side="left", fill="both", expand=True)
        for tag, col in (("warn", WARN), ("err", ERR), ("ok", OK), ("info", INFO), ("dim", MUTED)): t.tag_configure(tag, foreground=col)
        t.tag_configure("head", foreground=TEXT, font=(self.f_mono[0], 9, "bold"), spacing1=8)
        t.bind("<Key>", lambda e: None if (e.state & 4 and e.keysym.lower() in ("c", "a")) else "break")
        return t

    def say(self, box, s, tag=None):
        if tag is None:
            low = s.lstrip().lower()
            tag = ("err" if low.startswith(("error", "traceback")) else
                   "warn" if low.startswith(("warning", "note", "  note", "  warning")) else
                   "ok" if low.startswith(("installed", "output", "done", "verify: ok")) else
                   "dim" if s.startswith("  ") else None)
        box.insert("end", s if s.endswith("\n") else s + "\n", tag); box.see("end")

    def actionbar(self, parent):
        bar = ttk.Frame(parent, style="Card.TFrame"); bar.pack(fill="x")
        prog = ttk.Progressbar(parent, mode="determinate", value=0, style="Horizontal.TProgressbar")
        prog.pack(fill="x", pady=(GAP, 0))
        return bar, prog

    def job(self, fn, box, buttons, prog, done=None):
        """Run fn(log) on a worker thread; track jobs separately from eligibility-based widget state."""
        if any(b in self._busy_buttons for b in buttons): return
        for b in buttons:
            self._busy_buttons.add(b)
            b["state"] = "disabled"
        prog.config(mode="indeterminate"); prog.start(10); self.jobs += 1
        def work():
            res = None
            try: res = fn(lambda s: self.q.put(("log", box, s)))
            except wardrobe.WardrobeError as e: self.q.put(("log", box, f"Error: {e}"))
            except Exception: self.q.put(("log", box, "Error: unexpected failure\n" + traceback.format_exc()))
            self.q.put(("end", (buttons, prog, done, res), None))
        threading.Thread(target=work, daemon=True).start()

    def pump(self):
        try:
            while True:
                kind, a, b = self.q.get_nowait()
                if kind == "log": self.say(a, b)
                elif kind == "end":
                    buttons, prog, done, res = a
                    for w in buttons:
                        self._busy_buttons.discard(w)
                        w["state"] = "normal"
                    prog.stop(); prog.config(mode="determinate", value=0); self.jobs -= 1
                    if done: done(res)
                elif kind == "call": a(b)
        except queue.Empty:
            pass
        self.after(80, self.pump)

    def bg(self, fn, then):
        """Run fn() off the UI thread and hand its result to then() on it."""
        def work():
            try: r = fn()
            except Exception as e: r = e
            self.q.put(("call", then, r))
        threading.Thread(target=work, daemon=True).start()

    def browse_dir(self, var):
        d = filedialog.askdirectory(initialdir=var.get() if os.path.isdir(var.get()) else None)
        if d: var.set(os.path.normpath(d))

    def open_dir(self, path):
        if os.path.isdir(path): os.startfile(path)

    def health(self):
        def check():
            return wardrobe.missing_for("manage") + wardrobe.missing_for("patch")
        def show(bad):
            if isinstance(bad, Exception) or bad:
                self.health_lbl.config(text="●  Setup needs attention", fg=WARN)
            else:
                self.health_lbl.config(text="●  Ready", fg=ACCENT)
        self.bg(check, show)

    # ------------------------------------------------------------ costumes
    JFILTERS = ("All costumes", "Needs attention", "Unstable", "Turned off", "Conflicts", "Lustful bodies")
    JTAG = {"ready": "ready", "retrofitted": "done", "has physics": "dim", "native": "dim",
            "unsupported": "warn", "vanilla LODs": "warn", "no physics": "dim", "remake": "ready"}
    JSHOW = {"ready": "Can add", "retrofitted": "✓  Added", "has physics": "Has physics", "native": "Built in",
             "unsupported": "Unsupported", "vanilla LODs": "Not yet", "no physics": "None"}
    JPH = "Search costumes"
    JCOLS = ("#0", "on", "health", "format", "status", "character", "kind", "detail")

    def page_costumes(self):
        c = self.page("costumes", "Costumes",
                      "Every costume in your game. Right-click one or more to turn them on or off, check them, update, "
                      "add physics, convert them to the other game or uninstall them. Changed files are backed up first.")
        top = tk.Frame(c, bg=BG); top.pack(fill="x", pady=(0, SECTION))
        self.jgame = tk.StringVar(value="Rebirth"); self.jfilter = tk.StringVar(value=self.JFILTERS[0])
        self.jsearch = tk.StringVar()
        ttk.Combobox(top, textvariable=self.jgame, values=("Rebirth", "Remake"), state="readonly", width=9).pack(side="left", fill="y")
        self.jgame.trace_add("write", lambda *a: self.game_changed())
        self.jfbox = ttk.Combobox(top, textvariable=self.jfilter, values=self.JFILTERS, state="readonly", width=16)
        self.jfbox.pack(side="left", fill="y", padx=(GAP, 0))
        self.jfilter.trace_add("write", lambda *a: self.fill_costumes())
        self.jchar_selected = set(); self.jchar_vars = {}; self.jchar_values = ()
        self.jcbox = ttk.Menubutton(top, text="Characters: All", style="Ghost.TButton")
        self.jcmenu = self.menu(self.jcbox)
        self.jcbox["menu"] = self.jcmenu; self.jcbox.pack(side="left", fill="y", padx=(GAP, 0))
        se = ttk.Entry(top, textvariable=self.jsearch, width=22); se.pack(side="left", fill="both", expand=True, padx=(GAP, 0))
        self._placeholder(se, self.jsearch, self.JPH)
        self._costume_filter_after = None
        self.jsearch.trace_add("write", lambda *a: self.schedule_costume_filter())
        self.jclear_filters = ttk.Button(top, text="Clear", style="Ghost.TButton", command=self.clear_costume_filters, state="disabled")
        self.jclear_filters.pack(side="left", fill="y", padx=(GAP, 0))
        self.addgo = ttk.Menubutton(top, text="Add mod", style="Accent.TButton")
        am = self.menu(self.addgo)
        am.add_command(label="From a download (.zip, .rar, .7z, .pak, .utoc)…", command=self.do_add)
        am.add_command(label="From a folder…", command=lambda: self.do_add(pick_folder=True))
        am.add_separator()
        am.add_command(label="Convert every Remake mod in a folder…", command=self.do_convert_folder)
        self.addgo["menu"] = am; self.addgo.pack(side="right", fill="y", padx=(GAP, 0))
        self.jrescan = ttk.Button(top, text="Scan", style="Ghost.TButton", command=self.do_jscan); self.jrescan.pack(side="right", fill="y", padx=(SECTION, 0))

        body = self.card(c, fill="both", expand=True); self.jbody = body.master.master
        pv = tk.Frame(body, bg=CARD, width=280); pv.pack(side="right", fill="y", padx=(SECTION, 0)); pv.pack_propagate(False)
        box = tk.Frame(pv, bg=CARD2, width=256, height=256); box.pack(anchor="nw", pady=(0, 12)); box.pack_propagate(False)
        self.pvimg = tk.Label(box, bg=CARD2, text="", fg=FAINT, font=self.f_small, compound="center"); self.pvimg.pack(fill="both", expand=True)
        self.pvname = tk.Label(pv, bg=CARD, fg=TEXT, font=self.f_label, wraplength=262, justify="left", anchor="w"); self.pvname.pack(fill="x")
        self.pvinfo = tk.Label(pv, bg=CARD, fg=MUTED, font=self.f_small, wraplength=262, justify="left", anchor="w"); self.pvinfo.pack(fill="x", pady=(4, 0))
        self.pvwarn = tk.Label(pv, bg=CARD, fg=WARN, font=self.f_small, wraplength=262, justify="left", anchor="w"); self.pvwarn.pack(fill="x", pady=(8, 0))
        cols = self.JCOLS[1:]
        self.jtree = ttk.Treeview(body, columns=cols, show="tree headings", selectmode="extended", style="Thumb.Treeview", height=6)
        self.jtree.heading("#0", text="Costume", anchor="w"); self.jtree.column("#0", width=300)
        self.jhead = {"#0": "Costume"}; self.jsort = None; self.jcolf = {}
        for col, w, t in zip(cols, (60, 80, 110, 100, 90, 85, 240),
                             ("State", "Stability", "Game format", "Physics", "Character", "Type", "Notes")):
            self.jhead[col] = t
            self.jtree.heading(col, text=t, anchor="w"); self.jtree.column(col, width=w, anchor="w", stretch=col == "detail")
        for col in self.jhead: self.jtree.heading(col, command=lambda k=col: self.sort_by(k))
        for tag, col in (("ready", TEXT), ("done", ACCENT_HI), ("warn", WARN), ("dim", FAINT), ("old", WARN), ("off", FAINT), ("bad", ERR)):
            self.jtree.tag_configure(tag, foreground=col)
        sb = ttk.Scrollbar(body, command=self.jtree.yview, style="Vertical.TScrollbar"); self.jtree["yscrollcommand"] = sb.set
        xsb = ttk.Scrollbar(body, orient="horizontal", command=self.jtree.xview, style="Horizontal.TScrollbar"); self.jtree["xscrollcommand"] = xsb.set
        sb.pack(side="right", fill="y"); xsb.pack(side="bottom", fill="x"); self.jtree.pack(fill="both", expand=True)
        self.jtree.bind("<<TreeviewSelect>>", lambda e: self.jsel_changed())
        self.jtree.bind("<Button-3>", self.costume_menu)
        self.jtree.bind("<Double-1>", self.costume_menu)
        self.jtree.bind("<Shift-F10>", self.costume_menu)
        try: self.jtree.bind("<App>", self.costume_menu)          # the keyboard's menu key (Windows)
        except tk.TclError: pass
        self.jtree.bind("<Control-a>", lambda e: (self.jselect_shown(), "break")[1])
        self.jtree.bind("<Delete>", lambda e: self.run_action("remove"))
        status = tk.Frame(c, bg=BG); status.pack(fill="x", pady=(0, 0))
        self.jsel = tk.Label(status, text="", bg=BG, fg=MUTED, font=self.f_small, anchor="w"); self.jsel.pack(side="left")
        self.jcount = tk.Label(status, text="", bg=BG, fg=MUTED, font=self.f_small); self.jcount.pack(side="right")
        self.jprog = ttk.Progressbar(c, mode="determinate", value=0, style="Horizontal.TProgressbar"); self.jprog.pack(fill="x", pady=(GAP, GAP))
        self.jlog = self.logbox(c, height=6)
        self.jcands = []; self.jrows = {}; self.jbusy = False; self.jstab_ctx = {}
        self.thumb_small = {}; self.thumb_big = {}; self.thumb_path = {}; self.jiid = {}; self.thumbing = False
        self.say(self.jlog, "The first scan reads every mod (a minute or two); after that only new or changed mods are read. "
                            "Right-click a costume for everything you can do with it.", "dim")

    # ---- filters, sorting
    def _placeholder(self, entry, var, text):
        def on(e=None):
            if var.get() == text: var.set(""); entry.config(foreground=TEXT)
        def off(e=None):
            if not var.get(): var.set(text); entry.config(foreground=FAINT)
        entry.bind("<FocusIn>", on); entry.bind("<FocusOut>", off); off()

    def schedule_costume_filter(self):
        pending = getattr(self, "_costume_filter_after", None)
        if pending: self.after_cancel(pending)
        self._costume_filter_after = self.after(140, self._apply_costume_filter)

    def _apply_costume_filter(self):
        self._costume_filter_after = None
        self.fill_costumes()

    def clear_costume_filters(self):
        pending = getattr(self, "_costume_filter_after", None)
        if pending: self.after_cancel(pending); self._costume_filter_after = None
        self.jsearch.set(""); self.jfilter.set(self.JFILTERS[0]); self.jcolf.clear()
        self._select_all_characters()

    def sort_by(self, col):
        s = self.jsort
        self.jsort = (col, False) if not s or s[0] != col else (col, True) if not s[1] else None
        self.fill_costumes()

    def _refresh_character_filter(self, chars):
        chars = tuple(chars)
        if chars != self.jchar_values:
            self.jchar_selected = update_character_selection(self.jchar_selected, self.jchar_values, chars)
            self.jchar_values = chars
            self.jchar_vars = {name: tk.BooleanVar(value=name in self.jchar_selected) for name in chars}
            self.jcmenu.delete(0, "end")
            self.jcmenu.add_command(label="Select all", command=self._select_all_characters)
            self.jcmenu.add_command(label="Clear selection", command=self._clear_character_selection)
            self.jcmenu.add_separator()
            for name in chars:
                self.jcmenu.add_checkbutton(label=name, variable=self.jchar_vars[name], command=lambda n=name: self._toggle_character(n))
        self._sync_character_menu()

    def _sync_character_menu(self):
        for name, var in self.jchar_vars.items(): var.set(name in self.jchar_selected)
        if not self.jchar_values or set(self.jchar_values).issubset(self.jchar_selected): label = "Characters: All"
        elif not self.jchar_selected: label = "Characters: None"
        elif len(self.jchar_selected) == 1: label = "Characters: " + next(iter(self.jchar_selected))
        else: label = f"Characters: {len(self.jchar_selected)}"
        self.jcbox.configure(text=label)

    def _toggle_character(self, name):
        self.jchar_selected.symmetric_difference_update({name})
        self._sync_character_menu(); self.fill_costumes()

    def _select_all_characters(self):
        self.jchar_selected = set(self.jchar_values); self._sync_character_menu(); self.fill_costumes()

    def _clear_character_selection(self):
        self.jchar_selected.clear(); self._sync_character_menu(); self.fill_costumes()

    def _health(self, c):
        f = c.get("stability")
        if f is None: return ""
        lvl = stability.worst(f)
        return "⚠  Unstable" if lvl == stability.CRASH else "Check" if lvl == stability.WARN else "OK"

    def _jvalues(self, c):
        """What each column shows for costume c (also used to sort)."""
        fm = c.get("format")
        fshow = ("Remake" if fm == "remake" else "⚠  1.004" if fm == OLD else "✓  1.005 (updated)" if c.get("updated") else
                 "1.005" if fm == NEW else "unreadable" if fm == "?" else "no mesh")
        on = c.get("enabled", True)
        kind = ("Port" if c["kind"] == "port" else "Remake mod" if c["kind"] == "remake" else "Converted" if c.get("made")
                else "DressCode" if c["kind"] == "dresscode" else "Replacer" if c.get("character") else "Other mod")
        detail = c["detail"] or ""
        rec = self._physics_manifest_cache.get(wardrobe._physics_model_key(c)) if hasattr(self, "_physics_manifest_cache") else None
        if rec and os.path.normcase(rec.get("utoc", "")) == os.path.normcase(c.get("utoc", "")):
            detail = f"Physics model: {physics_label(rec.get('model', rec.get('model_id', '?')))}" + ("; " + detail if detail else "")
        return {"#0": c["label"], "on": "Off" if not on else "On", "health": self._health(c), "format": fshow,
                "status": "" if c.get("game") == "Remake" else self.JSHOW.get(c["status"], c["status"]),
                "character": c["character"] or "", "kind": kind, "detail": detail}

    def _remake(self):
        return hasattr(self, "jgame") and self.jgame.get() == "Remake"

    def game_changed(self):
        rm = self._remake()
        self.jtree.column("#0", width=240 if rm else 300)
        self.jtree["displaycolumns"] = ("on", "character", "kind", "detail") if rm else "#all"
        self.jfilter.set(self.JFILTERS[0])
        self.jcands = []; self.vx_cache = {}; self.do_jscan()

    def do_jscan(self):
        if self.jbusy: return
        self.jbusy = True
        self.say(self.jlog, f"Scanning {self.jgame.get()} costumes", "head")
        self.jtree.delete(*self.jtree.get_children()); self.jtree.insert("", "end", iid="__wait", text="   Scanning…", tags=("dim",))
        rm = self._remake()

        def scan(lg):
            cands = remakemods.candidates(lg) if rm else wardrobe.retrofit_candidates(lg)
            ctx = {} if rm else self._stability_context()
            if not rm: stability.check_all(cands, ctx, lg)
            return cands, ctx

        def done(res):
            self.jbusy = False
            if res:
                self.jcands, self.jstab_ctx = res
                if not rm:
                    old = sum(1 for c in self.jcands if c.get("format") == OLD)
                    bad = sum(1 for c in self.jcands if stability.worst(c.get("stability") or []) == stability.CRASH)
                    self.say(self.jlog, f"Found {len(self.jcands)} costumes.", "ok")
                    if bad:
                        self.say(self.jlog, f"Warning: {bad} costume{'s' if bad != 1 else ''} may crash the game. Pick Unstable in the filter, "
                                            "then right-click them to see why.", "warn")
                    elif old:
                        self.say(self.jlog, f"Warning: {old} costume{'s' if old != 1 else ''} need the 1.005 update.", "warn")
                for labels, outfits in manage.conflict_groups(self.jcands):
                    self.say(self.jlog, f"Note: {' + '.join(labels)} replace the same outfit ({', '.join(outfits)}); only one shows. "
                                        "Turn the others off.", "dim")
            self.fill_costumes()
            if res: self.load_thumbs()
        self.job(scan, self.jlog, [self.jrescan], self.jprog, done)

    def _stability_context(self):
        return wardrobe.stability_context()

    def fill_costumes(self):
        if not hasattr(self, "jtree") or self.jbusy: return
        q = self.jsearch.get().strip().lower()
        if q == self.JPH.lower(): q = ""
        f = self.jfilter.get()
        order = {"ready": 0, "retrofitted": 1, "vanilla LODs": 2, "unsupported": 3, "has physics": 4, "native": 5, "no physics": 6}
        lustful = set(wardrobe.lustful_bodies()) if f == self.JFILTERS[5] else set()
        def keep(c):
            on = c.get("enabled", True); lvl = stability.worst(c.get("stability") or [])
            if f == self.JFILTERS[1]: return lvl in (stability.CRASH, stability.WARN) or c.get("format") == OLD
            if f == self.JFILTERS[2]: return lvl == stability.CRASH
            if f == self.JFILTERS[3]: return not on
            if f == self.JFILTERS[4]: return on and bool(c.get("conflicts"))
            if f == self.JFILTERS[5]: return c.get("name") in lustful
            return True
        chars = sorted({c["character"] for c in self.jcands if c.get("character")}, key=str.lower)
        self._refresh_character_filter(chars)
        self._physics_manifest_cache = wardrobe.manifest()
        selected_chars = set(self.jchar_selected)
        vals = {id(c): self._jvalues(c) for c in self.jcands}
        rows = [c for c in self.jcands if keep(c) and matches_character_filter(c.get("character"), selected_chars, chars) and
                (not q or q in c["label"].lower() or q in str(c["character"]).lower())]
        rows.sort(key=lambda c: (stability.LEVELS.get(stability.worst(c.get("stability") or []), 9), c.get("format") != OLD,
                                 order.get(c["status"], 9), c["label"].lower()))
        if self.jsort:
            col, desc = self.jsort
            rows.sort(key=lambda c: (vals[id(c)][col] == "", vals[id(c)][col].lstrip("⚠✓ ").lower()), reverse=desc)
            if desc: rows.sort(key=lambda c: vals[id(c)][col] == "")
        for k, t in self.jhead.items():
            mark = (" ▼" if self.jsort[1] else " ▲") if self.jsort and self.jsort[0] == k else ""
            self.jtree.heading(k, text=t + mark)
        keep_sel = {self.jrows[s]["utoc"] for s in self.jtree.selection() if s in self.jrows}
        self.jtree.delete(*self.jtree.get_children()); self.jrows = {}; self.jiid = {}
        for i, c in enumerate(rows):
            iid = f"c{i}"; self.jrows[iid] = c; self.jiid[c["utoc"]] = iid
            v = vals[id(c)]; on = c.get("enabled", True); lvl = stability.worst(c.get("stability") or [])
            tag = ("off" if not on else "bad" if lvl == stability.CRASH else "old" if c.get("format") == OLD
                   else self.JTAG.get(c["status"], "dim"))
            kw = dict(image=self.thumb_small[c["utoc"]]) if c["utoc"] in self.thumb_small else {}
            self.jtree.insert("", "end", iid=iid, text="  " + c["label"], tags=(tag,), values=tuple(v[k] for k in self.JCOLS[1:]), **kw)
        again = [iid for iid, c in self.jrows.items() if c["utoc"] in keep_sel]
        if again: self.jtree.selection_set(again)
        active = bool(q) or f != self.JFILTERS[0] or (bool(chars) and selected_chars != set(chars))
        self.jclear_filters.configure(state="normal" if active else "disabled")
        if not rows and self.jcands:
            self.jtree.insert("", "end", iid="__none", text="   Nothing matches these filters.", tags=("dim",))
        off = sum(1 for c in self.jcands if c.get("enabled") is False)
        bad = sum(1 for c in self.jcands if stability.worst(c.get("stability") or []) == stability.CRASH)
        self.jcount["text"] = ((f"{len(rows)} of {len(self.jcands)} shown" if active else f"{len(self.jcands)} costumes") +
                               (f"  ·  {bad} unstable" if bad else "") + (f"  ·  {off} off" if off else "")) if self.jcands else ""
        self.jsel_changed()

    def _jsel(self):
        return [self.jrows[s] for s in self.jtree.selection() if s in self.jrows]

    def jselect_shown(self):
        ids = list(self.jrows); self.jtree.selection_set(ids); self.jsel_changed()

    # ---- pictures and the details panel
    def load_thumbs(self):
        if self.thumbing: return
        todo = [c for c in self.jcands if c["kind"] == "dresscode" and c["utoc"] not in self.thumb_path]
        if not todo: return
        self.thumbing = True
        def work():
            for c in todo:
                try: t = manage.thumbnail(c)
                except Exception: t = None
                self.q.put(("call", self._thumb_ready, (c["utoc"], t)))
            self.q.put(("call", lambda _: setattr(self, "thumbing", False), None))
        threading.Thread(target=work, daemon=True).start()

    def _thumb_ready(self, a):
        u, t = a
        self.thumb_path[u] = t
        if not t: return
        try: self.thumb_small[u] = tk.PhotoImage(file=t[1])
        except tk.TclError: return
        iid = self.jiid.get(u)
        if iid and self.jtree.exists(iid): self.jtree.item(iid, image=self.thumb_small[u])
        sel = self._jsel()
        if sel and sel[0]["utoc"] == u: self.preview(sel[0])

    def preview(self, c):
        if not c:
            self.pvimg.config(image="", text="Select a costume"); self.pvname["text"] = ""; self.pvinfo["text"] = ""; self.pvwarn["text"] = ""; return
        t = self.thumb_path.get(c["utoc"]); img = None
        if t:
            img = self.thumb_big.get(c["utoc"])
            if img is None:
                try: img = self.thumb_big[c["utoc"]] = tk.PhotoImage(file=t[0])
                except tk.TclError: img = None
        self.pvimg.config(image=img or "", text="" if img else "No picture")
        self.pvname["text"] = c["label"]
        if not hasattr(self, "vx_cache"): self.vx_cache = {}
        vx = self.vx_cache.get(c["utoc"], False)
        if vx is False:
            vx = None; self.vx_cache[c["utoc"]] = None
            def got(r, u=c["utoc"]):
                self.vx_cache[u] = None if isinstance(r, Exception) else r
                sel = self._jsel()
                if r and not isinstance(r, Exception) and sel and sel[0]["utoc"] == u: self.preview(sel[0])
            self.bg(lambda u=c["utoc"]: manage.vortex_of(u), got)
        bits = [c.get("character") or "Unknown character",
                {"dresscode": "DressCode costume", "port": "Ported from Rebirth", "remake": "Remake mod"}.get(c["kind"], "Replaces an outfit"),
                "Turned on" if c.get("enabled", True) else "Turned off"]
        if c.get("name") in wardrobe.lustful_bodies(): bits.append("Lustful body (Lustful rig and physics)")
        if vx: bits.append(f"Managed by Vortex: {vx['name']}" + (f" {vx['version']}" if vx.get("version") else ""))
        bits.append("…" + os.sep + os.sep.join(os.path.normpath(c["path"]).split(os.sep)[-3:]))
        self.pvinfo["text"] = "\n".join(bits)
        notes = [f["message"] for f in (c.get("stability") or []) if f["level"] != stability.INFO]
        self.pvwarn.config(text="\n\n".join(notes[:4]),
                           fg=ERR if stability.worst(c.get("stability") or []) == stability.CRASH else WARN)

    def jsel_changed(self):
        if not hasattr(self, "jsel"): return
        sel = self._jsel()
        self.preview(sel[0] if sel else None)
        if not sel:
            self.jsel["text"] = "Right-click a costume for its actions. Ctrl or Shift picks several."
        else:
            self.jsel["text"] = f"{len(sel)} selected" if len(sel) > 1 else sel[0]["label"]

    # ---- the right-click menu
    def costume_menu(self, e):
        if getattr(e, "num", None) in (1, 3):
            row = self.jtree.identify_row(e.y)
            if self.jtree.identify_region(e.x, e.y) == "heading": return
            if row and row in self.jrows and row not in self.jtree.selection():
                self.jtree.selection_set(row); self.jtree.focus(row)
        sel = self._jsel()
        if not sel: return "break"
        ctx = dict(busy=self.jbusy or self.jobs > 0, records={c["utoc"]: wardrobe.records_for(c) for c in sel},
                   lustful=set(wardrobe.lustful_bodies()))
        if not self._remake():
            ctx["models"] = self._models_for(sel)
            chars = {c.get("character") for c in sel}
            ctx["presets"] = wardrobe.presets(next(iter(chars)) if len(chars) == 1 else None)
        m = self.menu(self)
        self._build_menu(m, costume_menu.menu(sel, self.jgame.get(), ctx))
        x, y = (e.x_root, e.y_root) if getattr(e, "num", None) in (1, 3) else (self.jtree.winfo_rootx() + 40, self.jtree.winfo_rooty() + 40)
        m.tk_popup(x, y)
        return "break"

    def _build_menu(self, m, entries):
        for e in entries:
            if e[0] == "separator": m.add_separator()
            elif e[0] == "action":
                _, key, label, ok = e
                m.add_command(label=label, command=lambda k=key: self.run_action(k), state="normal" if ok else "disabled")
            else:
                _, label, sub, ok = e
                sm = self.menu(m)
                self._build_menu(sm, sub)
                m.add_cascade(label=label, menu=sm, state="normal" if ok else "disabled")

    def _models_for(self, sel):
        """Physics models that fit every selected costume (cached per scan; empty when none)."""
        import physics
        if getattr(self, "_models_cache", None) is None:
            try: self._models_cache = physics.model_candidates(wardrobe.GAME)
            except Exception: self._models_cache = []
        return [dict(m, label=physics_label(m["label"])) for m in self._models_cache
                if m.get("targets") and all(physics.model_available_for_costume(m, c) for c in sel)]

    def run_action(self, key):
        sel = self._jsel()
        if not sel or self.jbusy: return
        kind, _, arg = key.partition(":")
        fn = {"turn_on": lambda: self.do_toggle(sel, True), "turn_off": lambda: self.do_toggle(sel, False),
              "check": lambda: self.do_check(sel), "update": lambda: self.do_update(sel),
              "physics": lambda: self.do_physics(sel, arg, "missing"), "rebuild": lambda: self.do_physics(sel, "all", arg),
              "model": lambda: self.do_physics_model(sel, arg), "default": lambda: self.do_physics_default(sel, arg),
              "lustful": lambda: self.do_lustful(sel, arg == "on"), "lustdefault": lambda: self.do_lustful_default(sel, arg),
              "import_model": self.do_import_model, "preset": lambda: self.do_preset(sel, arg),
              "to_remake": lambda: self.do_to_remake(sel[0]), "to_rebirth": lambda: self.do_to_rebirth(sel[0]),
              "open": lambda: self.open_dir(sel[0]["path"] if os.path.isdir(sel[0]["path"]) else os.path.dirname(sel[0]["path"])),
              "restore": lambda: self.do_restore(sel), "remove": lambda: self.do_remove(sel)}.get(kind)
        if fn: fn()

    def _many(self, sel, what, fn, done_text, rescan=True):
        """Run fn(costume, log) for each selected costume on a worker thread."""
        self.jbusy = True
        def run(lg):
            ok = []
            for k, c in enumerate(sel, 1):
                lg(f"[{k}/{len(sel)}] {c['label']}" if len(sel) > 1 else c["label"])
                try: fn(c, lambda s: lg("  " + s)); ok.append(c)
                except wardrobe.WardrobeError as e: lg(f"  Error: {e}")
            return ok
        def finished(ok):
            self.jbusy = False
            if ok: self.say(self.jlog, done_text(ok), "ok")
            self._models_cache = None
            if rescan: self.do_jscan()
            else: self.fill_costumes()
        self.say(self.jlog, what, "head")
        self.job(run, self.jlog, [self.jrescan], self.jprog, finished)

    def _plural(self, n, word="costume"):
        return f"{n} {word}{'s' if n != 1 else ''}"

    def do_toggle(self, sel, on):
        if not on and not messagebox.askyesno(APP, f"Turn off {self._plural(len(sel))}?\n\nNothing is deleted: the files move to a folder the "
                                                   "game never reads, and Turn on puts them back. Close the game first."): return
        rm = self._remake()
        self._many(sel, "Turning costumes " + ("on" if on else "off"),
                   lambda c, lg: (remakemods.set_enabled if rm else manage.set_enabled)(c, on, lg),
                   lambda ok: f"Turned {'on' if on else 'off'} {self._plural(len(ok))}. Restart the game for it to show.")

    def do_check(self, sel):
        cands, ctx = self.jcands, self.jstab_ctx
        self.jbusy = True
        def run(lg): return stability.check_selected(cands, sel, ctx, lg)
        def finished(r):
            self.jbusy = False
            if r:
                crash, warn = r
                self.say(self.jlog, (f"{self._plural(crash)} may crash the game; " if crash else "No crash risk found; ") +
                         (f"{warn} with warnings. " if warn else "") + "These are offline checks; test in game to be sure.",
                         "warn" if crash or warn else "ok")
            self.fill_costumes()
        self.say(self.jlog, "Checking stability", "head")
        self.job(run, self.jlog, [self.jrescan], self.jprog, finished)

    def do_update(self, sel):
        todo = [c for c in sel if c.get("format") == OLD and c.get("enabled", True)]
        if not todo: return
        if not messagebox.askyesno(APP, f"Update {self._plural(len(todo))} to the Rebirth 1.005 format?\n\nThe original files are backed "
                                        "up first; Restore original files puts them back. Close the game first."): return
        self._many(todo, "Updating to the 1.005 format", lambda c, lg: wardrobe.update_format(c, lg, self.jcands),
                   lambda ok: f"Updated {self._plural(len(ok))}. Restart the game.")

    def do_physics(self, sel, regions, overwrite):
        region_sets = {"all": None, "chest": ("chest",), "lower": ("hips", "thighs", "belly")}
        reg = region_sets.get(regions)
        if overwrite == "body": reg = tuple(k for k in (reg or wardrobe.REGIONS) if k != "chest")
        if overwrite == "missing":
            todo = [c for c in sel if c["status"] in ("ready", "retrofitted")]
        else:
            todo = [c for c in sel if c["status"] in ("ready", "retrofitted", "has physics")]
        skipped = len(sel) - len(todo)
        if not todo:
            messagebox.showinfo(APP, sel[0]["detail"] or "Body physics can't be added to this costume."); return
        msg = (f"Add body physics to {self._plural(len(todo))}?" if overwrite == "missing" else
               f"{wardrobe.OVERWRITE_MODES[overwrite]} on {self._plural(len(todo))}?")
        if not messagebox.askyesno(APP, msg + (f" ({skipped} can't take it and are skipped.)" if skipped else "") +
                                   "\n\nThe original files are backed up first."): return
        redo = overwrite == "missing"
        self._many(todo, "Body physics", lambda c, lg: wardrobe.retrofit(c, lg, self.jcands, redo=redo, regions=reg, overwrite=overwrite),
                   lambda ok: f"Body physics done on {self._plural(len(ok))}. Restart the game. If Vortex says files changed, keep the changes.")

    def do_physics_model(self, sel, model_id):
        models = self._models_for(sel) if model_id not in ("default", "inherit") else None
        model = next((m for m in models or () if m["id"] == model_id), None)
        if model and model.get("enabled"):
            if not messagebox.askyesno(APP, f"{model['label']} is turned on for every costume. Turn it off there and use it only on "
                                            f"the selected {self._plural(len(sel))}?"): return
            try: wardrobe.toggle_physics_model_source(model, False, lambda s: self.say(self.jlog, s))
            except wardrobe.WardrobeError as e: messagebox.showerror(APP, str(e)); return
            self._models_cache = None; models = self._models_for(sel); model = next((m for m in models if m["id"] == model_id), None)
        label = "original physics" if model_id == "default" else "character default" if model_id == "inherit" else model["label"]
        if not messagebox.askyesno(APP, f"Use {label} on {self._plural(len(sel))}?\n\nThe original files are backed up first."): return
        def one(c, lg):
            if model_id == "inherit": wardrobe.inherit_character_physics_model(c, lg, self.jcands, models)
            else: wardrobe.apply_physics_model(model_id, c, lg, self.jcands, models)
        self._many(sel, f"Physics model: {label}", one, lambda ok: f"Physics model set on {self._plural(len(ok))}. Restart the game.",
                   rescan=False)

    def do_physics_default(self, sel, model_id):
        ch = sel[0].get("character")
        model = next((m for m in self._models_for(sel) if m["id"] == model_id), None)
        if not (ch and model): return
        if not messagebox.askyesno(APP, f"Make {model['label']} the default for {ch} and use it on {ch}'s costumes now?\n\n"
                                        "Costumes you set by hand keep their choice."): return
        self.jbusy = True
        def finished(r):
            self.jbusy = False
            if r: self.say(self.jlog, f"{ch} default saved: {len(r[0])} costumes updated, {len(r[2])} kept their own choice.", "ok")
            self.fill_costumes()
        self.job(lambda lg: wardrobe.set_character_physics_default(ch, model_id, log=lg), self.jlog, [self.jrescan], self.jprog, finished)

    def do_lustful(self, sel, on):
        lustful = set(wardrobe.lustful_bodies())
        todo = [c for c in sel if (c.get("name") in lustful) != on]
        if not todo: return
        msg = (f"Make {self._plural(len(todo))} Lustful bodies?\n\nThey get the fuller Lustful rig (the whole breast, belly, hips "
               "and thighs move as soft masses) and the Lustful bodies physics model, instead of their character default."
               if on else f"Put {self._plural(len(todo))} back to a standard body?\n\nThey get the standard rig and their character "
               "default physics again.")
        if not messagebox.askyesno(APP, msg + "\n\nThe original files are backed up first. Close the game first."): return
        self._many(todo, "Lustful body" if on else "Standard body",
                   lambda c, lg: wardrobe.set_lustful_body(c, on, lg, self.jcands),
                   lambda ok: f"{'Made' if on else 'Put back'} {self._plural(len(ok))}. Restart the game.", rescan=False)

    def do_lustful_default(self, sel, model_id):
        model = next((m for m in self._models_for(sel) if m["id"] == model_id), None)
        if not model: return
        if not messagebox.askyesno(APP, f"Make {model['label']} the default for every Lustful body and use it on them now?\n\n"
                                        "Lustful bodies you set by hand keep their choice."): return
        self.jbusy = True
        def finished(r):
            self.jbusy = False
            if r: self.say(self.jlog, f"Lustful bodies default saved: {len(r[0])} costumes updated, {len(r[2])} kept their own choice.", "ok")
            self.fill_costumes()
        self.job(lambda lg: wardrobe.set_lustful_default(model_id, log=lg), self.jlog, [self.jrescan], self.jprog, finished)

    def do_import_model(self):
        src = filedialog.askopenfilename(title="Import a physics model", initialdir=os.path.expanduser("~\\Downloads"),
                                         filetypes=[("Physics model", "*.utoc *.zip"), ("All files", "*.*")])
        if not src: return
        import physics
        def finished(r):
            self._models_cache = None
            if r: self.say(self.jlog, f"Imported {len(r)} physics model{'s' if len(r) != 1 else ''}. Right-click a costume, Physics model, to use it.", "ok")
        self.job(lambda lg: physics.import_physics_models(src, log=lg), self.jlog, [self.jrescan], self.jprog, finished)

    def do_preset(self, sel, preset):
        todo = [c for c in sel if c.get("models") and c.get("character") and c.get("enabled", True)]
        if not todo: return
        self._many(todo, f"Body preset {preset}", lambda c, lg: wardrobe.apply_preset(c, preset, lg, self.jcands),
                   lambda ok: f"{preset} set on {self._plural(len(ok))}. It loads the next time the outfit appears.", rescan=False)

    def do_restore(self, sel):
        if not messagebox.askyesno(APP, f"Put back the original files of {self._plural(len(sel))}?\n\n"
                                        "This undoes the physics model, body physics and 1.005 update Wardrobe VII added."): return
        self._many(sel, "Restoring original files", lambda c, lg: wardrobe.restore_costume(c, lg),
                   lambda ok: f"Restored {self._plural(len(ok))}. Restart the game.")

    def do_remove(self, sel):
        if not messagebox.askyesno(APP, f"Uninstall {self._plural(len(sel))}?\n\nA copy of each goes to the backups folder first. "
                                        "Mods managed by Vortex are left alone; remove those in Vortex."): return
        self._many(sel, "Uninstalling", lambda c, lg: wardrobe.remove_costume(c, lg),
                   lambda ok: f"Uninstalled {self._plural(len(ok))}. Restart the game.")

    # ---- adding and converting
    def do_add(self, src=None, pick=None, pick_folder=False):
        if self.jbusy: return
        if not src:
            src = (filedialog.askdirectory(title="Folder holding the mod") if pick_folder else
                   filedialog.askopenfilename(title="Downloaded costume mod", initialdir=os.path.expanduser("~\\Downloads"),
                                              filetypes=[("Mod download", "*.zip *.rar *.7z *.utoc *.pak"), ("All files", "*.*")]))
            if not src: return
            src = os.path.normpath(src)
        rm = self._remake()
        self.jbusy = True
        def run(lg):
            try:
                if rm: return remakemods.add_mod(src, pick, None, lg)
                return manage.add_mod(src, False, None, pick, None, lg)
            except manage.Options as e: return ("pick", e.options)
        def finished(r):
            self.jbusy = False
            if isinstance(r, tuple) and r and r[0] == "pick":
                ch = self.choose(f"{os.path.basename(src)} holds several versions. Install which?", r[1],
                                 ok_text="Install")
                if ch: self.do_add(src, ch)
                return
            if r: self.say(self.jlog, "Done. Restart the game. Right-click the new costume to add physics or a body preset.", "ok")
            self.do_jscan()
        self.say(self.jlog, f"Adding {src}", "head")
        self.job(run, self.jlog, [self.jrescan], self.jprog, finished)

    def do_convert_folder(self):
        d = filedialog.askdirectory(title="Folder holding Remake costume downloads")
        if not d: return
        d = os.path.normpath(d)
        try: items = manage.batch_items(d)
        except Exception: items = []
        if not items: messagebox.showinfo(APP, f"No .pak, .zip, .rar or .7z in {d}."); return
        again = False
        existing = [i for i in items if manage._already(i)]
        if existing:
            again = messagebox.askyesno(APP, f"{len(existing)} of them were converted before. Convert those again too?")
        if not messagebox.askyesno(APP, f"Convert {self._plural(len(items), 'download')} into Rebirth DressCode costumes and install them?"): return
        self.jbusy = True
        def finished(r):
            self.jbusy = False
            if r: self.say(self.jlog, f"Done: {len(r[0])} converted, {len(r[1])} skipped, {len(r[2])} failed.", "ok" if not r[2] else "warn")
            self.do_jscan()
        self.say(self.jlog, f"Converting every Remake mod in {d}", "head")
        self.job(lambda lg: manage.convert_folder(d, True, not again, None, lg), self.jlog, [self.jrescan], self.jprog, finished)

    def dialog(self, title, fields, ok_text):
        """A small form. fields: [(key, label, initial, choices or None)]; returns {key: value} or None."""
        w = tk.Toplevel(self, bg=CARD); w.title(APP); w.transient(self); w.resizable(False, False)
        tk.Label(w, text=title, bg=CARD, fg=TEXT, font=self.f_card, anchor="w").pack(fill="x", padx=20, pady=(20, 4))
        f = ttk.Frame(w, style="Card.TFrame"); f.pack(fill="x", padx=20)
        vars_ = {}
        for r, (k, label, init, choices) in enumerate(fields):
            ttk.Label(f, text=label, style="Field.TLabel").grid(row=2 * r, column=0, sticky="w", pady=(12, 4))
            v = tk.StringVar(value=init); vars_[k] = v
            wdg = ttk.Combobox(f, textvariable=v, values=choices, state="readonly", width=44) if choices else ttk.Entry(f, textvariable=v, width=46)
            wdg.grid(row=2 * r + 1, column=0, sticky="ew")
        got = {}
        def ok(e=None):
            got.update({k: v.get().strip() for k, v in vars_.items()}); w.destroy()
        self.buttons(w, (ok_text, "Accent.TButton", ok), ("Cancel", "Ghost.TButton", w.destroy))
        w.bind("<Return>", ok); w.bind("<Escape>", lambda e: w.destroy())
        self._modal(w)
        return got or None

    def do_to_remake(self, c):
        import rb2rm
        name = rb2rm.default_name(c["path"])
        modes = list(rb2rm.OUTPUT_MODES.values())
        got = self.dialog(f"Convert {c['label']} to Remake", [
            ("name", "Name", name, None),
            ("mode", "Output", modes[0], modes),
        ], "Convert and install")
        if not got: return
        mode = next(k for k, v in rb2rm.OUTPUT_MODES.items() if v == got["mode"])
        src = c["path"] if c["kind"] == "dresscode" else c["utoc"]
        self._many([c], f"Converting {c['label']} to Remake",
                   lambda c_, lg: rb2rm.port(src, character=c.get("character"), name=got["name"] or name, install=True, log=lg, mode=mode),
                   lambda ok: "Done. Switch to Remake to see it; it replaces the character's standard outfit.", rescan=False)

    def do_to_rebirth(self, c):
        ch = c.get("character")
        tpl = wardrobe.templates(quick=True)
        chars = list(tpl) or [AUTO]
        name = wardrobe.default_name(c["path"], ch)
        got = self.dialog(f"Convert {c['label']} to Rebirth", [
            ("character", "Character", ch if ch in tpl else chars[0], chars),
            ("display", "Name in DressCode", name.replace("_", " "), None),
        ], "Convert and install")
        if not got: return
        nm = re.sub(r"[^A-Za-z0-9_]", "_", got["display"]) or name
        self._many([c], f"Converting {c['label']} to Rebirth",
                   lambda c_, lg: wardrobe.run(c["path"], character=None if got["character"] == AUTO else got["character"],
                                               name=nm, display=got["display"] or None, install=True, log=lg),
                   lambda ok: "Done. Switch to Rebirth to see it, then pick it in DressCode.", rescan=False)

    def choose(self, question, options, ok_text="OK"):
        """A small modal list; returns the picked option or None."""
        w = tk.Toplevel(self, bg=CARD); w.title(APP); w.transient(self); w.geometry("600x320"); w.minsize(480, 260)
        got = {}
        def ok(e=None):
            s = lb.curselection()
            if s: got["v"] = options[s[0]]
            w.destroy()
        self.buttons(w, (ok_text, "Accent.TButton", ok), ("Cancel", "Ghost.TButton", w.destroy))
        tk.Label(w, text=question, bg=CARD, fg=TEXT, font=self.f_card, wraplength=580, justify="left").pack(anchor="w", padx=20, pady=(20, 12))
        lb = tk.Listbox(w, bg=CARD2, fg=TEXT, selectbackground=ACCENT_LO, selectforeground=TEXT, relief="flat", highlightthickness=1,
                        highlightbackground=LINE, highlightcolor=ACCENT, borderwidth=0, font=self.f_body, activestyle="none")
        for o in options: lb.insert("end", "  " + o)
        lb.pack(fill="both", expand=True, padx=20); lb.selection_set(0); lb.focus_set()
        lb.bind("<Double-1>", ok); w.bind("<Return>", ok); w.bind("<Escape>", lambda e: w.destroy())
        self._modal(w)
        return got.get("v")

    def _modal(self, w):
        """Centre a dialog on the window, make it modal and wait for it to close."""
        w.update_idletasks()
        x = self.winfo_rootx() + (self.winfo_width() - w.winfo_reqwidth()) // 2
        y = self.winfo_rooty() + (self.winfo_height() - w.winfo_reqheight()) // 3
        w.geometry(f"+{max(0, x)}+{max(0, y)}")
        w.grab_set(); self.wait_window(w)

    # ------------------------------------------------------------ setup
    def page_setup(self):
        c = self.page("setup", "Setup", "Set up installs everything Wardrobe VII can by itself. Each game mod listed below is only "
                                        "needed for the feature it sits under.")
        left = tk.Frame(c, bg=BG); left.pack(side="left", fill="both", expand=True)
        right = tk.Frame(c, bg=BG, width=470); right.pack(side="left", fill="y", padx=(SECTION, 0)); right.pack_propagate(False)
        st = wardrobe.settings()
        g = self.card(left, "Games")
        self.rebirth_dir = tk.StringVar(value=st.get("rebirth") or wardrobe.GAME)
        self.remake_dir = tk.StringVar(value=st.get("remake") or wardrobe.REMAKE)
        r = self.field(g, 0, "FINAL FANTASY VII REBIRTH", ttk.Entry(g, textvariable=self.rebirth_dir),
                       ttk.Button(g, text="Browse…", style="Small.Ghost.TButton", command=lambda: self.browse_game(self.rebirth_dir, "rebirth")))
        self.field(g, r, "FINAL FANTASY VII REMAKE INTERGRADE (optional)", ttk.Entry(g, textvariable=self.remake_dir),
                   ttk.Button(g, text="Browse…", style="Small.Ghost.TButton", command=lambda: self.browse_game(self.remake_dir, "remake")))
        self.dprog = ttk.Progressbar(left, mode="determinate", value=0, style="Horizontal.TProgressbar"); self.dprog.pack(side="bottom", fill="x")
        req = self.card(left, "What each feature needs", fill="both", expand=True, pady=(0, GAP))
        self.dgo = ttk.Button(req.head, text="Set up", style="Accent.TButton", command=self.do_setup); self.dgo.pack(side="right")
        ttk.Button(req.head, text="Check again", style="Ghost.TButton", command=self.fill_setup).pack(side="right", padx=(0, GAP))
        self.reqcard = self.scrolled(req); self._req_wrap = []
        self.reqcard.bind("<Configure>", lambda e: [l.configure(wraplength=max(200, e.width - 56)) for l in self._req_wrap if l.winfo_exists()], add="+")

        sc = self.card(right, "Storage", "Space Wardrobe VII uses on this PC.", wrap=400)
        self.storage_rows = tk.Frame(sc, bg=CARD); self.storage_rows.pack(fill="x")
        pc = self.card(right, "Body presets", "Three presets for women and three for men. Right-click a costume, Body preset, to use one.", wrap=400)
        self.preset_note = ttk.Label(pc, style="Muted.TLabel", wraplength=400, justify="left"); self.preset_note.pack(anchor="w")
        self.preset_go = ttk.Button(pc, text="Use only these six in BodySliders…", style="Small.Ghost.TButton", command=self.do_replace_presets)
        self.preset_go.pack(anchor="w", pady=(12, 0))
        self.slog = self.logbox(right, height=6)
        self._setup_filled = False

    def browse_game(self, var, which):
        d = filedialog.askdirectory(initialdir=var.get() if os.path.isdir(var.get()) else None, title="Game folder")
        if not d: return
        var.set(os.path.normpath(d)); wardrobe.save_settings(**{which: var.get()})
        if which == "rebirth":
            messagebox.showinfo(APP, "Saved. Restart Wardrobe VII to use the new Rebirth folder.")
        self.fill_setup()

    def fill_setup(self):
        for w in self.reqcard.winfo_children(): w.destroy()
        tk.Label(self.reqcard, text="Checking…", bg=CARD, fg=MUTED, font=self.f_small).pack(anchor="w")
        def show(comps):
            for w in self.reqcard.winfo_children(): w.destroy()
            if isinstance(comps, Exception):
                tk.Label(self.reqcard, text=f"Could not check: {comps}", bg=CARD, fg=ERR).pack(anchor="w"); return
            first = True
            for feature, title in wardrobe.FEATURES:
                rows = [x for x in comps if x["feature"] == feature]
                if not rows: continue
                tk.Label(self.reqcard, text=title.upper(), bg=CARD, fg=FAINT, font=self.f_caps, anchor="w").pack(fill="x", pady=(0 if first else SECTION, 4))
                first = False
                for x in rows: self._req_row(x)
            self.health()
        self.bg(wardrobe.components, show)
        self.fill_storage()
        try:
            import bodypresets
            have = bodypresets.available(wardrobe.GAME)
            others = len(bodypresets.installed_others(wardrobe.GAME)) if have else 0
            self.preset_note["text"] = ("BodySliders is not installed, so presets can't be used." if not have else
                                        f"BodySliders also lists {others} other preset{'s' if others != 1 else ''}." if others else
                                        "BodySliders lists only these six.")
            self.preset_go["state"] = "normal" if have and others else "disabled"
        except Exception as e:
            self.preset_note["text"] = f"Could not read the presets: {e}"

    def _req_row(self, x):
        row = tk.Frame(self.reqcard, bg=CARD); row.pack(fill="x", pady=4)
        ok, opt = x["ok"], x["optional"]
        tk.Label(row, text="✓" if ok else "–" if opt else "!", width=2, bg=ACCENT_LO if ok else CARD2 if opt else "#48371d",
                 fg=ACCENT_HI if ok else MUTED if opt else WARN, font=self.f_label).pack(side="left", anchor="n", padx=(0, 12), pady=(2, 0), ipady=1)
        tx = tk.Frame(row, bg=CARD); tx.pack(side="left", fill="x", expand=True)
        tk.Label(tx, text=x["name"], bg=CARD, fg=TEXT, font=self.f_label, anchor="w").pack(fill="x")
        line = tk.Frame(tx, bg=CARD); line.pack(fill="x")
        d = tk.Label(line, text=x["detail"] if ok else x["fix"], bg=CARD, fg=MUTED if ok or opt else WARN, font=self.f_small,
                     anchor="w", justify="left", wraplength=max(200, self.reqcard.winfo_width() - 56))
        d.pack(anchor="w"); self._req_wrap.append(d)
        if x["url"] and not ok:
            l = tk.Label(line, text="Nexus Mods page", bg=CARD, fg=INFO, font=self.f_small, cursor="hand2")
            l.pack(anchor="w", pady=(2, 0)); l.bind("<Button-1>", lambda e, u=x["url"]: __import__("webbrowser").open(u))
        if x["key"] == "npcphysics":
            ttk.Button(row, text="Choose…", style="Small.Ghost.TButton", command=self.do_npc_physics).pack(side="right", anchor="n")

    def do_npc_physics(self):
        """Pick NPC body physics strength: what it affects and overrides, then install or remove."""
        import npcphysics
        st = npcphysics.status(wardrobe.GAME)
        info = npcphysics.describe()
        w = tk.Toplevel(self, bg=CARD); w.title(APP); w.transient(self); w.grab_set(); w.resizable(False, False)
        pad = dict(padx=20)
        tk.Label(w, text="NPC body physics", bg=CARD, fg=TEXT, font=self.f_card, anchor="w").pack(fill="x", pady=(16, 2), **pad)
        tk.Label(w, text="Tuned breast physics for the NPC bodies some outfits are built on. One setting for the "
                         "whole game; it doesn't change any costume file.", bg=CARD, fg=MUTED, font=self.f_small,
                 anchor="w", justify="left", wraplength=600).pack(fill="x", **pad)
        facts = tk.Frame(w, bg=CARD); facts.pack(fill="x", pady=(12, 0), **pad)
        for r, (k, label) in enumerate((("affects", "Affects"), ("changes", "Changes"),
                                        ("overrides", "Overrides"), ("not_covered", "Not covered"))):
            tk.Label(facts, text=label, bg=CARD, fg=TEXT, font=self.f_label, anchor="nw").grid(row=r, column=0, sticky="nw", pady=3, padx=(0, 14))
            tk.Label(facts, text=info[k], bg=CARD, fg=MUTED, font=self.f_small, anchor="w", justify="left",
                     wraplength=500).grid(row=r, column=1, sticky="w", pady=3)
        tk.Label(w, text="ON THIS PC", bg=CARD, fg=FAINT, font=(self.f_small[0], 8, "bold"), anchor="w").pack(fill="x", pady=(14, 2), **pad)
        live = tk.Label(w, text="Looking for other mods that replace these bodies…", bg=CARD, fg=MUTED, font=self.f_small,
                        anchor="w", justify="left", wraplength=600)
        live.pack(fill="x", **pad)
        users = tk.Frame(w, bg=CARD); users.pack(fill="x", pady=(6, 0), **pad)
        unote = tk.Label(users, text="Which installed costumes use these bodies?", bg=CARD, fg=MUTED, font=self.f_small,
                         anchor="w", justify="left", wraplength=470)
        unote.pack(side="left", fill="x", expand=True)
        def show_over(r):
            if not w.winfo_exists(): return
            if isinstance(r, Exception): live.config(text=f"Could not check other mods: {r}", fg=ERR); return
            if not r: live.config(text="No other mod replaces Kyrie's or Madam M's physics."); return
            verb = "Takes priority over" if st["state"] != "off" else "Will take priority over"
            live.config(text="\n".join(f"{verb} {o['name']} in {o['mod']} ({', '.join(o['bodies'])})" for o in r), fg=WARN)
        self.bg(lambda: npcphysics.overridden(wardrobe.GAME), show_over)
        def find_users():
            fb["state"] = "disabled"; unote.config(text="Checking every installed costume; this takes about a minute…")
            def shown(r):
                if not w.winfo_exists(): return
                if isinstance(r, Exception): unote.config(text=f"Could not check: {r}", fg=ERR); fb["state"] = "normal"; return
                unote.config(text=("Uses these bodies: " + "; ".join(f"{x['name']} ({', '.join(x['bodies'])})" for x in r))
                             if r else "No installed costume uses these bodies.", fg=TEXT if r else MUTED)
                fb.pack_forget()
            self.bg(lambda: npcphysics.affected(wardrobe.GAME), shown)
        fb = ttk.Button(users, text="Find…", style="Small.Ghost.TButton", command=find_users); fb.pack(side="right", anchor="n")
        tk.Label(w, text="STRENGTH", bg=CARD, fg=FAINT, font=(self.f_small[0], 8, "bold"), anchor="w").pack(fill="x", pady=(14, 2), **pad)
        pick = tk.StringVar(value=st["level"] if st["state"] != "off" and st["level"] else "off")
        opts = [("off", "Off", "the game's own physics, or another mod's copy")] +                [(lv["id"], lv["label"], lv["detail"]) for lv in npcphysics.LEVELS]
        for val, label, detail in opts:
            rb = tk.Radiobutton(w, text=f"{label}  ·  {detail}", value=val, variable=pick, bg=CARD, fg=TEXT,
                                selectcolor=CARD2, activebackground=CARD, activeforeground=TEXT, font=self.f_body,
                                anchor="w", highlightthickness=0, bd=0)
            rb.pack(fill="x", pady=1, **pad)
        if st["state"] == "modified":
            tk.Label(w, text="The installed copy was changed by hand or by an older version; applying replaces it (a backup is kept).",
                     bg=CARD, fg=WARN, font=self.f_small, anchor="w", justify="left", wraplength=600).pack(fill="x", pady=(6, 0), **pad)
        got = {}
        def ok(e=None):
            got["v"] = pick.get(); w.destroy()
        b = tk.Frame(w, bg=CARD); b.pack(fill="x", pady=16, **pad)
        ttk.Button(b, text="Apply", style="Accent.TButton", command=ok).pack(side="left")
        ttk.Button(b, text="Cancel", style="Ghost.TButton", command=w.destroy).pack(side="left", padx=8)
        w.bind("<Escape>", lambda e: w.destroy())
        self.wait_window(w)
        v = got.get("v")
        if v is None: return
        if v == "off" and st["state"] == "off": return
        if v != "off" and st["state"] == "on" and st["level"] == v: return
        label = dict((o[0], o[1]) for o in opts)[v]
        self.say(self.slog, "Turning NPC body physics off" if v == "off" else f"Installing NPC body physics ({label})", "head")
        fn = (lambda lg: npcphysics.remove(wardrobe.GAME, wardrobe.BACKUPS, lg)) if v == "off" else \
             (lambda lg: npcphysics.install(wardrobe.GAME, v, wardrobe.BACKUPS, lg))
        self.job(fn, self.slog, [self.dgo], self.dprog, lambda r: self.fill_setup())

    def fill_storage(self):
        def read():
            rows = []
            total, held = wardrobe.backup_usage()
            rows.append(("backups", "Backups", total, f"{self.format_size(held)} of it holds originals of patched costumes" if held else ""))
            rows.append(("remake_cache", "Remake character files", wardrobe.backup_folder_size(wardrobe.REMAKE_CACHE), ""))
            try:
                import rb2rm
                rows.append(("rebirth_cache", "Rebirth texture copies", wardrobe.backup_folder_size(rb2rm.REBIRTH_CACHE), ""))
            except Exception:
                pass
            rows.append(("work", "Conversion work files", wardrobe.backup_folder_size(wardrobe.CACHE) + wardrobe.backup_folder_size(wardrobe.OUT), ""))
            return rows
        def show(rows):
            for w in self.storage_rows.winfo_children(): w.destroy()
            if isinstance(rows, Exception):
                tk.Label(self.storage_rows, text=f"Could not read: {rows}", bg=CARD, fg=ERR, font=self.f_small).pack(anchor="w"); return
            g = self.storage_rows; g.columnconfigure(0, weight=1)
            for i, (key, label, size, note) in enumerate(rows):
                r = 2 * i; top = 0 if i == 0 else GAP
                tk.Label(g, text=label, bg=CARD, fg=TEXT, font=self.f_label, anchor="w").grid(row=r, column=0, sticky="w", pady=(top, 0))
                tk.Label(g, text=self.format_size(size), bg=CARD, fg=ACCENT_HI if size else FAINT, font=self.f_small, width=8,
                         anchor="e").grid(row=r, column=1, sticky="e", padx=(GAP, GAP), pady=(top, 0))
                if key == "backups":
                    ttk.Button(g, text="Open", style="Small.Ghost.TButton", command=lambda: self.open_dir(wardrobe.BACKUPS)).grid(
                        row=r, column=2, sticky="ew", padx=(0, GAP), pady=(top, 0))
                ttk.Button(g, text="Clear…", style="Small.Ghost.TButton", state="normal" if size else "disabled",
                           command=lambda k=key: self.do_clear(k)).grid(row=r, column=3, sticky="ew", pady=(top, 0))
                if note: tk.Label(g, text=note, bg=CARD, fg=MUTED, font=self.f_small, anchor="w").grid(row=r + 1, column=0, columnspan=4, sticky="w")
        self.bg(read, show)

    def format_size(self, size):
        value = float(size)
        for unit in ("B", "KB", "MB", "GB", "TB"):
            if value < 1024 or unit == "TB":
                return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
            value /= 1024

    def do_clear(self, key):
        if key == "backups":
            ch = self.choose("Clear backups. Originals of costumes Wardrobe VII patched are what Restore original files puts back.",
                             ["Keep originals of patched costumes (recommended)",
                              "Delete everything, including originals (patched costumes can't be restored)"], ok_text="Clear")
            if not ch: return
            fn = lambda lg: wardrobe.clear_backups(ch.startswith("Delete"), lg)
        elif key == "remake_cache":
            if not messagebox.askyesno(APP, "Delete the copied Remake character files?\n\nConverting to Remake needs them; Set up copies them again."): return
            fn = lambda lg: (shutil.rmtree(wardrobe.REMAKE_CACHE, ignore_errors=True), lg("Deleted the Remake character files."))
        elif key == "rebirth_cache":
            if not messagebox.askyesno(APP, "Delete the Rebirth texture copies?\n\nThey are read again when a conversion needs them."): return
            import rb2rm
            fn = lambda lg: rb2rm.clear_rebirth_cache(log=lg)
        else:
            if not messagebox.askyesno(APP, "Delete conversion work files?\n\nInstalled costumes are not affected."): return
            fn = lambda lg: ([shutil.rmtree(p, ignore_errors=True) for p in (wardrobe.CACHE, wardrobe.OUT)], lg("Deleted the work files."))
        self.job(fn, self.slog, [self.dgo], self.dprog, lambda r: self.fill_setup())

    def do_replace_presets(self):
        import bodypresets
        n = len(bodypresets.installed_others(wardrobe.GAME))
        if not messagebox.askyesno(APP, f"Move BodySliders' {n} other preset{'s' if n != 1 else ''} to the backups folder, so its menu lists "
                                        "only Wardrobe VII's six?\n\nNothing is deleted."): return
        self.job(lambda lg: bodypresets.install(wardrobe.GAME, lg, replace_others=True, backups=wardrobe.BACKUPS), self.slog,
                 [self.dgo, self.preset_go], self.dprog, lambda r: self.fill_setup())

    def do_setup(self):
        self.say(self.slog, "Setting up", "head")
        def finished(r):
            self.fill_setup(); self._models_cache = None
            if getattr(self, "jscanned", False): self.do_jscan()
        self.job(lambda lg: wardrobe.setup(log=lg), self.slog, [self.dgo], self.dprog, finished)

    # ------------------------------------------------------------ help
    def page_help(self):
        c = self.page("help", "Help", "Every option, the requirements, and what to do when something looks wrong.")
        body = self.card(c, fill="both", expand=True)
        t = tk.Text(body, wrap="word", font=self.f_body, bg=CARD, fg=TEXT, relief="flat", highlightthickness=0, borderwidth=0,
                    padx=12, pady=4, spacing1=0, spacing3=0, cursor="arrow")
        sb = ttk.Scrollbar(body, command=t.yview, style="Vertical.TScrollbar"); t["yscrollcommand"] = sb.set
        sb.pack(side="right", fill="y"); t.pack(side="left", fill="both", expand=True)
        self.render_markdown(t, wardrobe.HELP)
        t["state"] = "disabled"

    def render_markdown(self, t, path):
        """Show the help file's Markdown: headings, paragraphs, lists, tables, code, **bold** and `code`."""
        fam = self.f_body[0]
        t.tag_configure("h1", font=(self.f_title[0], 18, self.f_title[2]), spacing3=10)
        t.tag_configure("h2", font=(self.f_card[0], 14, self.f_card[2]), foreground=ACCENT, spacing1=20, spacing3=8)
        t.tag_configure("h3", font=self.f_card, spacing1=14, spacing3=6)
        t.tag_configure("p", spacing3=10, lmargin1=0, lmargin2=0)
        t.tag_configure("li", lmargin1=12, lmargin2=30, tabs=(30,), spacing3=4)
        t.tag_configure("tr", lmargin1=12, lmargin2=232, tabs=(232,), spacing1=4, spacing3=4)
        t.tag_configure("th", foreground=MUTED, font=self.f_label)
        t.tag_configure("rule", font=(fam, 2), background=LINE, lmargin1=12)
        t.tag_configure("b", font=self.f_label)
        t.tag_configure("code", font=self.f_mono, background=CARD2)
        t.tag_configure("gap", font=(fam, 4))
        t.tag_configure("pre", font=self.f_mono, background=CARD2, lmargin1=12, lmargin2=12)
        def inline(text, *tags):
            for i, part in enumerate(re.split(r"(\*\*[^*]+\*\*|`[^`]+`)", text)):
                if part.startswith("**") and part.endswith("**") and len(part) > 4: t.insert("end", part[2:-2], tags + ("b",))
                elif part.startswith("`") and part.endswith("`") and len(part) > 2: t.insert("end", part[1:-1], tags + ("code",))
                elif part: t.insert("end", part, tags)
        try: lines = open(path, encoding="utf-8").read().splitlines()
        except OSError: lines = [f"The help file was not found at {path}."]
        pre, last_tr, last_li = False, False, False
        for ln in lines:
            if ln.startswith("```"): pre = not pre; continue
            if pre: t.insert("end", "  " + ln + "\n", "pre"); continue
            if ln.startswith("|"):
                cells = [c.strip() for c in ln.strip().strip("|").split("|")]
                if all(re.fullmatch(r":?-{3,}:?", c) for c in cells): continue
                head = not last_tr
                inline(cells[0], "tr", "th" if head else "b")
                for c in cells[1:]: t.insert("end", "\t", "tr"); inline(c, "tr", *(("th",) if head else ()))
                t.insert("end", "\n", "tr")
                if head: t.insert("end", "\n", "rule")
                last_tr = True; continue
            if not ln.strip(): continue
            m = re.match(r"\s*(?:([-*])|(\d+)\.) (.*)", ln)
            if (last_tr or last_li) and not m: t.insert("end", "\n", "gap")
            last_tr, last_li = False, bool(m)
            h = re.match(r"(#{1,3}) (.*)", ln)
            if h and h.group(1) == "#": continue                   # the page already shows the title
            if h: inline(h.group(2), f"h{len(h.group(1))}"); t.insert("end", "\n", f"h{len(h.group(1))}"); continue
            if m: inline(("•" if m.group(1) else m.group(2) + ".") + "\t" + m.group(3), "li"); t.insert("end", "\n", "li"); continue
            inline(ln.strip(), "p"); t.insert("end", "\n", "p")


def main():
    App().mainloop()


if __name__ == "__main__":
    main()
