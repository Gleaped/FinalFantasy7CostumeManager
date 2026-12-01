"""Wardrobe VII window, the FF7 costume manager.

Sidebar pages: Costumes, Installed | Remake -> Rebirth, Rebirth -> Remake | Game caches, Setup, Help.
Every long job runs on a worker thread and reports through one queue, so the window never freezes.
"""
import os, sys, glob, threading, queue, traceback, re, zipfile
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import tkinter.font as tkfont
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wardrobe
from character_filter import matches_character_filter, update_character_selection
from installed_activity import ACTIVITY_FILTERS, ANY_ACTIVITY, installed_activities
import manage
import remakemods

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
        self.page_convert(); self.page_remake(); self.page_costumes(); self.page_installed(); self.page_physics_models()
        self.page_cache(); self.page_setup(); self.page_help()
        self.show("costumes")
        self.after(80, self.pump)
        self.after(400, self.health)

    # ------------------------------------------------------------ look and feel
    def _fonts(self):
        fam = "Segoe UI" if "Segoe UI" in tkfont.families() else "TkDefaultFont"
        semi = "Segoe UI Semibold" if "Segoe UI Semibold" in tkfont.families() else fam
        self.f_body = (fam, 10); self.f_small = (fam, 9); self.f_label = (semi, 10)
        self.f_title = (semi, 22); self.f_sub = (fam, 10); self.f_card = (semi, 11)
        self.f_brand = (semi, 15); self.f_nav = (fam, 11); self.f_mono = ("Cascadia Mono" if "Cascadia Mono" in tkfont.families() else "Consolas", 9)
        self.option_add("*Font", self.f_body)

    def _style(self):
        s = ttk.Style(self); s.theme_use("clam")
        s.configure(".", background=BG, foreground=TEXT, fieldbackground=CARD2, bordercolor=LINE,
                    lightcolor=LINE, darkcolor=LINE, troughcolor=CARD2, focuscolor=ACCENT, font=self.f_body)
        s.configure("Card.TFrame", background=CARD)
        s.configure("TLabel", background=CARD, foreground=TEXT)
        s.configure("Muted.TLabel", background=CARD, foreground=MUTED, font=self.f_small)
        s.configure("Field.TLabel", background=CARD, foreground=MUTED, font=self.f_label)
        s.configure("TEntry", fieldbackground=CARD2, foreground=TEXT, insertcolor=TEXT, padding=(8, 6), bordercolor=LINE)
        s.map("TEntry", bordercolor=[("focus", ACCENT)], lightcolor=[("focus", ACCENT)])
        s.configure("TCombobox", fieldbackground=CARD2, background=CARD2, foreground=TEXT, arrowcolor=MUTED, padding=(8, 5))
        s.map("TCombobox", fieldbackground=[("readonly", CARD2)], foreground=[("readonly", TEXT)],
              selectbackground=[("readonly", CARD2)], selectforeground=[("readonly", TEXT)],
              bordercolor=[("focus", ACCENT)], arrowcolor=[("hover", TEXT)])
        self.option_add("*TCombobox*Listbox.background", CARD2); self.option_add("*TCombobox*Listbox.foreground", TEXT)
        self.option_add("*TCombobox*Listbox.selectBackground", ACCENT_LO); self.option_add("*TCombobox*Listbox.font", self.f_body)
        for name, bg, fg, hi in (("Accent", ACCENT, "#071b26", ACCENT_HI), ("Ghost", CARD2, TEXT, LINE), ("Danger", "#3b2228", "#ffd0ca", "#593039")):
            s.configure(f"{name}.TButton", background=bg, foreground=fg, bordercolor=bg, lightcolor=bg, darkcolor=bg,
                        padding=(16, 8), font=self.f_label, focusthickness=0)
            s.map(f"{name}.TButton", background=[("disabled", CARD2), ("pressed", hi), ("active", hi)],
                  foreground=[("disabled", FAINT)], bordercolor=[("active", hi)], lightcolor=[("active", hi)], darkcolor=[("active", hi)])
        s.configure("Small.Ghost.TButton", padding=(10, 5), font=self.f_small)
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
        tk.Label(b, text=TAGLINE.upper(), font=(self.f_small[0], 8, "bold"), fg=FAINT, bg=SIDE).pack(anchor="w", pady=(3, 0))
        tk.Frame(b, bg=ACCENT, height=2, width=46).pack(anchor="w", pady=(10, 0))
        self._navhead(side, "WARDROBE")
        self._navitem(side, "costumes", "Costumes")
        self._navitem(side, "installed", "Installed")
        self._navhead(side, "CONVERSION")
        self._navitem(side, "convert", "Remake  →  Rebirth")
        self._navitem(side, "remake", "Rebirth  →  Remake")
        self._navhead(side, "TOOLS")
        self._navitem(side, "physics_models", "Physics models")
        self._navitem(side, "cache", "Game caches")
        self._navitem(side, "setup", "Setup")
        self._navitem(side, "help", "Help")
        foot = tk.Frame(side, bg=SIDE); foot.pack(side="bottom", fill="x", padx=22, pady=18)
        self.health_lbl = tk.Label(foot, text="●  Checking setup…", font=self.f_small, fg=MUTED, bg=SIDE, anchor="w", cursor="hand2")
        self.health_lbl.pack(fill="x"); self.health_lbl.bind("<Button-1>", lambda e: self.show("setup"))
        tk.Label(foot, text=f"{APP} {VERSION}", font=self.f_small, fg=FAINT, bg=SIDE, anchor="w").pack(fill="x", pady=(4, 0))

    def _navhead(self, side, text):
        tk.Label(side, text=text, font=(self.f_small[0], 8, "bold"), fg=FAINT, bg=SIDE, anchor="w").pack(fill="x", padx=24, pady=(14, 4))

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
        if key == "physics_models":
            self.after(50, self.refresh_physics_models)
        for k, p in self.pages.items():
            if k == key: p.pack(fill="both", expand=True)
            else: p.pack_forget()
        for k, paint in self.nav.items(): paint(k == key)

    # ------------------------------------------------------------ building blocks
    def page(self, key, title, subtitle):
        p = tk.Frame(self.body, bg=BG); self.pages[key] = p
        h = tk.Frame(p, bg=BG); h.pack(fill="x", padx=32, pady=(22, 12))
        tk.Label(h, text=title, font=self.f_title, fg=TEXT, bg=BG, anchor="w").pack(fill="x")
        desc = tk.Label(h, text=subtitle, font=self.f_sub, fg=MUTED, bg=BG, anchor="w", justify="left", wraplength=900)
        desc.pack(fill="x", pady=(2, 0)); desc.bind("<Configure>", self._fit_wrap)
        c = tk.Frame(p, bg=BG); c.pack(fill="both", expand=True, padx=32, pady=(0, 26))
        return c

    def _fit_wrap(self, event):
        width = max(240, event.width - 8)
        if int(event.widget.cget("wraplength")) != width:
            event.widget.configure(wraplength=width)

    def card(self, parent, title=None, hint=None, wrap=480, **pack):
        outer = tk.Frame(parent, bg=LINE); outer.pack(**({"fill": "x", "pady": (0, 12)} | pack))
        f = ttk.Frame(outer, style="Card.TFrame", padding=(18, 12)); f.pack(fill="both", expand=True, padx=1, pady=1)
        if title:
            ttk.Label(f, text=title, font=self.f_card).pack(anchor="w")
            if hint: ttk.Label(f, text=hint, style="Muted.TLabel", wraplength=wrap, justify="left").pack(anchor="w", pady=(2, 0))
        body = ttk.Frame(f, style="Card.TFrame"); body.pack(fill="both", expand=True, pady=(10 if title else 0, 0))
        return body

    def field(self, parent, r, label, widget, *buttons, hint=None):
        ttk.Label(parent, text=label, style="Field.TLabel").grid(row=r, column=0, sticky="w", pady=(6, 2), columnspan=2)
        widget.grid(row=r + 1, column=0, sticky="ew", pady=(0, 2))
        if buttons:
            bf = ttk.Frame(parent, style="Card.TFrame"); bf.grid(row=r + 1, column=1, sticky="e", padx=(8, 0))
            for b in buttons: b.pack(in_=bf, side="left", padx=(0, 4)); b.lift(bf)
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
        prog.pack(fill="x", pady=(12, 0))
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
            bad = [n for n, ok, _, _ in wardrobe.requirements()
                   if not ok and not n.startswith(("BodySliders", "7-Zip", "Remake cache", "Templates not"))]
            return bad
        def show(bad):
            if isinstance(bad, Exception) or bad:
                self.health_lbl.config(text="●  Setup needs attention", fg=WARN)
            else:
                self.health_lbl.config(text="●  Ready", fg=ACCENT)
        self.bg(check, show)

    # ------------------------------------------------------------ Remake -> Rebirth
    def page_convert(self):
        c = self.page("convert", "Remake  →  Rebirth",
                      "Turn an FF7 Remake costume mod into a Rebirth costume you pick in DressCode. "
                      "Nothing in the game or any other mod is replaced.")
        left = tk.Frame(c, bg=BG, width=520); left.pack(side="left", fill="y"); left.pack_propagate(False)
        right = tk.Frame(c, bg=BG); right.pack(side="left", fill="both", expand=True, padx=(16, 0))

        self.src = tk.StringVar(); self.char = tk.StringVar(value=AUTO); self.look = tk.StringVar()
        self.name = tk.StringVar(); self.disp = tk.StringVar(); self.mesh = tk.StringVar(value=AUTO)
        self.out = tk.StringVar(value=wardrobe.OUT); self.install = tk.BooleanVar(value=True)
        self.physics = tk.BooleanVar(value=True)

        s = self.card(left, "1   Costume", "The .pak, the folder it is in, or the .zip / .rar / .7z straight from Nexus.")
        r = self.field(s, 0, "Remake mod", ttk.Entry(s, textvariable=self.src),
                       ttk.Button(s, text="File…", style="Small.Ghost.TButton", command=self.pick_file),
                       ttk.Button(s, text="Folder…", style="Small.Ghost.TButton", command=self.pick_dir))
        self.src_entry = s.grid_slaves(row=1, column=0)[0]; self.src_entry.bind("<Return>", lambda e: self.do_inspect())

        o = self.card(left, "2   Options", "Filled in after the mod is read. Change only what you want different.")
        o.columnconfigure(0, weight=1); o.columnconfigure(1, weight=1)
        half = lambda col, label, w, row: (ttk.Label(o, text=label, style="Field.TLabel").grid(row=row, column=col, sticky="w", pady=(6, 2), padx=(0 if col == 0 else 8, 0)),
                                           w.grid(row=row + 1, column=col, sticky="ew", padx=(0 if col == 0 else 8, 0)))
        self.char_cb = ttk.Combobox(o, textvariable=self.char, state="readonly", values=[AUTO] + list(wardrobe.templates(quick=True)))
        self.char_cb.bind("<<ComboboxSelected>>", lambda e: self.char_changed())
        self.mesh_cb = ttk.Combobox(o, textvariable=self.mesh, state="readonly", values=[AUTO])
        half(0, "Character", self.char_cb, 0); half(1, "Mesh", self.mesh_cb, 0)
        self.look_cb = ttk.Combobox(o, textvariable=self.look, state="readonly", values=["0  Default look"]); self.look.set("0  Default look")
        half(0, "Build on look", self.look_cb, 2); half(1, "Mod name", ttk.Entry(o, textvariable=self.name), 2)
        ttk.Label(o, text="DressCode name", style="Field.TLabel").grid(row=4, column=0, columnspan=2, sticky="w", pady=(6, 2))
        ttk.Entry(o, textvariable=self.disp).grid(row=5, column=0, columnspan=2, sticky="ew")

        x = self.card(left, "3   Extras")
        self.phys_cb = ttk.Checkbutton(x, text="Body physics + BodySliders body group", variable=self.physics)
        self.phys_cb.pack(anchor="w")
        self.phys_hint = ttk.Label(x, style="Muted.TLabel", wraplength=440, justify="left",
                                   text="On by default for Tifa, Aerith and Yuffie. Off for Cloud: tick it for Cloud costumes with a female body.")
        self.phys_hint.pack(anchor="w", padx=(26, 0))
        ttk.Checkbutton(x, text="Install into Rebirth when done", variable=self.install).pack(anchor="w", pady=(8, 0))
        ttk.Label(x, style="Muted.TLabel", text="Any existing copy is backed up to " + wardrobe.BACKUPS + " first.").pack(anchor="w", padx=(26, 0))

        bar, self.prog = self.actionbar(left)
        self.go = ttk.Button(bar, text="Convert", style="Accent.TButton", command=self.do_convert); self.go.pack(side="left")
        self.insp = ttk.Button(bar, text="Inspect", style="Ghost.TButton", command=self.do_inspect); self.insp.pack(side="left", padx=8)
        self.bgo = ttk.Button(bar, text="Convert a folder…", style="Ghost.TButton", command=self.do_convert_folder); self.bgo.pack(side="left")
        ttk.Button(bar, text="Output folder", style="Ghost.TButton", command=lambda: self.open_dir(self.out.get())).pack(side="right")

        self.log = self.logbox(right)
        self.say(self.log, "Pick a Remake costume to begin. The tool reads it, detects the character and fills in the options.", "dim")

    def pick_file(self):
        p = filedialog.askopenfilename(title="Remake costume mod", filetypes=[("Remake mod", "*.pak *.zip *.rar *.7z"), ("All files", "*.*")])
        if p: self.set_source(p)

    def pick_dir(self):
        p = filedialog.askdirectory(title="Folder holding the Remake mod's .pak")
        if p: self.set_source(p)

    def set_source(self, p):
        self.src.set(os.path.normpath(p)); self.mesh_cb["values"] = [AUTO]; self.mesh.set(AUTO); self.name.set(""); self.disp.set("")
        self.do_inspect()

    def char_changed(self, character=None):
        c = character or self.char.get()
        if c == AUTO:
            self.look_cb["values"] = ["0  Default look"]; self.look.set("0  Default look"); return
        self.set_physics(c)
        self.look_cb["values"] = ["0  Default look"]; self.look.set("0  Default look")
        def show(r):
            if (character or self.char.get()) != c: return            # picked another one meanwhile
            if isinstance(r, Exception):
                self.say(self.log, f"Warning: could not read the {c} template ({r})"); return
            looks = [f"{k}  {n}" for k, n in enumerate(r)] or ["0  Default look"]
            self.look_cb["values"] = looks; self.look.set(looks[0])
        self.bg(lambda: wardrobe.template_looks(c), show)

    def set_physics(self, c):
        ok = bool(c) and wardrobe.physics_supported(c)
        self.physics.set(ok and wardrobe.physics_default(c))
        self.phys_cb.state(["!disabled"] if ok else ["disabled"])
        if not c: hint = "On by default for Tifa, Aerith and Yuffie. Off for the others: tick it for a costume with a female body. Regions follow the Costumes page."
        elif not ok: hint = f"Not available for {c}: no physics asset for this character's outfits."
        elif wardrobe.physics_default(c): hint = f"On for {c}. Untick it to keep the costume's chest rigid."
        else: hint = f"Off for {c}. Tick it for a costume with a female body."
        self.phys_hint["text"] = hint

    def do_inspect(self):
        src = self.src.get().strip()
        if not src: return
        self.say(self.log, f"Reading {src}", "head")
        def both(lg):
            info = wardrobe.inspect(src, log=lg)
            try: info["cache"] = wardrobe.cache_needs(src, lg, info)
            except Exception as e: info["cache"] = None; lg(f"Warning: could not work out the Remake cache needs ({e})")
            return info
        self.job(both, self.log, [self.go, self.insp], self.prog, self.inspected)

    def inspected(self, info):
        if not info: return
        ms = info["meshes"]
        self.mesh_cb["values"] = [AUTO] + [m["name"] for m in ms]
        for m in ms:
            self.say(self.log, f"  mesh {m['name']:<24} {m['character'] or '?':<8} {m['size'] / 1e6:5.1f} MB")
        ch = ms[0]["character"]
        self.say(self.log, f"Character: {ch}" if ch else "Warning: character not detected, choose one under Options", "info" if ch else None)
        if ch and ch not in wardrobe.templates():
            self.say(self.log, f"Warning: no {ch}_Integrade template is installed (see Setup)")
        c = info.get("cache")
        if c:
            pl = lambda ps: ", ".join(f"{a} {b:.0f}%" for a, b in ps)
            if c["needs"] and c["cached"]: self.say(self.log, f"Remake cache: needed for {pl(c['major'])}, and it is on this PC.", "ok")
            elif c["needs"]: self.say(self.log, f"Warning: this costume needs the Remake cache ({pl(c['major'])} use vanilla Remake textures). Open Remake cache first.")
            elif c["minor"]: self.say(self.log, f"Remake cache: optional (only face parts are vanilla: {pl(c['parts'])}).", "dim")
            else: self.say(self.log, "Remake cache: not needed, the mod ships every texture.", "dim")
        if not self.name.get(): self.name.set(wardrobe.default_name(self.src.get(), ch))
        if not self.disp.get(): self.disp.set(self.name.get().replace("_", " "))
        if self.char.get() == AUTO:
            if ch in wardrobe.templates(): self.char_changed(ch)
            else: self.set_physics(ch)
        self.say(self.log, "Ready. Press Convert.", "ok")

    def do_convert(self):
        src = self.src.get().strip()
        if not src: messagebox.showinfo(APP, "Pick a Remake costume mod first."); return
        ch = None if self.char.get() == AUTO else self.char.get()
        mesh = None if self.mesh.get() == AUTO else self.mesh.get()
        args = dict(character=ch, look=(self.look.get().split() or ["0"])[0], name=self.name.get() or None,
                    display=self.disp.get() or None, install=self.install.get(), mesh=mesh, out=self.out.get(),
                    physics=self.physics.get() if str(self.phys_cb["state"]) != "disabled" else False,
                    regions=self._jregions() or None)
        self.say(self.log, f"Converting {src}", "head")
        self.job(lambda lg: wardrobe.run(src, log=lg, **args), self.log, [self.go, self.insp], self.prog, self.converted)

    def do_convert_folder(self):
        d = filedialog.askdirectory(title="Folder holding Remake costume downloads")
        if not d: return
        d = os.path.normpath(d)
        try: items = manage.batch_items(d)
        except Exception: items = []
        if not items: messagebox.showinfo(APP, f"No .pak, .zip, .rar or .7z in {d}."); return
        inst = self.install.get()
        existing = [item for item in items if manage._already(item)]
        reconvert = False
        if existing:
            reconvert = messagebox.askyesno(
                APP,
                f"{len(existing)} download{'s were' if len(existing) != 1 else ' was'} converted before. "
                "Re-convert them with the current mesh fix? This rebuilds their costumes from the original "
                "Remake downloads; installed copies will be backed up first.",
            )
        if not messagebox.askyesno(APP, f"Convert {len(items)} download{'s' if len(items) != 1 else ''} in {d}?\n\n"
                                        "Each one gets its character, look and physics detected by itself. Ones converted before are "
                                        + ("re-converted." if reconvert else "skipped.") +
                                        (f" Each is installed into Rebirth (an existing copy goes to {wardrobe.BACKUPS} first)."
                                                      if inst else f" They are built into {self.out.get()} only.")): return
        self.say(self.log, f"Converting every Remake mod in {d}", "head")
        def finished(r):
            if not r: return
            ok, skip, bad = r
            self.say(self.log, f"Done: {len(ok)} converted, {len(skip)} skipped, {len(bad)} failed.", "ok" if not bad else "warn")
            self.fill_installed()
        self.job(lambda lg: manage.convert_folder(d, inst, not reconvert, None, lg, out=self.out.get()),
                 self.log, [self.go, self.insp, self.bgo], self.prog, finished)

    def converted(self, res):
        if not res: return
        if res.get("installed"):
            self.say(self.log, f"Done. Start Rebirth, open DressCode and pick “{self.disp.get() or os.path.basename(res['mod'])}” for {res['character']}.", "ok")
            self.fill_installed()
        else:
            self.say(self.log, f"Done. The mod is in {res['mod']}. Tick Install, or copy that folder into {wardrobe.MODS}.", "ok")

    # ------------------------------------------------------------ Rebirth -> Remake
    def page_remake(self):
        c = self.page("remake", "Rebirth  →  Remake",
                      "Bring a Rebirth costume mod to FF7 Remake. It replaces that character's standard outfit, "
                      "built from your own vanilla Remake files (cache them once under Game caches).")
        left = tk.Frame(c, bg=BG, width=520); left.pack(side="left", fill="y"); left.pack_propagate(False)
        right = tk.Frame(c, bg=BG); right.pack(side="left", fill="both", expand=True, padx=(16, 0))
        self.rsrc = tk.StringVar(); self.rchar = tk.StringVar(value=AUTO); self.rmesh = tk.StringVar()
        self.rname = tk.StringVar(); self.rinstall = tk.BooleanVar(value=True)

        s = self.card(left, "1   Costume", "Pick an installed Rebirth mod, or browse to a mod folder, .utoc or download.")
        self.rsrc_cb = ttk.Combobox(s, textvariable=self.rsrc, values=self.rebirth_mods())
        self.rsrc_cb.bind("<<ComboboxSelected>>", lambda e: self.rsource_set())
        self.field(s, 0, "Rebirth mod", self.rsrc_cb,
                   ttk.Button(s, text="File…", style="Small.Ghost.TButton", command=self.rpick_file),
                   ttk.Button(s, text="Folder…", style="Small.Ghost.TButton", command=self.rpick_dir))

        o = self.card(left, "2   Options")
        o.columnconfigure(0, weight=1); o.columnconfigure(1, weight=1)
        ttk.Label(o, text="Character", style="Field.TLabel").grid(row=0, column=0, sticky="w", pady=(6, 2))
        ttk.Label(o, text="Mesh (optional)", style="Field.TLabel").grid(row=0, column=1, sticky="w", pady=(6, 2), padx=(8, 0))
        cb = ttk.Combobox(o, textvariable=self.rchar, state="readonly", values=[AUTO] + list(wardrobe.CHARACTERS.values()))
        cb.grid(row=1, column=0, sticky="ew"); cb.bind("<<ComboboxSelected>>", lambda e: self.rcache_note())
        ttk.Entry(o, textvariable=self.rmesh).grid(row=1, column=1, sticky="ew", padx=(8, 0))
        ttk.Label(o, text="Output name", style="Field.TLabel").grid(row=2, column=0, columnspan=2, sticky="w", pady=(6, 2))
        ttk.Entry(o, textvariable=self.rname).grid(row=3, column=0, columnspan=2, sticky="ew")
        self.rnote = ttk.Label(o, style="Muted.TLabel", wraplength=440, justify="left"); self.rnote.grid(row=4, column=0, columnspan=2, sticky="w", pady=(8, 0))

        x = self.card(left, "3   Install")
        ttk.Checkbutton(x, text="Install into Remake when done", variable=self.rinstall).pack(anchor="w")
        ttk.Label(x, style="Muted.TLabel", wraplength=440, justify="left",
                  text="Goes to Remake's End\\Content\\Paks\\~mods. Any existing copy is backed up to " + wardrobe.BACKUPS + " first.").pack(anchor="w", padx=(26, 0))

        bar, self.rprog = self.actionbar(left)
        self.rgo = ttk.Button(bar, text="Port to Remake", style="Accent.TButton", command=self.do_port); self.rgo.pack(side="left")
        ttk.Button(bar, text="Output folder", style="Ghost.TButton", command=lambda: self.open_dir(wardrobe.OUT)).pack(side="right")
        self.rlog = self.logbox(right)
        self.say(self.rlog, "How it works: the costume's mesh replaces the character's standard outfit. Its parts go onto the "
                            "Remake materials that fit them (hair, face, skin, clothing) and the textures are packed to match. "
                            "Rebirth-only physics bones follow their parent bone.", "dim")
        self.rcache_note()

    def rebirth_mods(self):
        out = []
        for d in sorted(glob.glob(os.path.join(wardrobe.MODS, "*"))):
            if os.path.isdir(d) and glob.glob(os.path.join(d, "**", "*.utoc"), recursive=True) and not os.path.basename(d).endswith("_Integrade"):
                out.append(d)
        return out

    def rpick_file(self):
        p = filedialog.askopenfilename(title="Rebirth costume mod", initialdir=wardrobe.MODS if os.path.isdir(wardrobe.MODS) else None,
                                       filetypes=[("Rebirth mod", "*.utoc *.zip *.rar *.7z"), ("All files", "*.*")])
        if p: self.rsrc.set(os.path.normpath(p)); self.rsource_set()

    def rpick_dir(self):
        p = filedialog.askdirectory(title="Rebirth mod folder", initialdir=wardrobe.MODS if os.path.isdir(wardrobe.MODS) else None)
        if p: self.rsrc.set(os.path.normpath(p)); self.rsource_set()

    def rsource_set(self):
        import rb2rm
        self.rname.set(rb2rm.default_name(self.rsrc.get()))
        src = self.rsrc.get()
        self.say(self.rlog, f"Selected {src}", "head")
        def show(r):
            if isinstance(r, Exception): self.say(self.rlog, f"  could not read it: {r}", "warn"); return
            if r["format"] == OLD:
                self.say(self.rlog, f"Made before Rebirth 1.005. That's fine here: it is read as the current format.", "dim")
            if not r["folders"]: self.say(self.rlog, "It ships every texture it uses; nothing is needed from the Rebirth cache.", "dim")
            for f, ok in r["folders"].items():
                self.say(self.rlog, f"  borrows game textures from {f.split('/')[-1]}: " +
                         ("in the Rebirth cache" if ok else "not cached yet, read from your Rebirth install during the port"),
                         "dim" if ok else "info")
        self.bg(lambda: rb2rm.rebirth_cache_needs(src), show)

    def rcache_note(self):
        have = wardrobe.remake_cache_info()
        c = self.rchar.get()
        if c != AUTO and c not in have:
            self.rnote.config(text=f"{c} is not in your Remake cache yet. Cache it under Game caches first.", foreground=WARN)
        else:
            self.rnote.config(text=("Remake cache: " + ", ".join(have)) if have else "Nothing is cached yet. Open Game caches first.",
                              foreground=MUTED if have else WARN)

    def do_port(self):
        src = self.rsrc.get().strip()
        if not src: messagebox.showinfo(APP, "Pick a Rebirth costume mod first."); return
        import rb2rm
        ch = None if self.rchar.get() == AUTO else self.rchar.get()
        args = dict(character=ch, mesh=self.rmesh.get().strip() or None, name=self.rname.get().strip() or None,
                    out=wardrobe.OUT, install=self.rinstall.get())
        self.say(self.rlog, f"Porting {src}", "head")
        self.job(lambda lg: rb2rm.port(src, log=lg, **args), self.rlog, [self.rgo], self.rprog, self.ported)

    def ported(self, res):
        if not res: return
        if res.get("installed"):
            self.say(self.rlog, f"Done. Start Remake: {res['character']}'s standard outfit is now this costume.", "ok")
            self.fill_installed()
        else:
            self.say(self.rlog, f"Done. The pak is {res['pak']}. Copy its folder into Remake's End\\Content\\Paks\\~mods.", "ok")

    # ------------------------------------------------------------ costumes
    JFILTERS = ("Can patch", "Needs 1.005 update", "Turned off", "Conflicts", "Everything")
    JTAG = {"ready": "ready", "retrofitted": "done", "has physics": "dim", "native": "dim",
            "unsupported": "warn", "vanilla LODs": "warn", "no physics": "dim", "remake": "ready"}
    JSHOW = {"ready": "Ready", "retrofitted": "✓  Added", "has physics": "Has physics", "native": "Built in",
             "unsupported": "Unsupported", "vanilla LODs": "Not yet", "no physics": "No physics"}
    JPH = "Search costumes"
    JNOPRESET = "Don't change"

    def page_costumes(self):
        c = self.page("costumes", "Costumes",
                      "Manage Rebirth costumes, format updates, and body physics. Original files are backed up before patching and can be restored from Installed.")
        top = tk.Frame(c, bg=BG); top.pack(fill="x", pady=(0, 6))
        self.jfilter = tk.StringVar(value=self.JFILTERS[0]); self.jsearch = tk.StringVar()
        self.jgame = tk.StringVar(value="Rebirth")
        tk.Label(top, text="Game", bg=BG, fg=MUTED, font=self.f_small).pack(side="left", padx=(0, 6))
        ttk.Combobox(top, textvariable=self.jgame, values=("Rebirth", "Remake"), state="readonly", width=9).pack(side="left", padx=(0, 12))
        self.jgame.trace_add("write", lambda *a: self.game_changed())
        self.jfbox = ttk.Combobox(top, textvariable=self.jfilter, values=self.JFILTERS, state="readonly", width=18); self.jfbox.pack(side="left")
        se = ttk.Entry(top, textvariable=self.jsearch, width=20); se.pack(side="left", fill="x", expand=True, padx=(10, 4))
        self._placeholder(se, self.jsearch, self.JPH)
        self.jfilter.trace_add("write", lambda *a: self.fill_costumes())
        self._costume_filter_after = None
        self.jsearch.trace_add("write", lambda *a: self.schedule_costume_filter())
        self.jclear_filters = ttk.Button(top, text="Clear filters", style="Small.Ghost.TButton",
                                         command=self.clear_costume_filters, state="disabled")
        self.jclear_filters.pack(side="left", padx=(2, 8))
        # Character filtering belongs to the main filter row. Keep a persistent
        # multi-selection and rebuild its menu when a scan discovers new characters.
        self.jchar_selected = set()
        self.jchar_vars = {}
        self.jchar_values = ()
        self.jcbox = ttk.Menubutton(top, text="Characters: All", style="Ghost.TButton")
        self.jcmenu = tk.Menu(self.jcbox, tearoff=False, bg=CARD2, fg=TEXT,
                              activebackground=ACCENT_LO, activeforeground=TEXT)
        self.jcbox["menu"] = self.jcmenu
        self.jcbox.pack(side="left", padx=(0, 6))
        self.addphys = tk.BooleanVar(value=False)
        bulk = tk.Frame(c, bg=BG); bulk.pack(fill="x", pady=(0, 8))
        self.jallv = ttk.Button(bulk, text="Select all shown", style="Small.Ghost.TButton", command=self.jselect_shown)
        self.jallv.pack(side="left")
        self.fall = ttk.Button(bulk, text="Select outdated", style="Small.Ghost.TButton", command=self.fselect_old); self.fall.pack(side="left", padx=6)
        self.jall = ttk.Button(bulk, text="Select all ready", style="Small.Ghost.TButton", command=self.jselect_ready); self.jall.pack(side="left")
        self.jcount = tk.Label(bulk, text="", bg=BG, fg=MUTED, font=self.f_small); self.jcount.pack(side="right", padx=(8, 0))
        self.jrescan = ttk.Button(bulk, text="Scan again", style="Ghost.TButton", command=self.do_jscan); self.jrescan.pack(side="right")
        opt = self.jopt = tk.Frame(c, bg=BG); opt.pack(fill="x", pady=(0, 10))
        self.jdesc = c.master.winfo_children()[0].winfo_children()[1]; self.jdesc_rb = self.jdesc["text"]
        self.jskip = tk.BooleanVar(value=True)
        self.jskipbtn = ttk.Checkbutton(opt, text="Skip costumes that already have physics", variable=self.jskip,
                                        style="Bg.TCheckbutton", command=self.jsel_changed)
        self.jskipbtn.pack(side="left")
        tk.Label(opt, text="Existing physics", bg=BG, fg=MUTED, font=self.f_small).pack(side="left", padx=(14, 6))
        self.joverwrite = tk.StringVar(value=wardrobe.OVERWRITE_MODES["missing"])
        self.joverwritebox = ttk.Combobox(opt, textvariable=self.joverwrite,
                                          values=tuple(wardrobe.OVERWRITE_MODES.values()),
                                          state="readonly", width=48)
        self.joverwritebox.pack(side="left")
        self.joverwrite.trace_add("write", lambda *a: self._overwrite_changed())
        opt2 = self.jopt2 = tk.Frame(c, bg=BG); opt2.pack(fill="x", pady=(0, 10))
        self.jreg = {k: tk.BooleanVar(value=True) for k in wardrobe.REGIONS}
        self.jregbtn = ttk.Menubutton(opt2, text="Regions: all", style="Ghost.TButton")
        rm_ = tk.Menu(self.jregbtn, tearoff=False, bg=CARD2, fg=TEXT, activebackground=ACCENT_LO, activeforeground=TEXT)
        rm_.add_command(label="All regions", command=lambda: self._set_regions(True))
        rm_.add_separator()
        for k in wardrobe.REGIONS:
            rm_.add_checkbutton(label=k.capitalize(), variable=self.jreg[k], command=self._regions_changed)
        self.jregbtn["menu"] = rm_; self.jregbtn.pack(side="left", padx=(24, 0))
        tk.Label(opt2, text="BodySliders preset", bg=BG, fg=MUTED, font=self.f_small).pack(side="left", padx=(24, 8))
        try: self.jpresets = wardrobe.presets()
        except Exception: self.jpresets = []
        self.jpreset = tk.StringVar(value=self.JNOPRESET)
        ttk.Combobox(opt2, textvariable=self.jpreset, values=(self.JNOPRESET,) + tuple(self.jpresets), state="readonly",
                     width=28).pack(side="left")
        self.jpreset.trace_add("write", lambda *a: self.jsel_changed())
        self.jpgo = ttk.Button(opt2, text="Apply preset to selected", style="Ghost.TButton", command=self.do_jpreset, state="disabled")
        self.jpgo.pack(side="left", padx=8)

        body = self.card(c, fill="both", expand=True); self.jbody = body.master.master
        pv = tk.Frame(body, bg=CARD, width=270); pv.pack(side="right", fill="y", padx=(14, 0)); pv.pack_propagate(False)
        box = tk.Frame(pv, bg=CARD2, width=256, height=256); box.pack(anchor="n", pady=(2, 10)); box.pack_propagate(False)
        self.pvimg = tk.Label(box, bg=CARD2, text="", fg=FAINT, font=self.f_small, compound="center")
        self.pvimg.pack(fill="both", expand=True)
        self.pvname = tk.Label(pv, bg=CARD, fg=TEXT, font=self.f_label, wraplength=256, justify="left", anchor="w")
        self.pvname.pack(fill="x")
        self.pvinfo = tk.Label(pv, bg=CARD, fg=MUTED, font=self.f_small, wraplength=256, justify="left", anchor="w")
        self.pvinfo.pack(fill="x", pady=(4, 0))
        self.pvwarn = tk.Label(pv, bg=CARD, fg=WARN, font=self.f_small, wraplength=256, justify="left", anchor="w")
        self.pvwarn.pack(fill="x", pady=(6, 0))
        cols = ("on", "format", "status", "character", "kind", "detail")
        self.jtree = ttk.Treeview(body, columns=cols, show="tree headings", selectmode="extended", style="Thumb.Treeview", height=6)
        self.jtree.heading("#0", text="Costume", anchor="w"); self.jtree.column("#0", width=320)
        self.jhead = {"#0": "Costume"}; self.jsort = None; self.jcolf = {}
        for col, w, t in zip(cols, (80, 120, 100, 90, 80, 260), ("State", "Game format", "Physics", "Character", "Type", "Notes")):
            self.jhead[col] = t
            self.jtree.heading(col, text=t, anchor="w"); self.jtree.column(col, width=w, anchor="w", stretch=col == "detail")
        for col in self.jhead: self.jtree.heading(col, command=lambda k=col: self.sort_by(k))
        self.jtree["displaycolumns"] = ("character", "on", "format", "status", "kind", "detail")
        self.jtree.bind("<Button-3>", self.head_menu)
        for tag, col in (("ready", TEXT), ("done", ACCENT_HI), ("warn", WARN), ("dim", FAINT), ("old", WARN), ("off", FAINT)): self.jtree.tag_configure(tag, foreground=col)
        sb = ttk.Scrollbar(body, command=self.jtree.yview, style="Vertical.TScrollbar"); self.jtree["yscrollcommand"] = sb.set
        xsb = ttk.Scrollbar(body, orient="horizontal", command=self.jtree.xview, style="Horizontal.TScrollbar")
        self.jtree["xscrollcommand"] = xsb.set
        sb.pack(side="right", fill="y"); xsb.pack(side="bottom", fill="x"); self.jtree.pack(fill="both", expand=True)
        self.jtree.bind("<<TreeviewSelect>>", lambda e: self.jsel_changed())
        self.jtree.bind("<Double-1>", lambda e: self.do_physics())
        self.jtree.bind("<Control-a>", lambda e: (self.jselect_shown(), "break")[1])
        bar = tk.Frame(c, bg=BG); bar.pack(fill="x")
        actions = tk.Frame(bar, bg=BG); actions.pack(fill="x")
        installrow = tk.Frame(bar, bg=BG); installrow.pack(fill="x", pady=(6, 0))
        self.fgo = ttk.Button(actions, text="Update to 1.005", style="Accent.TButton", command=self.do_update, state="disabled"); self.fgo.pack(side="left", padx=(0, 8))
        self.jgo = ttk.Button(actions, text="Add physics", style="Accent.TButton", command=self.do_physics, state="disabled"); self.jgo.pack(side="left")
        self.jmodel = ttk.Button(actions, text="Physics model…", style="Ghost.TButton",
                                 command=self.do_physics_model, state="disabled")
        self.jmodel.pack(side="left", padx=(8, 0))
        self.jdefault = ttk.Button(actions, text="Set character default…", style="Ghost.TButton",
                                   command=self.do_physics_default, state="disabled")
        self.jdefault.pack(side="left", padx=(8, 0))
        self.ongo = ttk.Button(actions, text="Turn off", style="Ghost.TButton", command=self.do_toggle, state="disabled"); self.ongo.pack(side="left", padx=(8, 0))
        self.jvalidate = ttk.Button(actions, text="Validate selected", style="Ghost.TButton", command=self.do_validate, state="disabled")
        self.jvalidate.pack(side="left", padx=(12, 0))
        self.jrepair = ttk.Button(actions, text="Repair & validate selected", style="Ghost.TButton",
                                  command=self.do_repair_validate, state="disabled")
        self.jrepair.pack(side="left", padx=(12, 0))
        self.addgo = ttk.Button(installrow, text="Add downloaded mod…", style="Accent.TButton", command=self.do_add); self.addgo.pack(side="right")
        self.jwith = ttk.Checkbutton(installrow, text="with physics", variable=self.addphys, style="Bg.TCheckbutton")
        self.jwith.pack(side="right", padx=(0, 12))
        self.jsel = tk.Label(installrow, text="Pick one or more Ready costumes.", bg=BG, fg=MUTED, font=self.f_small); self.jsel.pack(side="left")
        self.jprog = ttk.Progressbar(c, mode="determinate", value=0, style="Horizontal.TProgressbar"); self.jprog.pack(fill="x", pady=(12, 12))
        self.jlog = self.logbox(c, height=7)
        self.jcands = []; self.jrows = {}; self.jbusy = False
        self.thumb_small = {}; self.thumb_big = {}; self.thumb_path = {}; self.jiid = {}; self.thumbing = False
        self.say(self.jlog, "The first scan reads every mod (a minute or two); after that only new or changed mods are read.", "dim")
        if self.jpresets:
            self.say(self.jlog, "BodySliders preset: a body type (one name shared by several characters) uses each character's own version. "
                     "It is saved as BodySliders' setting for that outfit; the preset files are only read.", "dim")

    def _placeholder(self, entry, var, text):
        def on(e=None):
            if var.get() == text: var.set(""); entry.config(foreground=TEXT)
        def off(e=None):
            if not var.get(): var.set(text); entry.config(foreground=FAINT)
        entry.bind("<FocusIn>", on); entry.bind("<FocusOut>", off); off()

    def schedule_costume_filter(self):
        pending = getattr(self, "_costume_filter_after", None)
        if pending:
            self.after_cancel(pending)
        self._costume_filter_after = self.after(140, self._apply_costume_filter)

    def _apply_costume_filter(self):
        self._costume_filter_after = None
        self.fill_costumes()

    def clear_costume_filters(self):
        pending = getattr(self, "_costume_filter_after", None)
        if pending:
            self.after_cancel(pending)
            self._costume_filter_after = None
        self.jsearch.set("")
        self.jfilter.set(self.JFILTERS[4] if self._remake() else self.JFILTERS[0])
        self.jcolf.clear()
        self._select_all_characters()
        self.fill_costumes()

    JCOLS = ("#0", "on", "format", "status", "character", "kind", "detail")

    def _set_regions(self, on):
        for v in self.jreg.values(): v.set(on)
        self._regions_changed()

    def _regions_changed(self):
        on = [k for k in wardrobe.REGIONS if self.jreg[k].get()]
        self.jregbtn["text"] = ("Regions: all" if len(on) == len(wardrobe.REGIONS) else
                                "Regions: none" if not on else "Regions: " + ", ".join(k.capitalize() for k in on))
        self.jsel_changed()

    def _jregions(self):
        """None = every region; a tuple of region keys otherwise; () when none is ticked."""
        if not hasattr(self, "jreg"): return None
        on = tuple(k for k in wardrobe.REGIONS if self.jreg[k].get())
        return None if len(on) == len(wardrobe.REGIONS) else on

    def sort_by(self, col):
        """Click a heading: sort by it; click again to reverse; a third time goes back to the default order."""
        s = self.jsort
        self.jsort = (col, False) if not s or s[0] != col else (col, True) if not s[1] else None
        self.fill_costumes()

    def head_menu(self, e):
        """Right-click a heading: filter the list to one value of that column."""
        if self.jtree.identify_region(e.x, e.y) != "heading": return
        col = self.jtree.identify_column(e.x)
        if col != "#0":
            dc = self.jtree["displaycolumns"]
            shown = list(self.jtree["columns"]) if dc in ("#all", ("#all",)) else list(dc)
            col = shown[int(col[1:]) - 1]
        vals = sorted({v for v in (self._jvalues(c)[col] for c in self.jcands) if v}, key=str.lower)
        m = tk.Menu(self, tearoff=False, bg=CARD2, fg=TEXT, activebackground=ACCENT_LO, activeforeground=TEXT)
        m.add_command(label=f"Sort by {self.jhead[col]}", command=lambda: self.sort_by(col))
        m.add_separator()
        m.add_radiobutton(label="Show all", command=lambda: self._colfilter(col, None))
        for v in vals[:40]:
            m.add_radiobutton(label=v, command=lambda v=v: self._colfilter(col, v))
        if self.jcolf:
            m.add_separator(); m.add_command(label="Clear every column filter", command=lambda: self._colfilter(None, None))
        m.tk_popup(e.x_root, e.y_root)

    def _colfilter(self, col, v):
        if col is None:
            self.jcolf.clear()
            self._select_all_characters()
        elif col == "character":
            if v is None:
                self._select_all_characters()
            else:
                self.jchar_selected = {v}
                self._sync_character_menu()
        elif v is None:
            self.jcolf.pop(col, None)
        else:
            self.jcolf[col] = v
        self.fill_costumes()

    def _refresh_character_filter(self, chars):
        """Keep selections across rescans and include newly discovered characters."""
        chars = tuple(chars)
        if chars != self.jchar_values:
            self.jchar_selected = update_character_selection(
                self.jchar_selected, self.jchar_values, chars)
            self.jchar_values = chars
            self.jchar_vars = {name: tk.BooleanVar(value=name in self.jchar_selected) for name in chars}
            self.jcmenu.delete(0, "end")
            self.jcmenu.add_command(label="Select all", command=self._select_all_characters)
            self.jcmenu.add_command(label="Clear selection", command=self._clear_character_selection)
            self.jcmenu.add_separator()
            for name in chars:
                self.jcmenu.add_checkbutton(label=name, variable=self.jchar_vars[name],
                                            command=lambda n=name: self._toggle_character(n))
        self._sync_character_menu()

    def _sync_character_menu(self):
        for name, var in self.jchar_vars.items():
            var.set(name in self.jchar_selected)
        if not self.jchar_values or set(self.jchar_values).issubset(self.jchar_selected):
            label = "Characters: All"
        elif not self.jchar_selected:
            label = "Characters: None"
        elif len(self.jchar_selected) == 1:
            label = "Characters: " + next(iter(self.jchar_selected))
        else:
            label = f"Characters: {len(self.jchar_selected)} selected"
        self.jcbox.configure(text=label)

    def _toggle_character(self, name):
        if name in self.jchar_selected:
            self.jchar_selected.remove(name)
        else:
            self.jchar_selected.add(name)
        self._sync_character_menu()
        self.fill_costumes()

    def _select_all_characters(self):
        self.jchar_selected = set(self.jchar_values)
        self._sync_character_menu()
        self.fill_costumes()

    def _clear_character_selection(self):
        self.jchar_selected.clear()
        self._sync_character_menu()
        self.fill_costumes()

    def _jvalues(self, c):
        """What each column shows for costume c (also used to sort and filter)."""
        fm = c.get("format")
        fshow = ("Remake" if fm == "remake" else "⚠  1.004 (update)" if fm == OLD else "✓  1.005 (updated)" if c.get("updated") else
                 "1.005" if fm == NEW else "unreadable" if fm == "?" else "no mesh")
        on = c.get("enabled", True)
        kind = ("Port" if c["kind"] == "port" else "Remake mod" if c["kind"] == "remake" else "Converted" if c.get("made") else "DressCode" if c["kind"] == "dresscode"
                else "Replacer" if c.get("character") else "Other mod")
        detail = c["detail"] or ""
        if hasattr(self, "_physics_manifest_cache"):
            record = self._physics_manifest_cache.get(wardrobe._physics_model_key(c))
            if record and os.path.normcase(record.get("utoc", "")) == os.path.normcase(c.get("utoc", "")):
                scope = "character default" if record.get("assignment_scope") == "character_default" else "costume override"
                detail = (detail + "; " if detail else "") + f"Physics model: {record.get('model', record.get('model_id', 'unknown'))} ({scope})"
            elif c.get("character") and hasattr(self, "_physics_defaults_cache"):
                try:
                    pc_id = wardrobe._character_id(c["character"])
                except wardrobe.WardrobeError:
                    pc_id = None
                saved = self._physics_defaults_cache.get(pc_id) if pc_id else None
                if saved:
                    label = saved.get("label", saved.get("model_id", "saved default")) if isinstance(saved, dict) else str(saved)
                    detail = (detail + "; " if detail else "") + f"Character default: {label} (not applied)"
        return {"#0": c["label"], "on": "Off" if not on else "⚠  Clash" if c.get("conflicts") else "On", "format": fshow,
                "status": "" if c.get("game") == "Remake" else self.JSHOW.get(c["status"], c["status"]),
                "character": c["character"] or "", "kind": kind, "detail": detail}

    def do_jscan(self):
        if self.jbusy: return
        self.jbusy = True
        self.say(self.jlog, "Scanning installed costumes", "head")
        self.jtree.delete(*self.jtree.get_children()); self.jtree.insert("", "end", iid="__wait", text="   Scanning…", tags=("dim",))
        def done(res):
            self.jbusy = False
            if res is not None:
                self.jcands = res
                old = sum(1 for c in res if c.get("format") == OLD)
                if not self._remake(): self.say(self.jlog, f"Found {len(res)} costumes.", "ok")
                if self._remake(): pass
                elif old:
                    self.say(self.jlog, f"Warning: {old} mod{'s were' if old != 1 else ' was'} made before Rebirth 1.005 and "
                             f"need{'' if old != 1 else 's'} updating. Pick Needs 1.005 update, then Update to 1.005.", "warn")
                else: self.say(self.jlog, "Every costume is in the current 1.005 format.", "dim")
                for labels, outfits in manage.conflict_groups(res):
                    self.say(self.jlog, f"Warning: {' + '.join(labels)} replace the same outfit ({', '.join(outfits)}); only one "
                                        "shows in game. Pick Conflicts, then turn one off.", "warn")
            self.fill_costumes()
            if res is not None: self.load_thumbs()
        self.jgo["state"] = "disabled"
        self.fgo["state"] = "disabled"
        scan = remakemods.candidates if self._remake() else wardrobe.retrofit_candidates
        self.job(lambda lg: scan(lg), self.jlog, [self.jrescan, self.jall, self.fall, self.jmodel, self.jdefault], self.jprog, done)

    JDESC_RM = ("Every mod in your Remake ~mods folder. Turn mods off and on without deleting them, see when two mods "
                "replace the same outfit, and install downloads: Remake mods go straight in, Rebirth costumes are "
                "ported to Remake first.")

    def game_changed(self):
        rm = self._remake()
        for w in (self.jopt, self.jopt2, self.fgo, self.jgo, self.jmodel, self.jdefault, self.jwith, self.jall, self.fall, self.jvalidate, self.jrepair): w.pack_forget()
        if not rm:
            self.jopt.pack(fill="x", pady=(0, 8), before=self.jbody)
            self.jopt2.pack(fill="x", pady=(0, 8), before=self.jbody)
            self.fgo.pack(side="left", padx=(0, 8), before=self.ongo); self.jgo.pack(side="left", before=self.ongo)
            self.jmodel.pack(side="left", padx=(8, 0), before=self.ongo)
            self.jdefault.pack(side="left", padx=(8, 0), before=self.ongo)
            self.jwith.pack(side="right", padx=(0, 12))
            self.jall.pack(side="right", padx=8); self.fall.pack(side="right")
            self.jvalidate.pack(side="left", padx=(12, 0))
            self.jrepair.pack(side="left", padx=(12, 0))
        self.ongo.pack_configure(padx=(0 if rm else 8, 0))
        self.jtree.column("#0", width=220 if rm else 320)
        self.jdesc["text"] = self.JDESC_RM if rm else self.jdesc_rb
        self.jfbox["values"] = (self.JFILTERS[4], self.JFILTERS[2], self.JFILTERS[3]) if rm else self.JFILTERS
        self.jfilter.set(self.JFILTERS[4] if rm else self.JFILTERS[0])
        self.jtree["displaycolumns"] = ("on", "character", "kind", "detail") if rm else "#all"
        self.jcands = []; self.vx_cache = {}; self.do_jscan()

    def _remake(self):
        return hasattr(self, "jgame") and self.jgame.get() == "Remake"

    def fill_costumes(self):
        if not hasattr(self, "jtree") or self.jbusy: return
        q = self.jsearch.get().strip().lower()
        if q == self.JPH.lower(): q = ""
        f = self.jfilter.get()
        order = {"ready": 0, "retrofitted": 1, "vanilla LODs": 2, "unsupported": 3, "has physics": 4, "native": 5, "no physics": 6}
        def keep(c):
            on = c.get("enabled", True)
            if c.get("game") == "Remake" and f in self.JFILTERS[:2]: return on
            if f == self.JFILTERS[1]: return on and c.get("format") == OLD
            if f == self.JFILTERS[0]: return on and (c["status"] in ("ready", "retrofitted") or c.get("format") == OLD)
            if f == self.JFILTERS[2]: return not on
            if f == self.JFILTERS[3]: return on and bool(c.get("conflicts"))
            return True
        chars = sorted({c["character"] for c in self.jcands if c.get("character")}, key=str.lower)
        self._refresh_character_filter(chars)
        # Character filtering is exclusively managed by the multi-select control;
        # discard any stale legacy single-value column filter.
        self.jcolf.pop("character", None)
        self._physics_manifest_cache = wardrobe.manifest()
        self._physics_defaults_cache = wardrobe.character_physics_defaults()
        selected_chars = set(self.jchar_selected)
        vals = {id(c): self._jvalues(c) for c in self.jcands}
        rows = [c for c in self.jcands if keep(c) and
                matches_character_filter(c.get("character"), selected_chars, chars) and
                (not q or q in c["label"].lower() or q in str(c["character"]).lower()) and
                all(vals[id(c)][k] == v for k, v in self.jcolf.items() if k != "character")]
        rows.sort(key=lambda c: (c.get("format") != OLD, order.get(c["status"], 9), c["label"].lower()))
        if self.jsort:
            col, desc = self.jsort
            rows.sort(key=lambda c: (vals[id(c)][col] == "", vals[id(c)][col].lstrip("⚠✓ ").lower()), reverse=desc)
            if desc: rows.sort(key=lambda c: vals[id(c)][col] == "")      # blanks stay at the bottom either way
        for k, t in self.jhead.items():
            mark = (" ▼" if self.jsort[1] else " ▲") if self.jsort and self.jsort[0] == k else ""
            self.jtree.heading(k, text=t + mark + (" ⧩" if k in self.jcolf else ""))
        self.jtree.delete(*self.jtree.get_children()); self.jrows = {}; self.jiid = {}
        for i, c in enumerate(rows):
            iid = f"c{i}"; self.jrows[iid] = c; self.jiid[c["utoc"]] = iid
            v = vals[id(c)]; fm = c.get("format"); on = c.get("enabled", True)
            tag = "off" if not on else "old" if fm == OLD else self.JTAG.get(c["status"], "dim")
            kw = dict(image=self.thumb_small[c["utoc"]]) if c["utoc"] in self.thumb_small else {}
            self.jtree.insert("", "end", iid=iid, text="  " + c["label"], tags=(tag,),
                              values=tuple(v[k] for k in self.JCOLS[1:]), **kw)
        active = (bool(q) or f != (self.JFILTERS[4] if self._remake() else self.JFILTERS[0]) or
                  bool(self.jcolf) or (bool(chars) and selected_chars != set(chars)))
        self.jclear_filters.configure(state="normal" if active else "disabled")
        self.jcount.configure(text=f"{len(rows)} of {len(self.jcands)} shown" if active else f"{len(rows)} costumes")
        if not rows and self.jcands:
            hint = " Select at least one character." if not selected_chars else "."
            self.jtree.insert("", "end", iid="__none", text="   Nothing matches. Try Everything" + hint, tags=("dim",))
        ready = sum(1 for c in self.jcands if c["status"] == "ready")
        old = sum(1 for c in self.jcands if c.get("format") == OLD)
        off = sum(1 for c in self.jcands if c.get("enabled") is False)
        clash = sum(1 for c in self.jcands if c.get("conflicts"))
        self.jcount["text"] = ((f"{old} need update  ·  " if old else "") + (f"{ready} ready  ·  " if not self._remake() else "") +
                               (f"{clash} clash  ·  " if clash else "") + (f"{off} off  ·  " if off else "") +
                               f"{len(self.jcands)} scanned") if self.jcands else ""
        self.jsel_changed()

    def _joverwrite(self):
        return next((mode for mode, label in wardrobe.OVERWRITE_MODES.items()
                     if label == self.joverwrite.get()), "missing")

    def _overwrite_changed(self):
        if not hasattr(self, "jskipbtn"): return
        replacing = self._joverwrite() != "missing"
        self.jskipbtn.configure(state="disabled" if replacing else "normal")
        self.jall.configure(text="Select all eligible" if replacing else "Select all ready")
        self.jsel_changed()

    def _jtodo(self, sel):
        """Selected costumes eligible for the current add/overwrite policy."""
        mode = self._joverwrite()
        return [c for c in sel if c["status"] == "ready" or
                (mode != "missing" and c["status"] in ("retrofitted", "has physics")) or
                (mode == "missing" and c["status"] == "retrofitted" and not self.jskip.get())]

    def _jsel(self):
        return [self.jrows[s] for s in self.jtree.selection() if s in self.jrows]

    def _jpreset(self):
        p = self.jpreset.get()
        return None if p == self.JNOPRESET else p

    def jselect_ready(self):
        """Bulk pick: Tifa, Aerith and Yuffie costumes only. Other characters' costumes can still be picked by hand."""
        ids = [iid for iid, c in self.jrows.items() if self._jtodo([c]) and wardrobe.physics_default(c.get("character"))]
        if not ids and any(self._jtodo([c]) for c in self.jrows.values()):
            self.say(self.jlog, "Select all ready picks Tifa, Aerith and Yuffie costumes only. Pick other characters' costumes by hand.", "dim")
        self.jtree.selection_set(ids)
        if ids: self.jtree.see(ids[0])
        self.jsel_changed()

    def jselect_shown(self):
        """Every row the filters show (for a preset, or to turn several mods off at once)."""
        ids = list(self.jrows)
        self.jtree.selection_set(ids)
        if ids: self.jtree.see(ids[0])
        self.jsel_changed()

    def fselect_old(self):
        ids = [iid for iid, c in self.jrows.items() if c.get("format") == OLD]
        if not ids and any(c.get("format") == OLD for c in self.jcands):
            self.jfilter.set(self.JFILTERS[1]); ids = [iid for iid, c in self.jrows.items() if c.get("format") == OLD]
        self.jtree.selection_set(ids)
        if ids: self.jtree.see(ids[0])
        else: self.say(self.jlog, "Nothing needs updating: every costume is already 1.005.", "dim")
        self.jsel_changed()

    def load_thumbs(self):
        """Make the DressCode preview pictures on a worker thread (cached after the first time)."""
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
            self.pvimg.config(image="", text="No picture"); self.pvname["text"] = ""; self.pvinfo["text"] = ""; self.pvwarn["text"] = ""; return
        t = self.thumb_path.get(c["utoc"])
        img = None
        if t:
            img = self.thumb_big.get(c["utoc"])
            if img is None:
                try: img = self.thumb_big[c["utoc"]] = tk.PhotoImage(file=t[0])
                except tk.TclError: img = None
        self.pvimg.config(image=img or "", text="" if img else ("No picture" if c["kind"] == "dresscode" else "This kind of mod\nhas no picture"))
        self.pvname["text"] = c["label"]
        on = c.get("enabled", True)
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
                {"dresscode": "DressCode costume", "port": "Remake mod ported from Rebirth", "remake": "Remake mod"}.get(c["kind"], "Replaces an outfit"),
                "Turned on" if on else "Turned off (files kept in WardrobeVII_Disabled)"]
        if vx: bits.append(f"Vortex: {vx['name']}" + (f" {vx['version']}" if vx.get("version") else ""))
        bits.append("…" + os.sep + os.sep.join(os.path.normpath(c["path"]).split(os.sep)[-3:]))
        self.pvinfo["text"] = "\n".join(bits)
        self.pvwarn["text"] = ("Clashes with " + ", ".join(c["conflicts"]) + ". Only one of them shows in game.") if c.get("conflicts") else ""

    def jsel_changed(self):
        if not hasattr(self, "jgo"): return
        sel = self._jsel(); ok = self._jtodo(sel)
        self.preview(sel[0] if sel else None)
        offs = [c for c in sel if c.get("enabled") is False]
        if not self.jbusy:
            action_state = "normal" if sel and not self._remake() else "disabled"
            self.jvalidate["state"] = self.jrepair["state"] = action_state
        if self._remake():
            if not self.jbusy:
                self.ongo["state"] = "normal" if sel and (len(offs) in (0, len(sel))) else "disabled"
                self.ongo["text"] = "Turn on" if sel and len(offs) == len(sel) else "Turn off"
            self.jgo["state"] = self.fgo["state"] = self.jpgo["state"] = "disabled"
            self.jmodel["state"] = self.jdefault["state"] = "disabled"
            self.jsel["text"] = ("Pick mods to turn off or on. Add downloaded mod installs a Remake mod, or ports a Rebirth costume."
                                 if not sel else f"{len(sel)} selected"); return
        if not self.jbusy:
            self.ongo["state"] = "normal" if sel and (len(offs) in (0, len(sel))) else "disabled"
            self.ongo["text"] = "Turn on" if sel and len(offs) == len(sel) else "Turn off"
        if offs:
            self.jgo["state"] = self.fgo["state"] = self.jpgo["state"] = "disabled"
            self.jmodel["state"] = self.jdefault["state"] = "disabled"
            self.jsel["text"] = ("Turned off. Turn it on to patch it." if len(offs) == len(sel) else
                                 "Pick only turned-on or only turned-off costumes."); return
        old = [c for c in sel if c.get("format") == OLD]
        withp = [c for c in sel if c.get("models") and c.get("character")]
        if not self.jbusy:
            self.jgo["state"] = "normal" if ok and self._jregions() != () else "disabled"
            self.jmodel["state"] = "normal" if sel and not old else "disabled"
            chars = {c.get("character") for c in sel if c.get("character")}
            one_character = len(chars) == 1 and all(c.get("character") for c in sel)
            self.jdefault["state"] = "normal" if one_character and not old else "disabled"
            self.fgo["state"] = "normal" if old else "disabled"
            self.jpgo["state"] = "normal" if withp and self._jpreset() else "disabled"
        if old and not ok:
            self.jsel["text"] = f"{len(old)} made before 1.005: Update to 1.005 fixes {'them' if len(old) != 1 else 'it'}."; return
        if ok and self._jregions() == (): self.jsel["text"] = "Tick at least one region under Regions."; return
        if not sel: self.jsel["text"] = "Pick costumes (Ctrl or Shift for several), or use the Select all buttons."
        elif not ok:
            done = [c for c in sel if c["status"] == "retrofitted"]
            has_physics = [c for c in sel if c["status"] == "has physics"]
            self.jsel["text"] = ("Already has physics. Choose an overwrite mode to replace its body chains."
                                 if has_physics else
                                 "Already has physics. Untick “Skip costumes that already have physics” to rebuild it."
                                 if done else sel[0]["detail"] or "This one can't take physics.")
        else:
            redo = sum(1 for c in ok if c["status"] == "retrofitted")
            self.jsel["text"] = f"{len(ok)} selected" + (f", {redo} will be rebuilt from the original" if redo else "") + \
                                ("" if len(ok) == len(sel) else f"; {len(sel) - len(ok)} skipped") + \
                                (f"; {len(old)} will be updated to 1.005 first" if old else "")

    def do_toggle(self):
        if self.jbusy: return
        sel = self._jsel()
        if not sel: return
        on = all(c.get("enabled") is False for c in sel)
        if not on and not messagebox.askyesno(APP, f"Turn off {len(sel)} costume{'s' if len(sel) != 1 else ''}?\n\n"
                                                    f"Nothing is deleted: the files move to {remakemods.disabled_dir() if self._remake() else manage.DISABLED}, which the game "
                                                    "never reads, and Turn on puts them back. Close the game first."): return
        self.jbusy = True
        def run(lg):
            n = 0
            for c in sel:
                try: (remakemods.set_enabled if c.get("game") == "Remake" else manage.set_enabled)(c, on, lg); n += 1
                except wardrobe.WardrobeError as e: lg(f"Error: {c['label']}: {e}")
            return n
        def finished(n):
            self.jbusy = False
            if n: self.say(self.jlog, f"Done. Turned {'on' if on else 'off'} {n}. Restart the game for it to show.", "ok")
            self.fill_installed(); self.do_jscan()
        self.say(self.jlog, "Turning costumes " + ("on" if on else "off"), "head")
        self.job(run, self.jlog, [self.ongo, self.jgo, self.jmodel, self.jrescan, self.jall, self.fall], self.jprog, finished)

    def do_add(self, src=None, pick=None):
        if self.jbusy: return
        if not src:
            src = filedialog.askopenfilename(title="Downloaded costume mod", initialdir=os.path.expanduser("~\\Downloads"),
                                             filetypes=[("Mod download", "*.zip *.rar *.7z *.utoc *.pak"), ("All files", "*.*")])
            if not src: return
            src = os.path.normpath(src)
        jig, preset, rm, regions = self.addphys.get(), self._jpreset(), self._remake(), self._jregions()
        if regions == (): jig = False
        self.jbusy = True
        def run(lg):
            try:
                if rm: return remakemods.add_mod(src, pick, None, lg)
                return manage.add_mod(src, jig, preset, pick, None, lg, regions=regions)
            except manage.Options as e: return ("pick", e.options)
        def finished(r):
            self.jbusy = False
            if isinstance(r, tuple) and r and r[0] == "pick":
                ch = self.choose(f"{os.path.basename(src)} holds several versions. Which one?", r[1])
                if ch: self.do_add(src, ch)
                return
            if r: self.say(self.jlog, "Done. Restart the game; " + ("the mod shows on the outfit it replaces." if rm else
                                      "DressCode costumes are picked in DressCode, replacers show on the outfit they replace."), "ok")
            self.fill_installed(); self.do_jscan()
        self.say(self.jlog, f"Adding {src}", "head")
        self.job(run, self.jlog, [self.addgo, self.ongo, self.jgo, self.jmodel, self.jrescan, self.jall, self.fall], self.jprog, finished)

    def choose(self, question, options):
        """A small modal list; returns the picked option or None."""
        w = tk.Toplevel(self, bg=CARD); w.title(APP); w.transient(self); w.grab_set(); w.geometry("620x380")
        tk.Label(w, text=question, bg=CARD, fg=TEXT, font=self.f_label, wraplength=580, justify="left").pack(anchor="w", padx=16, pady=(14, 8))
        lb = tk.Listbox(w, bg=CARD2, fg=TEXT, selectbackground=ACCENT_LO, relief="flat", highlightthickness=0, font=self.f_body)
        for o in options: lb.insert("end", o)
        lb.pack(fill="both", expand=True, padx=16); lb.selection_set(0)
        got = {}
        def ok(e=None):
            s = lb.curselection()
            if s: got["v"] = options[s[0]]
            w.destroy()
        lb.bind("<Double-1>", ok)
        b = tk.Frame(w, bg=CARD); b.pack(fill="x", padx=16, pady=12)
        ttk.Button(b, text="Install this one", style="Accent.TButton", command=ok).pack(side="left")
        ttk.Button(b, text="Cancel", style="Ghost.TButton", command=w.destroy).pack(side="left", padx=8)
        self.wait_window(w)
        return got.get("v")

    def do_physics_default(self):
        if self.jbusy or self._remake(): return
        sel = self._jsel()
        chars = {c.get("character") for c in sel if c.get("character")}
        if len(chars) != 1 or any(not c.get("character") for c in sel):
            messagebox.showinfo(APP, "Select costumes belonging to one character.")
            return
        character = next(iter(chars))
        self.jbusy = True

        def scanned(models):
            self.jbusy = False
            available = [m for m in models if m.get("targets") and not m.get("enabled")
                         and physics.model_available_for_costume(
                             m, {"character": character, "characters": [character]}
                         )]
            if not available:
                messagebox.showwarning(APP, f"No available compatible physics models were found for {character}.")
                self.jsel_changed()
                return
            choices = [f"{m['label']} — {len(m['targets'])} target(s)" for m in available]
            selected = self.choose(f"Choose the default physics model for {character}:", choices)
            if selected is None:
                self.jsel_changed()
                return
            model = available[choices.index(selected)]
            if not messagebox.askyesno(
                    APP, f"Set {model['label']} as {character}'s default and apply it to current costumes?\n\n"
                         "Explicit per-costume overrides will be preserved. The preference is saved for future "
                         "costumes; run physics-apply-defaults after installing additional costumes."):
                self.jsel_changed()
                return
            self.jbusy = True

            def run(lg):
                return wardrobe.set_character_physics_default(character, model["id"], log=lg)

            def finished(result):
                self.jbusy = False
                if result:
                    done, failed, skipped = result
                    self.say(self.jlog, f"{character} default saved: {len(done)} applied, "
                              f"{len(skipped)} overrides preserved, {len(failed)} failed.",
                              "ok" if not failed else "warn")
                self.fill_costumes()
                self.fill_installed()

            self.job(run, self.jlog, [self.jdefault, self.jmodel, self.jrescan], self.jprog, finished)

        import physics
        self.job(lambda lg: physics.model_candidates(wardrobe.GAME, log=lg), self.jlog,
                 [self.jdefault, self.jmodel, self.jrescan], self.jprog, scanned)

    def do_physics_model(self):
        if self.jbusy or self._remake(): return
        sel = self._jsel()
        if not sel: return
        if any(c.get("enabled") is False for c in sel):
            self.say(self.jlog, "Turn selected costumes on before assigning a physics model.", "warn")
            return
        if any(c.get("format") == OLD for c in sel):
            self.say(self.jlog, "Update selected 1.004 costumes to 1.005 before assigning a physics model.", "warn")
            return
        self.jbusy = True

        def scanned(models):
            self.jbusy = False
            available = [m for m in models if m.get("targets")
                         and all(physics.model_available_for_costume(m, costume) for costume in sel)]
            if not available:
                messagebox.showwarning(
                    APP, "No physics models cover every selected costume. Select fewer costumes or use a model "
                    "with compatible targets.",
                )
                self.jsel_changed()
                return
            choices = [
                "Original — restore the original physics model",
                "Inherit — use the saved character default",
            ]
            choices.extend(f"{m['label']} — {'on globally' if m['enabled'] else 'off'}; "
                           f"{', '.join(m['characters']) or 'player rigs'}: {len(m['targets'])} target(s)"
                           for m in available)
            selected = self.choose("Choose a physics model for the selected costumes:", choices)
            if selected is None:
                self.jsel_changed()
                return
            index = choices.index(selected)
            model_name = "default" if index == 0 else "inherit" if index == 1 else available[index - 2]["id"]
            if index >= 2 and available[index - 2]["enabled"]:
                messagebox.showwarning(
                    APP, f"{available[index - 2]['label']} is enabled globally. Turn it off in Physics models "
                    "or Vortex first, then select it here.",
                )
                self.jsel_changed()
                return
            if model_name != "default" and not messagebox.askyesno(
                    APP, f"Apply this physics selection to {len(sel)} selected costume{'s' if len(sel) != 1 else ''}?\n\n"
                         f"Each costume's original .utoc and .ucas are backed up to {wardrobe.BACKUPS}. "
                         "Inherit resets the override to the saved character default. "
                         "Model assignments use isolated copies; character compatibility is checked and cross-character "
                         "substitutions are refused. Unknown or unsupported targets are left unchanged."):
                self.jsel_changed()
                return
            self.jbusy = True

            def run(lg):
                done, failed = [], []
                for c in sel:
                    selected_label = ("original model" if index == 0 else "character default" if index == 1
                                      else available[index - 2]["label"])
                    lg(f"{c['label']}: assigning {selected_label}")
                    try:
                        wardrobe.apply_physics_model(model_name, c, log=lambda s: lg("  " + s),
                                                     cands=self.jcands, models=available)
                        done.append(c)
                    except wardrobe.WardrobeError as exc:
                        lg(f"  Error: {exc}")
                        failed.append(c)
                return done, failed

            def finished(result):
                self.jbusy = False
                if result:
                    done, failed = result
                    if done:
                        self.say(self.jlog, f"Done. Updated {len(done)} costume{'s' if len(done) != 1 else ''}; "
                                      f"{len(failed)} failed. Restart the game.", "ok" if not failed else "warn")
                self.fill_costumes(); self.fill_installed()

            self.job(run, self.jlog, [self.jmodel, self.jrescan, self.jall, self.fall], self.jprog, finished)

        import physics
        self.job(lambda lg: physics.model_candidates(wardrobe.GAME, log=lg), self.jlog,
                 [self.jmodel, self.jrescan, self.jall, self.fall], self.jprog, scanned)

    def do_physics(self):
        if self.jbusy: return
        todo = self._jtodo(self._jsel())
        if not todo: return
        preset, overwrite, regions = self._jpreset(), self._joverwrite(), self._jregions()
        if overwrite == "body" and regions is not None:
            regions = tuple(k for k in regions if k != "chest")
        if regions == ():
            self.say(self.jlog, "The selected overwrite mode has no regions selected.", "warn")
            return
        action = "Add missing body physics" if overwrite == "missing" else "Replace body physics using " + wardrobe.OVERWRITE_MODES[overwrite]
        if len(todo) > 1 or overwrite != "missing":
            detail = (f"{action} for {len(todo)} costume{'s' if len(todo) != 1 else ''}?\n\n"
                      f"Each one is patched in place. Its original files are backed up to {wardrobe.BACKUPS} first.")
            if overwrite != "missing":
                detail += ("\n\nThis updates rig chains and skin weights. It does not rewrite native collision bodies "
                           "or cooked damping settings.")
            if not messagebox.askyesno(APP, detail): return
        redo = not self.jskip.get() or overwrite != "missing"
        self.jbusy = True
        def run(lg):
            done = []
            for k, c in enumerate(todo, 1):
                lg(f"[{k}/{len(todo)}] {c['label']}")
                try:
                    wardrobe.retrofit(c, log=lambda s: lg("  " + s), cands=self.jcands, redo=redo, preset=preset,
                                      regions=regions, overwrite=overwrite)
                    done.append(c)
                except wardrobe.WardrobeError as e: lg(f"  Error: {e}")
            return done
        def finished(done):
            self.jbusy = False
            if done:
                verb = "Added body physics to" if overwrite == "missing" else "Updated body chains on"
                self.say(self.jlog, f"Done. {verb} {len(done)} of {len(todo)} costume{'s' if len(todo) != 1 else ''}. "
                              "Restart the game. If Vortex says files changed, keep the changes.", "ok")
            self.fill_costumes(); self.fill_installed()
        self.say(self.jlog, action, "head")
        self.jgo["state"] = "normal"; self.job(run, self.jlog, [self.jgo, self.jmodel, self.jrescan, self.jall, self.fall], self.jprog, finished)

    def do_update(self):
        if self.jbusy: return
        todo = [c for c in self._jsel() if c.get("format") == OLD]
        if not todo: return
        if not messagebox.askyesno(APP, f"Update {len(todo)} costume{'s' if len(todo) != 1 else ''} to the Rebirth 1.005 format?\n\n"
                                        f"Each one is converted in place. Its original files are backed up to {wardrobe.BACKUPS} "
                                        "first; Installed → Uninstall puts them back. Close the game first."): return
        self.jbusy = True
        def run(lg):
            done = []
            for k, c in enumerate(todo, 1):
                lg(f"[{k}/{len(todo)}] {c['label']}")
                try: wardrobe.update_format(c, log=lambda s: lg("  " + s), cands=self.jcands); done.append(c)
                except wardrobe.WardrobeError as e: lg(f"  Error: {e}")
            return done
        def finished(done):
            self.jbusy = False
            if done: self.say(self.jlog, f"Done. Updated {len(done)} of {len(todo)}. Restart the game. If Vortex says files "
                              "changed, keep the changes.", "ok")
            self.fill_costumes(); self.fill_installed()
        self.say(self.jlog, "Updating to the 1.005 format", "head")
        self.fgo["state"] = "normal"; self.job(run, self.jlog, [self.fgo, self.jgo, self.jmodel, self.jrescan, self.jall, self.fall], self.jprog, finished)

    def do_validate(self):
        if self.jbusy or self._remake(): return
        selected = self._jsel()
        if not selected: return
        self.jbusy = True
        self.say(self.jlog, "Validating selected Rebirth costumes", "head")
        def run(lg):
            return wardrobe.validate(selected, log=lg)
        def finished(result):
            self.jbusy = False
            if result:
                risks = len(result["likely_crash"])
                unreadable = len(result["unreadable"])
                if risks or unreadable:
                    self.say(self.jlog, f"Validation found {risks} likely crash risk(s) and {unreadable} unreadable costume(s). See the log.", "warn")
                else:
                    self.say(self.jlog, "Validation found no known Rebirth 1.005 format crash risks in the selected costumes. This is not a guarantee of runtime stability.", "ok")
            self.jsel_changed()
        self.job(run, self.jlog, [self.jvalidate, self.jrepair, self.jgo, self.jmodel, self.fgo, self.jrescan, self.jall, self.fall], self.jprog, finished)

    def do_repair_validate(self):
        """Repair selected outdated Rebirth costumes and verify the resulting format."""
        if self.jbusy or self._remake(): return
        selected = self._jsel()
        if not selected: return
        if not messagebox.askyesno(APP,
            f"Repair and validate {len(selected)} selected Rebirth costume{'s' if len(selected) != 1 else ''}?\n\n"
            "This converts selected enabled costumes detected in the old 1.004 format to 1.005. Originals are backed up, "
            "and staged files are checked before replacement. Unreadable files cannot be repaired automatically.\n\n"
            "Close Final Fantasy VII Rebirth and let Vortex finish deploying first. This checks asset structure; it cannot guarantee a successful game launch or compatibility with unrelated mods."):
            return
        self.jbusy = True
        self.say(self.jlog, "Repairing and validating selected Rebirth costumes", "head")
        def run(lg):
            return wardrobe.repair_and_validate(selected, log=lg)
        def finished(result):
            self.jbusy = False
            if result:
                remaining = len(result["validation"]["likely_crash"])
                unreadable = len(result["validation"]["unreadable"])
                nf = len(result["failed"])
                if nf or remaining or unreadable or result["disabled"] or result["missing"]:
                    self.say(self.jlog, f"Completed with warnings: {len(result['updated'])} repaired, {nf} repair failure(s), "
                                        f"{remaining} likely crash risk(s) remain, and {unreadable} unreadable costume(s). See the log.", "warn")
                else:
                    self.say(self.jlog, f"Repair and validation complete: {len(result['updated'])} updated; no known 1.005 format crash risks remain in the selected costumes. A live game launch is still required to confirm runtime stability.", "ok")
            self.do_jscan()
            self.fill_installed()
        self.job(run, self.jlog, [self.jvalidate, self.jrepair, self.jgo, self.jmodel, self.fgo, self.jrescan, self.jall, self.fall], self.jprog, finished)

    def do_jpreset(self):
        if self.jbusy: return
        preset = self._jpreset()
        todo = [c for c in self._jsel() if c.get("models") and c.get("character") and c.get("enabled", True)]
        if not (preset and todo): return
        if len(todo) > 1 and not messagebox.askyesno(APP, f"Set BodySliders preset {preset} on {len(todo)} costumes?\n\n"
                                                        "Costumes whose character has no version of it are skipped."): return
        self.jbusy = True
        def run(lg):
            n = 0
            for c in todo:
                lg(c["label"])
                try: wardrobe.apply_preset(c, preset, log=lambda s: lg("  " + s)); n += 1
                except wardrobe.WardrobeError as e: lg(f"  {e}")
            return n
        def finished(n):
            self.jbusy = False
            if n: self.say(self.jlog, f"Preset set for {n} costume{'s' if n != 1 else ''}. It loads the next time the outfit appears.", "ok")
            self.jsel_changed()
        self.say(self.jlog, f"Setting BodySliders preset {preset}", "head")
        self.jpgo["state"] = "normal"; self.job(run, self.jlog, [self.jpgo, self.jgo, self.jmodel, self.jrescan, self.jall], self.jprog, finished)

    # ------------------------------------------------------------ installed
    def page_installed(self):
        c = self.page("installed", "Installed",
                      "Everything Wardrobe VII installed or patched across both games. Uninstall backs up installed files; patched costumes are restored to their originals.")
        filters = tk.Frame(c, bg=BG); filters.pack(fill="x", pady=(0, 10))
        self.isearch = tk.StringVar()
        self.igame = tk.StringVar(value="All games")
        self.istate = tk.StringVar(value="Any install state")
        self.iactivity = tk.StringVar(value=ANY_ACTIVITY)
        selectors = tk.Frame(filters, bg=BG); selectors.pack(fill="x")
        ttk.Combobox(selectors, textvariable=self.igame, values=("All games", "Rebirth", "Remake"),
                     state="readonly", width=12).pack(side="left", padx=(0, 8))
        ttk.Combobox(selectors, textvariable=self.istate, values=("Any install state", "On", "Off"),
                     state="readonly", width=17).pack(side="left", padx=(0, 8))
        ttk.Combobox(selectors, textvariable=self.iactivity, values=ACTIVITY_FILTERS,
                     state="readonly", width=21).pack(side="left")
        search_row = tk.Frame(filters, bg=BG); search_row.pack(fill="x", pady=(8, 0))
        isearch_entry = ttk.Entry(search_row, textvariable=self.isearch)
        isearch_entry.pack(side="left", fill="x", expand=True, padx=(0, 4))
        self._placeholder(isearch_entry, self.isearch, "Search installed costumes")
        self._installed_filter_after = None
        self.isearch.trace_add("write", lambda *a: self.schedule_installed_filter())
        self.igame.trace_add("write", lambda *a: self.filter_installed())
        self.istate.trace_add("write", lambda *a: self.filter_installed())
        self.iactivity.trace_add("write", lambda *a: self.filter_installed())
        self.icount = tk.Label(search_row, text="", bg=BG, fg=MUTED, font=self.f_small)
        self.icount.pack(side="right", padx=(8, 0))
        self.iclear = ttk.Button(search_row, text="Clear filters", style="Small.Ghost.TButton",
                                 command=self.clear_installed_filters, state="disabled")
        self.iclear.pack(side="right", padx=(4, 0))

        backup = tk.Frame(c, bg=CARD, padx=14, pady=10); backup.pack(fill="x", pady=(0, 10))
        backup_info = tk.Frame(backup, bg=CARD); backup_info.pack(side="left", fill="x", expand=True)
        ttk.Label(backup_info, text="Backup storage", font=self.f_card).pack(anchor="w")
        self.backup_size_label = ttk.Label(backup_info, text="Calculating…", style="Muted.TLabel")
        self.backup_size_label.pack(anchor="w", pady=(2, 0))
        self.backup_path_label = ttk.Label(backup_info, text=wardrobe.BACKUPS, style="Muted.TLabel", wraplength=520)
        backup_info.bind("<Configure>", lambda event: self.backup_path_label.configure(wraplength=max(240, event.width - 8)))
        self.backup_path_label.pack(anchor="w", pady=(2, 0))
        ttk.Button(backup, text="Open folder", style="Small.Ghost.TButton",
                   command=lambda: self.open_dir(wardrobe.BACKUPS)).pack(side="right", padx=(8, 0))
        self.backup_refresh = ttk.Button(backup, text="Refresh size", style="Small.Ghost.TButton",
                                         command=self.refresh_backup_size)
        self.backup_refresh.pack(side="right")

        body = self.card(c, fill="both", expand=True)
        cols = ("state", "game", "character", "activity", "physics", "installed")
        self.tree = ttk.Treeview(body, columns=cols, show="tree headings", selectmode="extended", height=6)
        self.tree.heading("#0", text="Costume", anchor="w"); self.tree.column("#0", width=250, stretch=False)
        self.tree.tag_configure("off", foreground=FAINT)
        for col, w in zip(cols, (70, 90, 90, 200, 70, 130)):
            self.tree.heading(col, text=col.capitalize(), anchor="w")
            self.tree.column(col, width=w, anchor="w", stretch=False)
        sb = ttk.Scrollbar(body, command=self.tree.yview, style="Vertical.TScrollbar"); self.tree["yscrollcommand"] = sb.set
        xsb = ttk.Scrollbar(body, orient="horizontal", command=self.tree.xview, style="Horizontal.TScrollbar")
        self.tree["xscrollcommand"] = xsb.set
        sb.pack(side="right", fill="y"); xsb.pack(side="bottom", fill="x"); self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.inst_path())
        self.tree.bind("<Button-3>", self.installed_context_menu)
        self.ipath = ttk.Label(c, text="", foreground=MUTED, background=BG, font=self.f_small); self.ipath.pack(anchor="w", pady=(0, 10))
        bar = tk.Frame(c, bg=BG); bar.pack(fill="x")
        primary_actions = tk.Frame(bar, bg=BG); primary_actions.pack(fill="x")
        secondary_actions = tk.Frame(bar, bg=BG); secondary_actions.pack(fill="x", pady=(6, 0))
        self.restore = tk.BooleanVar(value=False)
        ttk.Button(primary_actions, text="Add downloaded mod…", style="Accent.TButton",
                   command=self.add_from_installed).pack(side="left", padx=(0, 8))
        self.ugo = ttk.Button(primary_actions, text="Uninstall", style="Danger.TButton", command=self.do_uninstall); self.ugo.pack(side="left")
        ttk.Checkbutton(primary_actions, text="Put back what it replaced", variable=self.restore, style="Bg.TCheckbutton").pack(side="left", padx=14)
        ttk.Button(secondary_actions, text="Open folder", style="Ghost.TButton", command=self.inst_open).pack(side="left")
        self.igo = ttk.Button(secondary_actions, text="Turn off / on", style="Ghost.TButton", command=self.inst_toggle); self.igo.pack(side="left", padx=8)
        ttk.Button(secondary_actions, text="Refresh list", style="Ghost.TButton", command=self.fill_installed).pack(side="right")
        self.fill_installed()

    def fill_installed(self):
        self.recs = wardrobe.installed()
        self.installed_items = []
        for n, rec in sorted(self.recs.items()):
            mk = wardrobe._marker(rec["path"])
            game = mk.get("game") or rec.get("game") or "Rebirth"
            off = manage._under(rec.get("utoc") or rec["path"], manage.DISABLED)
            label = (rec.get("costume") or n.replace(" (1.005 update)", "")) if rec.get("kind") == "format" else (rec.get("label") or n)
            character = mk.get("character") or rec.get("character") or ""
            self.installed_items.append((n, rec, mk, game, off, label, character))
        self.filter_installed()
        self.refresh_backup_size()

    def schedule_installed_filter(self):
        pending = getattr(self, "_installed_filter_after", None)
        if pending:
            self.after_cancel(pending)
        self._installed_filter_after = self.after(140, self._apply_installed_filter)

    def _apply_installed_filter(self):
        self._installed_filter_after = None
        self.filter_installed()

    def clear_installed_filters(self):
        pending = getattr(self, "_installed_filter_after", None)
        if pending:
            self.after_cancel(pending)
            self._installed_filter_after = None
        self.isearch.set("")
        self.igame.set("All games")
        self.istate.set("Any install state")
        self.iactivity.set(ANY_ACTIVITY)
        self.filter_installed()

    def filter_installed(self):
        if not hasattr(self, "tree"):
            return
        q = self.isearch.get().strip().casefold()
        if q == "search installed costumes":
            q = ""
        self.tree.delete(*self.tree.get_children())
        count = 0
        for n, rec, mk, game, off, label, character in getattr(self, "installed_items", []):
            state = "Off" if off else "On"
            activities = installed_activities(rec, mk)
            searchable = " ".join((label, n, game, character, *activities)).casefold()
            if self.igame.get() != "All games" and game != self.igame.get():
                continue
            if self.istate.get() != "Any install state" and state != self.istate.get():
                continue
            if self.iactivity.get() != ANY_ACTIVITY and self.iactivity.get() not in activities:
                continue
            if q and q not in searchable:
                continue
            fmt = rec.get("kind") == "format"
            self.tree.insert("", "end", iid=n, text="   " + label, tags=("off",) if off else (), values=(
                state, game, character, ", ".join(activities),
                "" if fmt else "✓" if mk.get("body_physics") or rec.get("body_physics") else "", rec.get("time") or mk.get("time") or ""))
            count += 1
        if not self.recs:
            self.tree.insert("", "end", iid="__none", text="   Nothing installed yet")
        elif not count:
            self.tree.insert("", "end", iid="__none", text="   No installed costumes match these filters")
        filters_active = (bool(q) or self.igame.get() != "All games" or
                          self.istate.get() != "Any install state" or self.iactivity.get() != ANY_ACTIVITY)
        self.icount.configure(text=f"{count} of {len(self.recs)} shown" if filters_active else f"{count} installed")
        self.iclear.configure(state="normal" if filters_active else "disabled")
        self.ipath["text"] = ""

    def installed_context_menu(self, event):
        region = self.tree.identify_region(event.x, event.y)
        if region not in ("heading", "cell", "tree"):
            return
        if region != "heading":
            item = self.tree.identify_row(event.y)
            if item not in self.recs:
                return
            if item not in self.tree.selection():
                self.tree.selection_set(item)
            self.tree.focus(item)
        else:
            return

        menu = tk.Menu(self, tearoff=False, bg=CARD2, fg=TEXT,
                       activebackground=ACCENT_LO, activeforeground=TEXT)
        activity_menu = tk.Menu(menu, tearoff=False, bg=CARD2, fg=TEXT,
                                activebackground=ACCENT_LO, activeforeground=TEXT)
        for activity in ACTIVITY_FILTERS:
            activity_menu.add_radiobutton(label=activity, variable=self.iactivity, value=activity)
        menu.add_cascade(label="Filter by activity", menu=activity_menu)
        if region == "heading":
            menu.add_separator()
            menu.add_command(label="Clear filters", command=self.clear_installed_filters)
        else:
            menu.add_separator()
            menu.add_command(label="Open folder", command=self.inst_open)
            menu.add_command(label="Turn off / on", command=self.inst_toggle)
            menu.add_command(label="Uninstall", command=self.do_uninstall)
        menu.tk_popup(event.x_root, event.y_root)

    def format_size(self, size):
        value = float(size)
        for unit in ("B", "KB", "MB", "GB", "TB"):
            if value < 1024 or unit == "TB":
                return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
            value /= 1024

    def refresh_backup_size(self):
        self._backup_size_request = getattr(self, "_backup_size_request", 0) + 1
        request = self._backup_size_request
        self.backup_size_label.configure(text="Calculating…", foreground=MUTED)
        def show(result):
            if request != self._backup_size_request:
                return
            if isinstance(result, Exception):
                self.backup_size_label.configure(text=f"Could not read backup folder size: {result}", foreground=ERR)
                return
            self.backup_size_label.configure(text=f"Total size: {self.format_size(result)}", foreground=ACCENT_HI)
        self.bg(lambda: wardrobe.backup_folder_size(), show)

    def add_from_installed(self):
        self.show("costumes")
        self.after_idle(self.do_add)

    def inst_path(self):
        sel = [s for s in self.tree.selection() if s in getattr(self, "recs", {})]
        self.ipath["text"] = self.recs[sel[0]]["path"] if sel else ""

    def inst_open(self):
        sel = [s for s in self.tree.selection() if s in getattr(self, "recs", {})]
        if sel: self.open_dir(self.recs[sel[0]]["path"])

    def inst_toggle(self):
        sel = [s for s in self.tree.selection() if s in getattr(self, "recs", {})]
        if not sel: return
        bad = [n for n in sel if self.recs[n].get("inplace") or (self.recs[n].get("game") or "Rebirth") != "Rebirth"]
        if bad:
            messagebox.showinfo(APP, "Patched costumes (physics or 1.005 update) are turned off on the Costumes page, and "
                                     "Remake installs aren't managed here:\n\n" + "\n".join(bad)); return
        paths = [self.recs[n]["path"] for n in sel]
        def work():
            errs = []
            for p in paths:
                try: manage.set_enabled(p, manage._under(p, manage.DISABLED), log=lambda s: None)
                except Exception as e: errs.append(str(e))
            return errs
        def done(errs):
            if isinstance(errs, Exception): errs = [str(errs)]
            if errs: messagebox.showerror(APP, "\n".join(errs))
            self.fill_installed()
            if self.jcands and not self.jbusy: self.do_jscan()
        self.bg(work, done)

    def do_uninstall(self):
        sel = [s for s in self.tree.selection() if s in getattr(self, "recs", {})]
        if not sel: return
        if not messagebox.askyesno(APP, "Uninstall " + ", ".join(sel) + "?\n\nA copy goes to " + wardrobe.BACKUPS + " first. "
                                   "Costumes you patched (physics or 1.005 update) get their original files back."): return
        keep = self.restore.get()
        def work():
            errs = []
            for n in sel:
                try: wardrobe.uninstall(n, keep, log=lambda s: None)
                except Exception as e: errs.append(f"{n}: {e}")
            return errs
        def done(errs):
            if isinstance(errs, Exception): errs = [str(errs)]
            if errs: messagebox.showerror(APP, "\n".join(errs))
            self.fill_installed(); self.ipath["text"] = ""
            if getattr(self, "jscanned", False) and not self.jbusy: self.do_jscan()
        self.ipath["text"] = "Uninstalling…"; self.bg(work, done)

    # ------------------------------------------------------------ physics models
    def page_physics_models(self):
        c = self.page(
            "physics_models", "Physics models",
            "Manage bundled and imported models alongside global physics sources. The bundled Heavy Bust models use "
            "Rebirth's shared Tifa breast-physics asset, so they can be assigned to costumes for any character.",
        )
        self.card(
            c, "On-demand costume assignments",
            "Choose a model on Costumes → Physics model. Wardrobe VII creates an isolated copy only for assigned "
            "costumes and removes it when the last assignment is restored. Global sources are separate; turn them "
            "off here before assigning their model to selected costumes.",
            wrap=900,
        )
        toolbar = tk.Frame(c, bg=BG); toolbar.pack(fill="x", pady=(0, 10))
        self.pm_import_file = ttk.Button(
            toolbar, text="Import .utoc or .zip…", style="Accent.TButton",
            command=self.import_physics_model_file,
        )
        self.pm_import_file.pack(side="left")
        self.pm_import_folder = ttk.Button(
            toolbar, text="Import folder…", style="Ghost.TButton",
            command=self.import_physics_model_folder,
        )
        self.pm_import_folder.pack(side="left", padx=8)
        self.pm_refresh = ttk.Button(
            toolbar, text="Refresh", style="Ghost.TButton",
            command=self.refresh_physics_models,
        )
        self.pm_refresh.pack(side="right")

        body = self.card(c, "Model inventory", fill="both", expand=True)
        cols = ("source", "global", "characters", "targets", "assigned")
        self.pm_tree = ttk.Treeview(body, columns=cols, show="tree headings", selectmode="browse", height=7)
        self.pm_tree.heading("#0", text="Physics model", anchor="w")
        self.pm_tree.column("#0", width=260, minwidth=160, stretch=True)
        for col, title, width in (
            ("source", "Source", 100), ("global", "Global state", 110),
            ("characters", "Targets", 180), ("targets", "Assets", 65), ("assigned", "Assigned", 90),
        ):
            self.pm_tree.heading(col, text=title, anchor="w")
            self.pm_tree.column(col, width=width, minwidth=55, anchor="w", stretch=False)
        self.pm_tree.tag_configure("global_on", foreground=WARN)
        self.pm_tree.tag_configure("library", foreground=ACCENT_HI)
        ysb = ttk.Scrollbar(body, command=self.pm_tree.yview, style="Vertical.TScrollbar")
        xsb = ttk.Scrollbar(body, orient="horizontal", command=self.pm_tree.xview, style="Horizontal.TScrollbar")
        self.pm_tree["yscrollcommand"] = ysb.set
        self.pm_tree["xscrollcommand"] = xsb.set
        ysb.pack(side="right", fill="y")
        xsb.pack(side="bottom", fill="x")
        self.pm_tree.pack(fill="both", expand=True)
        self.pm_tree.bind("<<TreeviewSelect>>", lambda _event: self.select_physics_model())

        self.pm_detail = ttk.Label(c, text="Select a model to see its source and available actions.",
                                   style="Muted.TLabel", wraplength=900, justify="left")
        self.pm_detail.pack(fill="x", pady=(0, 10))
        actions = tk.Frame(c, bg=BG); actions.pack(fill="x", pady=(0, 8))
        self.pm_toggle = ttk.Button(actions, text="Turn global source off / on", style="Ghost.TButton",
                                    command=self.toggle_selected_physics_source, state="disabled")
        self.pm_toggle.pack(side="left")
        self.pm_remove = ttk.Button(actions, text="Remove imported model", style="Danger.TButton",
                                    command=self.remove_selected_physics_model, state="disabled")
        self.pm_remove.pack(side="left", padx=8)
        self.pm_open = ttk.Button(actions, text="Open source folder", style="Ghost.TButton",
                                  command=self.open_selected_physics_model, state="disabled")
        self.pm_open.pack(side="left")
        self.pm_cleanup = ttk.Button(actions, text="Clean unused copies", style="Ghost.TButton",
                                     command=self.clean_unused_physics_models)
        self.pm_cleanup.pack(side="right")
        self.pm_progress = ttk.Progressbar(c, mode="determinate", value=0, style="Horizontal.TProgressbar")
        self.pm_progress.pack(fill="x", pady=(0, 10))
        self.pm_log = self.logbox(c, height=4, title="Physics model activity")
        self.pm_models = []
        self.pm_models_by_item = {}

    def refresh_physics_models(self):
        import physics
        self.job(
            lambda log: physics.model_candidates(
                wardrobe.GAME, log=log, include_profiles=False,
            ),
            self.pm_log,
            [self.pm_import_file, self.pm_import_folder, self.pm_refresh, self.pm_toggle,
             self.pm_remove, self.pm_open, self.pm_cleanup],
            self.pm_progress,
            self.fill_physics_models,
        )

    def fill_physics_models(self, models):
        if models is not None:
            self.pm_models = models
        self.pm_models_by_item.clear()
        for item in self.pm_tree.get_children():
            self.pm_tree.delete(item)
        assignments = {}
        for record in wardrobe.manifest().values():
            if record.get("kind") != "physics_model":
                continue
            source_id = record.get("source_model_id", record.get("model_id"))
            assignments[source_id] = assignments.get(source_id, 0) + 1
        self.pm_assignments = assignments
        for index, model in enumerate(self.pm_models):
            source_kind = model.get("source_kind")
            source = {"bundled": "Bundled", "imported": "Imported", "installed": "Global"}.get(
                source_kind, "Unknown",
            )
            state = ("On" if model.get("enabled") else "Off") if source_kind == "installed" else "—"
            target_names = ", ".join(model.get("characters", ())) or "Player rigs"
            assigned = assignments.get(model.get("source_model_id", model["id"]), 0)
            item = f"model-{index}"
            tags = ("global_on",) if source_kind == "installed" and model.get("enabled") else (
                ("library",) if source_kind != "installed" else ()
            )
            self.pm_tree.insert(
                "", "end", iid=item, text=model.get("label", model["name"]),
                values=(source, state, target_names, len(model.get("targets", ())),
                        f"{assigned} costume{'s' if assigned != 1 else ''}"),
                tags=tags,
            )
            self.pm_models_by_item[item] = model
        self.select_physics_model()
        if not self.pm_models:
            self.say(self.pm_log, "No bundled, imported, or installed IoStore physics models were found.", "dim")
        elif models is not None:
            self.say(self.pm_log, f"Inventory refreshed: {len(self.pm_models)} model source(s).", "ok")

    def _selected_physics_model(self):
        selection = self.pm_tree.selection()
        return self.pm_models_by_item.get(selection[0]) if selection else None

    def select_physics_model(self):
        model = self._selected_physics_model()
        if not model:
            self.pm_detail["text"] = "Select a model to see its source and available actions."
            self.pm_toggle["state"] = self.pm_remove["state"] = self.pm_open["state"] = "disabled"
            self.pm_toggle["text"] = "Turn global source off / on"
            return
        source_kind = model.get("source_kind")
        source_dir = model.get("source_dir") or model.get("path") or os.path.dirname(model.get("utoc", ""))
        assigned = getattr(self, "pm_assignments", {}).get(model.get("source_model_id", model["id"]), 0)
        details = f"{source_dir}  ·  {len(model.get('targets', ()))} physics target(s)  ·  {assigned} assigned costume(s)"
        if source_kind == "bundled":
            details += "  ·  Assign from Costumes → Physics model."
        elif source_kind == "installed" and model.get("enabled"):
            details += "  ·  Turn this global source off here before assigning it per costume."
        elif source_kind == "imported" and assigned:
            details += "  ·  Restore its assigned costumes before removing this source."
        self.pm_detail["text"] = details
        self.pm_toggle["state"] = "normal" if source_kind == "installed" else "disabled"
        self.pm_toggle["text"] = (
            "Turn global source off" if model.get("enabled") else "Turn global source on"
        ) if source_kind == "installed" else "Turn global source off / on"
        self.pm_remove["state"] = "normal" if source_kind == "imported" and not assigned else "disabled"
        self.pm_open["state"] = "normal" if os.path.isdir(source_dir) else "disabled"

    def _physics_model_write_guard(self):
        if self.jobs:
            self.say(self.pm_log, "Wait for the current Wardrobe VII operation to finish first.", "warn")
            return False
        return True

    def import_physics_model_file(self):
        if not self._physics_model_write_guard():
            return
        source = filedialog.askopenfilename(
            title="Import an isolated physics model",
            initialdir=os.path.expanduser("~\\Downloads"),
            filetypes=[("Physics model", "*.utoc *.zip"), ("All files", "*.*")],
        )
        if source:
            self._import_physics_model(source)

    def import_physics_model_folder(self):
        if not self._physics_model_write_guard():
            return
        source = filedialog.askdirectory(title="Folder containing physics-model IoStore containers")
        if source:
            self._import_physics_model(source)

    def _import_physics_model(self, source):
        import physics
        self.say(self.pm_log, f"Importing physics models from {source}", "head")

        def run(log):
            return self._run_physics_model_action(
                lambda: physics.import_physics_models(source, log=log),
            )

        def finished(imported):
            if imported:
                self.say(self.pm_log, f"Imported or already present: {len(imported)} model(s).", "ok")
                self.refresh_physics_models()

        self.job(
            run, self.pm_log,
            [self.pm_import_file, self.pm_import_folder, self.pm_refresh, self.pm_toggle,
             self.pm_remove, self.pm_open, self.pm_cleanup],
            self.pm_progress, finished,
        )

    @staticmethod
    def _run_physics_model_action(action):
        try:
            return action()
        except wardrobe.WardrobeError:
            raise
        except (OSError, RuntimeError, ValueError, KeyError, zipfile.BadZipFile) as exc:
            raise wardrobe.WardrobeError(str(exc)) from exc

    def toggle_selected_physics_source(self):
        if not self._physics_model_write_guard():
            return
        model = self._selected_physics_model()
        if not model or model.get("source_kind") != "installed":
            return
        enabled = not model.get("enabled")
        action = "turn on" if enabled else "turn off"
        note = ("\n\nVortex may redeploy this source on its next deployment; disable it in Vortex to keep it off."
                if not enabled else "")
        if not messagebox.askyesno(
                APP, f"{action.capitalize()} the global source {model['label']}?{note}\n\n"
                     "Restart the game for the change to take effect."):
            return

        def finished(_result):
            self.refresh_physics_models()

        self.job(
            lambda log: self._run_physics_model_action(
                lambda: wardrobe.toggle_physics_model_source(model, enabled, log),
            ),
            self.pm_log,
            [self.pm_import_file, self.pm_import_folder, self.pm_refresh, self.pm_toggle,
             self.pm_remove, self.pm_open, self.pm_cleanup],
            self.pm_progress, finished,
        )

    def remove_selected_physics_model(self):
        if not self._physics_model_write_guard():
            return
        model = self._selected_physics_model()
        if not model or model.get("source_kind") != "imported":
            return
        if not messagebox.askyesno(
                APP, f"Remove {model['label']} from Wardrobe VII's imported model library?\n\n"
                     "Any namespaced game copies that are no longer assigned will also be removed."):
            return

        def finished(_result):
            self.refresh_physics_models()

        self.job(
            lambda log: self._run_physics_model_action(
                lambda: wardrobe.remove_imported_physics_model(model["source_model_id"], log),
            ),
            self.pm_log,
            [self.pm_import_file, self.pm_import_folder, self.pm_refresh, self.pm_toggle,
             self.pm_remove, self.pm_open, self.pm_cleanup],
            self.pm_progress, finished,
        )

    def open_selected_physics_model(self):
        model = self._selected_physics_model()
        if model:
            self.open_dir(model.get("source_dir") or model.get("path") or os.path.dirname(model["utoc"]))

    def clean_unused_physics_models(self):
        if not self._physics_model_write_guard():
            return
        if not messagebox.askyesno(
                APP, "Remove generated physics-model copies that are not referenced by any assigned costume?\n\n"
                     "Bundled and imported library sources are not deleted."):
            return

        def finished(removed):
            if removed is not None:
                self.say(self.pm_log, f"Removed {removed} unused generated copy/copies.", "ok")
                self.refresh_physics_models()

        self.job(
            lambda log: self._run_physics_model_action(
                lambda: wardrobe.cleanup_unused_physics_models(log),
            ),
            self.pm_log,
            [self.pm_import_file, self.pm_import_folder, self.pm_refresh, self.pm_toggle,
             self.pm_remove, self.pm_open, self.pm_cleanup],
            self.pm_progress, finished,
        )

    # ------------------------------------------------------------ Remake cache
    def page_cache(self):
        c = self.page("cache", "Game caches",
                      "Copies of game files from your own installs. Remake → Rebirth uses the Remake cache for parts a costume "
                      "leaves vanilla; Rebirth → Remake builds on it, and uses the Rebirth cache for textures a Rebirth mod "
                      "borrows from the game.")
        left = tk.Frame(c, bg=BG, width=520); left.pack(side="left", fill="y"); left.pack_propagate(False)
        right = tk.Frame(c, bg=BG); right.pack(side="left", fill="both", expand=True, padx=(16, 0))
        st = wardrobe.settings()
        self.key = tk.StringVar(value=st.get("remake_key", "")); self.remake = tk.StringVar(value=st.get("remake", wardrobe.REMAKE))
        self.texonly = tk.BooleanVar(value=False)
        s = self.card(left, "Remake  ·  your FF7 Remake Intergrade install")
        self.field(s, 0, "Remake folder", ttk.Entry(s, textvariable=self.remake),
                   ttk.Button(s, text="Browse…", style="Small.Ghost.TButton", command=lambda: self.browse_dir(self.remake)))
        ke = ttk.Entry(s, textvariable=self.key, show="•")
        self.showkey = tk.BooleanVar(value=False)
        self.field(s, 2, "AES key (optional)", ke,
                   ttk.Checkbutton(s, text="Show", variable=self.showkey, command=lambda: ke.config(show="" if self.showkey.get() else "•")),
                   hint="Leave empty: the tool reads it from your own ff7remake_.exe. Saved only on this PC.")
        ttk.Checkbutton(s, text="Textures and materials only (smaller)", variable=self.texonly).grid(row=5, column=0, columnspan=2, sticky="w", pady=(10, 0))
        ttk.Label(s, text="Rebirth → Remake needs the full cache (models too).", style="Muted.TLabel").grid(row=6, column=0, columnspan=2, sticky="w", padx=(26, 0))
        st_ = self.card(left, "Remake cache on this PC"); self.cstat = ttk.Label(st_, style="Muted.TLabel", wraplength=440, justify="left"); self.cstat.pack(anchor="w")
        bar, self.cprog = self.actionbar(left)
        self.cgo = ttk.Button(bar, text="Cache Remake", style="Accent.TButton", command=self.do_cache); self.cgo.pack(side="left")
        self.sgo = ttk.Button(bar, text="Scan downloads…", style="Ghost.TButton", command=self.do_scan); self.sgo.pack(side="left", padx=8)
        ttk.Button(bar, text="Cache folder", style="Ghost.TButton", command=lambda: self.open_dir(wardrobe.REMAKE_CACHE)).pack(side="right")
        tk.Frame(left, bg=BG, height=14).pack(fill="x")
        rb = self.card(left, "Rebirth cache", "Textures and materials of the five standard outfits, for porting Rebirth mods "
                       "to Remake. Optional: a port reads what it needs by itself the first time.", wrap=440)
        self.rbstat = ttk.Label(rb, style="Muted.TLabel", wraplength=440, justify="left"); self.rbstat.pack(anchor="w")
        rbar = ttk.Frame(rb, style="Card.TFrame"); rbar.pack(fill="x", pady=(10, 0))
        self.rbgo = ttk.Button(rbar, text="Cache Rebirth outfits", style="Small.Ghost.TButton", command=self.do_rbcache); self.rbgo.pack(side="left")
        self.rbclr = ttk.Button(rbar, text="Clear", style="Small.Ghost.TButton", command=self.do_rbclear); self.rbclr.pack(side="left", padx=6)
        ttk.Button(rbar, text="Folder", style="Small.Ghost.TButton", command=self.open_rb_cache_folder).pack(side="right")
        self.clog = self.logbox(right)
        self.say(self.clog, "Scan downloads checks a folder of Remake costume downloads and marks which ones need the cache.", "dim")
        self.cache_status()

    def cache_status(self):
        have = wardrobe.remake_cache_info()
        self.cstat["text"] = (", ".join(have)) if have else "Nothing cached yet."
        try:
            import rb2rm
            rb = rb2rm.rebirth_cache_info()
            self.rbgo["state"] = self.rbclr["state"] = "normal"
            self.rbstat["text"] = ("  ·  ".join(f"{f.split('/')[-1].split('_')[2]} ({b / 1e6:.0f} MB)" if f.count("_") >= 3 else f.split("/")[-1]
                                                for f, (n, b) in rb.items()) if rb else "Nothing cached yet.")
        except Exception as e:
            # The cache/port subsystem uses the external Mesh Patcher library. Keep the
            # main wardrobe/physics UI available if that optional dependency is absent.
            self.rbstat["text"] = f"Rebirth cache tools unavailable: {type(e).__name__}: {e}\nInstall/repair the FFVII Rebirth Mesh Patcher library to enable porting and cache tools."
            self.rbgo["state"] = self.rbclr["state"] = "disabled"

    def open_rb_cache_folder(self):
        try:
            import rb2rm
            self.open_dir(rb2rm.REBIRTH_CACHE)
        except Exception as e:
            messagebox.showerror(APP, f"Rebirth cache tools are unavailable: {e}")

    def do_rbcache(self):
        try: import rb2rm
        except Exception as e:
            messagebox.showerror(APP, f"Rebirth cache tools are unavailable. Repair the Mesh Patcher library first.\n\n{e}"); return
        self.say(self.clog, "Caching the Rebirth standard outfits", "head")
        self.job(lambda lg: rb2rm.cache_rebirth(list(wardrobe.CHARACTERS.values()), lg), self.clog, [self.rbgo, self.rbclr, self.cgo],
                 self.cprog, lambda r: self.cache_status())

    def do_rbclear(self):
        try: import rb2rm
        except Exception as e:
            messagebox.showerror(APP, f"Rebirth cache tools are unavailable. Repair the Mesh Patcher library first.\n\n{e}"); return
        if not messagebox.askyesno(APP, "Delete the Rebirth cache?\n\nIt only holds copies of your own game files and is read "
                                        "again when a port needs it."): return
        self.bg(lambda: rb2rm.clear_rebirth_cache(log=lambda s: self.q.put(("log", self.clog, s))), lambda r: self.cache_status())

    def do_cache(self):
        key, rm, to = self.key.get(), self.remake.get(), self.texonly.get()
        self.say(self.clog, "Caching Remake character files", "head")
        def done(res):
            self.key.set(wardrobe.settings().get("remake_key", self.key.get())); self.cache_status(); self.rcache_note()
        self.job(lambda lg: wardrobe.cache_remake(key, None, rm, to, log=lg), self.clog, [self.cgo, self.sgo, self.rbgo], self.cprog, done)

    def do_scan(self):
        d = filedialog.askdirectory(title="Folder holding Remake costume downloads")
        if not d: return
        self.say(self.clog, f"Scanning {d}", "head")
        self.say(self.clog, "[CACHE] needs the Remake cache   [face ] only face parts vanilla   [ok   ] needs nothing", "dim")
        self.job(lambda lg: wardrobe.scan([d], log=lg), self.clog, [self.cgo, self.sgo], self.cprog)

    # ------------------------------------------------------------ setup
    def page_setup(self):
        c = self.page("setup", "Setup", "What Wardrobe VII needs, and whether this PC has it. Downloads are checked against a fixed SHA-256.")
        left = tk.Frame(c, bg=BG); left.pack(side="left", fill="both", expand=True)
        right = tk.Frame(c, bg=BG, width=470); right.pack(side="left", fill="y", padx=(16, 0)); right.pack_propagate(False)
        self.reqcard = self.card(left, "Requirements", fill="both", expand=True)
        bar = tk.Frame(left, bg=BG); bar.pack(fill="x", pady=(12, 0))
        self.dgo = ttk.Button(bar, text="Download missing tools", style="Accent.TButton", command=self.do_setup); self.dgo.pack(side="left")
        ttk.Button(bar, text="Check again", style="Ghost.TButton", command=self.fill_reqs).pack(side="left", padx=8)
        self.dprog = ttk.Progressbar(left, mode="determinate", value=0, style="Horizontal.TProgressbar"); self.dprog.pack(fill="x", pady=(12, 0))
        self.vercard = self.card(right, "Mod loaders", "With your Nexus Mods API key (nexusmods.com → Site preferences → "
                                 "API keys) this also says when an update is out.", wrap=410, fill="x")
        self.vrows = tk.Frame(self.vercard, bg=CARD); self.vrows.pack(fill="x")
        kb = tk.Frame(self.vercard, bg=CARD); kb.pack(fill="x", pady=(10, 0))
        self.nxkey = tk.StringVar(value=wardrobe.settings().get("nexus_api_key", ""))
        tk.Label(kb, text="Nexus API key", bg=CARD, fg=MUTED, font=self.f_label).pack(side="left")
        ttk.Entry(kb, textvariable=self.nxkey, show="•", width=18).pack(side="left", padx=8, fill="x", expand=True)
        self.vgo = ttk.Button(kb, text="Save and check", style="Small.Ghost.TButton", command=self.save_nxkey); self.vgo.pack(side="left")
        tc = self.card(right, "DressCode templates", "Remake → Rebirth builds on these. Look 0 suits almost everything.", wrap=410, fill="both", expand=True)
        self.tmpl = tk.Text(tc, wrap="word", font=self.f_mono, bg=CARD, fg=TEXT, relief="flat", highlightthickness=0, borderwidth=0)
        self.tmpl.pack(fill="both", expand=True); self.tmpl.tag_configure("h", foreground=ACCENT, font=(self.f_mono[0], 9, "bold"))
        self.tmpl.tag_configure("d", foreground=MUTED); self.tmpl.tag_configure("lk", lmargin2=44)
        self.tmpl_update = ttk.Button(tc, text="Update installed templates to 1.005",
                                      style="Small.Ghost.TButton", command=self.do_update_templates)
        self.tmpl_update.pack(anchor="w", pady=(8, 0))
        self.fill_reqs(); self.fill_templates(); self.fill_versions()

    def save_nxkey(self):
        wardrobe.save_settings(nexus_api_key=self.nxkey.get().strip()); self.fill_versions()

    def fill_versions(self):
        for w in self.vrows.winfo_children(): w.destroy()
        tk.Label(self.vrows, text="Checking…", bg=CARD, fg=MUTED, font=self.f_small).pack(anchor="w")
        def show(rows):
            for w in self.vrows.winfo_children(): w.destroy()
            if isinstance(rows, Exception):
                tk.Label(self.vrows, text=f"Could not check: {rows}", bg=CARD, fg=ERR, font=self.f_small).pack(anchor="w"); return
            for r in rows:
                have = r["vortex"] or r["installed"] or ("" if r["present"] else "")
                col = WARN if ("update" in r["status"] or "needs" in r["status"] or not r["present"]) else MUTED
                row = tk.Frame(self.vrows, bg=CARD); row.pack(fill="x", pady=(4, 0))
                tk.Label(row, text=r["name"], bg=CARD, fg=TEXT, font=self.f_label, anchor="w").pack(side="left")
                tk.Label(row, text=have, bg=CARD, fg=ACCENT_HI if r["present"] else FAINT, font=self.f_label, anchor="e").pack(side="right")
                row2 = tk.Frame(self.vrows, bg=CARD); row2.pack(fill="x")
                tk.Label(row2, text=r["status"], bg=CARD, fg=col, font=self.f_small, anchor="w").pack(side="left")
                if r["url"]:
                    l = tk.Label(row2, text="Nexus page", bg=CARD, fg=INFO, font=self.f_small, cursor="hand2")
                    l.pack(side="right"); l.bind("<Button-1>", lambda e, u=r["url"]: __import__("webbrowser").open(u))
        self.bg(lambda: manage.versions(), show)

    def fill_reqs(self):
        for w in self.reqcard.winfo_children(): w.destroy()
        tk.Label(self.reqcard, text="Checking…", bg=CARD, fg=MUTED, font=self.f_small).pack(anchor="w")
        def show(reqs):
            for w in self.reqcard.winfo_children(): w.destroy()
            if isinstance(reqs, Exception):
                tk.Label(self.reqcard, text=f"Could not check: {reqs}", bg=CARD, fg=ERR).pack(anchor="w"); return
            for n, ok, detail, fix in reqs:
                row = tk.Frame(self.reqcard, bg=CARD); row.pack(fill="x", pady=4)
                tk.Label(row, text="✓" if ok else "!", width=2, bg=ACCENT_LO if ok else "#48371d", fg=ACCENT_HI if ok else WARN,
                         font=self.f_label).pack(side="left", anchor="n", padx=(0, 12), ipady=1)
                tx = tk.Frame(row, bg=CARD); tx.pack(side="left", fill="x", expand=True)
                tk.Label(tx, text=n, bg=CARD, fg=TEXT, font=self.f_label, anchor="w").pack(fill="x")
                help_text = detail if ok else fix
                help_label = tk.Text(tx, wrap="word", height=max(1, len(help_text) // 75 + 1),
                                     font=self.f_small, bg=CARD, fg=MUTED if ok else WARN,
                                     relief="flat", highlightthickness=0, borderwidth=0, padx=0, pady=0,
                                     cursor="arrow")
                help_label.pack(fill="x")
                for text, url in _url_parts(help_text):
                    if url:
                        tag = f"url_{help_label.index('end-1c').replace('.', '_')}"
                        help_label.insert("end", text, tag)
                        help_label.tag_configure(tag, foreground=INFO, underline=True)
                        help_label.tag_bind(tag, "<Button-1>", lambda e, u=url: __import__("webbrowser").open(u))
                        help_label.tag_bind(tag, "<Enter>", lambda e, w=help_label: w.configure(cursor="hand2"))
                        help_label.tag_bind(tag, "<Leave>", lambda e, w=help_label: w.configure(cursor="arrow"))
                    else:
                        help_label.insert("end", text)
                help_label.configure(state="disabled")
            self.health()
        self.bg(wardrobe.requirements, show)

    def do_update_templates(self):
        if self.jbusy: return
        if not messagebox.askyesno(
                APP,
                f"Check installed Integrade templates and update any Rebirth 1.004 meshes to 1.005?\n\n"
                f"Each template is backed up to {wardrobe.BACKUPS} first. Close the game before continuing."):
            return
        self.jbusy = True
        def finished(result):
            self.jbusy = False
            updated, failed = result or ([], [])
            if updated:
                self.say(self.clog, f"Updated {len(updated)} Integrade template(s). Re-convert any affected Remake costumes "
                                    "from their original downloads to rebuild them using the fixed templates.", "ok")
            elif not failed:
                self.say(self.clog, "No outdated Integrade templates were found.", "dim")
            self.fill_reqs(); self.fill_templates()
        self.say(self.clog, "Checking and updating Integrade template formats", "head")
        self.job(wardrobe.update_templates, self.clog, [self.dgo, self.tmpl_update], self.dprog, finished)

    def fill_templates(self):
        t = self.tmpl; t["state"] = "normal"; t.delete("1.0", "end"); t.insert("end", "Reading templates…", "d"); t["state"] = "disabled"
        def read():
            out = []
            for ch, d in wardrobe.templates().items():
                try: out.append((ch, d, list(wardrobe.template_looks(ch)), None))
                except Exception as e: out.append((ch, d, [], e))
            return out
        def show(rows):
            t["state"] = "normal"; t.delete("1.0", "end")
            if isinstance(rows, Exception): rows = []
            for ch, d, looks, err in rows:
                t.insert("end", f"{ch}\n", "h"); t.insert("end", f"{d}\n", "d")
                for k, n in enumerate(looks): t.insert("end", f"  {k:>2}  {n}\n", "lk")
                if err: t.insert("end", f"  could not read: {err}\n", "d")
                t.insert("end", "\n")
            if not rows: t.insert("end", "No templates found. See Help, Requirements.", "d")
            t["state"] = "disabled"
        self.bg(read, show)

    def do_setup(self):
        dummy = tk.Text(self)  # setup logs go to a hidden box; the requirement list refreshes afterwards
        self.job(lambda lg: wardrobe.setup(log=lg), dummy, [self.dgo, self.tmpl_update], self.dprog,
                 lambda r: (self.fill_reqs(), dummy.destroy()))

    # ------------------------------------------------------------ help
    def page_help(self):
        c = self.page("help", "Help", "Every option, the requirements, and what to do when something looks wrong.")
        body = self.card(c, fill="both", expand=True)
        t = tk.Text(body, wrap="word", font=self.f_body, bg=CARD, fg=TEXT, relief="flat", highlightthickness=0, borderwidth=0,
                    padx=10, pady=4, spacing1=2, spacing3=2)
        sb = ttk.Scrollbar(body, command=t.yview, style="Vertical.TScrollbar"); t["yscrollcommand"] = sb.set
        sb.pack(side="right", fill="y"); t.pack(side="left", fill="both", expand=True)
        t.tag_configure("h1", font=(self.f_title[0], 16), spacing3=8, foreground=TEXT)
        t.tag_configure("h2", font=(self.f_card[0], 13), spacing1=16, spacing3=6, foreground=ACCENT)
        t.tag_configure("code", font=self.f_mono, background=CARD2, foreground=TEXT, lmargin1=14, lmargin2=14)
        t.tag_configure("li", lmargin1=10, lmargin2=26)
        try: lines = open(wardrobe.HELP, encoding="utf-8").read().splitlines()
        except OSError: lines = [f"HELP.md not found at {wardrobe.HELP}"]
        code = False
        for ln in lines:
            if ln.startswith("```"): code = not code; continue
            if code: t.insert("end", ln + "\n", "code")
            elif ln.startswith("# "): t.insert("end", ln[2:] + "\n", "h1")
            elif ln.startswith("## "): t.insert("end", ln[3:] + "\n", "h2")
            elif ln.startswith(("- ", "1. ", "2. ", "3. ", "4. ", "5. ", "6. ")):
                t.insert("end", ("•  " + ln[2:] if ln.startswith("- ") else ln).replace("`", "").replace("**", "") + "\n", "li")
            else: t.insert("end", ln.replace("`", "").replace("**", "") + "\n")
        t["state"] = "disabled"


def main():
    App().mainloop()


if __name__ == "__main__":
    main()
