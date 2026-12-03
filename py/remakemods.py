"""
remakemods.py -- Wardrobe VII library management for FF7 Remake (Intergrade).

Remake loads mods as .pak files from End\\Content\\Paks\\~mods (one folder per mod, or loose
.pak files). This module lists them, says which character and outfit each one changes, finds
two mods that replace the same outfit, turns mods off and on (they move to
End\\WardrobeVII_Disabled\\~mods, which the game never reads) and installs downloads.

Only the pak index is read (the last few KB of the file), so a scan of hundreds of mods is quick.
"""
import os, re, glob, json, shutil, struct, time
import wardrobe
from wardrobe import WardrobeError

MAGIC = 0x5A6F12E1
PC = {"PC0000": "Cloud", "PC0001": "Barret", "PC0002": "Tifa", "PC0003": "Aerith", "PC0004": "Red XIII",
      "PC0005": "Yuffie", "PC0006": "Cait Sith", "PC0007": "Vincent", "PC0008": "Cid", "PC0009": "Sonon"}
MESH = re.compile(r"^/Game/Character/(?:Player|NPC|Enemy)/[A-Za-z0-9_]+/Model/[A-Za-z0-9_]+$", re.I)
CHAR_DIR = re.compile(r"^/Game/Character/(?:Player|NPC)/([A-Za-z0-9_]+)/", re.I)


def game_dir():
    return wardrobe.settings().get("remake") or wardrobe.REMAKE


def end_dir(): return os.path.join(game_dir(), "End") if game_dir() else None
def mods_dir(): return os.path.join(end_dir(), "Content", "Paks", "~mods") if game_dir() else None
def disabled_dir(): return os.path.join(end_dir(), "WardrobeVII_Disabled", "~mods") if game_dir() else None


# ------------------------------------------------------------------ pak index
def pak_files(path):
    """Asset paths in a .pak (from its index only): ['/Game/Character/...' or the raw path].
    Raises WardrobeError for an encrypted index or a file that is not a pak."""
    size = os.path.getsize(path)
    with open(path, "rb") as f:
        tail_n = min(size, 256)
        f.seek(size - tail_n); tail = f.read(tail_n)
        for foot in (45, 44, 61, 189, 221, 222, 225, 226):      # v4 / v3 / newer footers
            if foot > len(tail): continue
            o = len(tail) - foot
            if foot == 44: enc = 0; magic, ver, io, n = struct.unpack_from("<IiQQ", tail, o)
            else: enc, magic, ver, io, n = struct.unpack_from("<BIiQQ", tail, o)
            if magic == MAGIC: break
        else:
            raise WardrobeError("not a .pak file")
        if enc: raise WardrobeError("its file list is encrypted")
        if ver > 7: raise WardrobeError(f"pak version {ver} is newer than Remake's")
        if not (0 < n < 64 << 20 and io + n <= size): raise WardrobeError("damaged file list")
        f.seek(io); idx = f.read(n)
    o = 0
    def fstr():
        nonlocal o
        ln = struct.unpack_from("<i", idx, o)[0]; o += 4
        if ln < 0: s = idx[o:o - 2 * ln - 2].decode("utf-16-le"); o += -2 * ln
        else: s = idx[o:o + ln - 1].decode("utf-8", "replace"); o += ln
        return s
    mount = fstr()
    cnt = struct.unpack_from("<i", idx, o)[0]; o += 4
    out = []
    for _ in range(cnt):
        nm = fstr()
        o += 8 + 8 + 8                                   # offset, size, uncompressed size
        comp = struct.unpack_from("<i", idx, o)[0]; o += 4
        if ver == 1: o += 8                               # timestamp
        o += 20                                           # sha1
        if ver >= 3:
            if comp: nb = struct.unpack_from("<i", idx, o)[0]; o += 4 + 16 * nb
            o += 5                                        # encrypted flag, block size
        out.append(_game_path(mount + nm))
    return out


def _game_path(p):
    """'../../../End/Content/GameContents/Character/X/Y.uasset' -> '/Game/Character/X/Y'."""
    p = p.replace("\\", "/")
    i = p.lower().find("/gamecontents/")
    if i < 0: return p
    rest = p[i + len("/gamecontents/"):]
    return "/Game/" + os.path.splitext(rest)[0]


# ------------------------------------------------------------------ scan
def _label(top):
    label = re.sub(r"^[A-Z]{3}-", "", os.path.basename(top))
    label = re.sub(r"\.pak$", "", label, flags=re.I)
    return re.sub(r"[\s-]+\d[\d.]*\s.*$", "", label).strip() or os.path.basename(top)


def _character(paths):
    for p in paths:
        m = re.search(r"/(PC\d{4})_", p) or re.search(r"/(PC\d{4})/", p)
        if m and m.group(1) in PC: return PC[m.group(1)]
    for p in paths:
        m = CHAR_DIR.match(p)
        if m: return m.group(1).split("_")[0]
    return None


def _outfit(mesh):
    parts = mesh.strip("/").split("/")
    return parts[-3] if len(parts) >= 3 and parts[-2].lower() == "model" else parts[-1]


def scan_one(top, enabled=True):
    """One mod: a folder under ~mods, or a loose .pak there."""
    paks = [top] if os.path.isfile(top) else sorted(glob.glob(os.path.join(top, "**", "*.pak"), recursive=True))
    if not paks: return None
    files, err = [], None
    for p in paks:
        try: files += pak_files(p)
        except (WardrobeError, OSError, struct.error, UnicodeDecodeError) as e: err = f"{os.path.basename(p)}: {e}"
    assets = sorted({f for f in files if f.startswith("/Game/")})
    meshes = sorted(f for f in assets if MESH.match(f))
    textures = [f for f in assets if "/Texture/" in f]
    char = _character(meshes or assets)
    marker = {}
    if os.path.isdir(top) and os.path.isfile(os.path.join(top, wardrobe.MARKER)):
        try: marker = json.load(open(os.path.join(top, wardrobe.MARKER), encoding="utf-8"))
        except (OSError, ValueError): marker = {}
    if meshes: what = "Replaces " + ", ".join(_outfit(m) for m in meshes[:3]) + (" and more" if len(meshes) > 3 else "")
    elif textures: what = f"Changes {len(textures)} texture{'s' if len(textures) != 1 else ''}" + (f" ({char})" if char else "")
    elif assets: what = f"{len(assets)} game file{'s' if len(assets) != 1 else ''}"
    else: what = "no game files found"
    if err: what = f"could not read {err}" if not assets else what + f" (could not read {err})"
    kind = "port" if marker else "remake"
    return dict(kind=kind, game="Remake", name=os.path.basename(top), label=_label(top), path=top,
                utoc=paks[0], paks=paks, character=char, models=meshes, meshes=[m.lower() for m in meshes],
                textures=textures, files=len(assets), detail=what, status="remake", format="remake",
                enabled=enabled, loose=os.path.isfile(top), conflicts=[])


def candidates(log=lambda s: None):
    """Every mod in Remake's ~mods (enabled) and in the turned-off area (enabled=False)."""
    if not game_dir() or not os.path.isdir(mods_dir() or ""):
        raise WardrobeError("FF7 Remake was not found. Set its folder on the Setup page.")
    out = []
    for root, on in ((mods_dir(), True), (disabled_dir(), False)):
        if not os.path.isdir(root): continue
        for top in sorted(glob.glob(os.path.join(root, "*"))):
            if os.path.isfile(top) and not top.lower().endswith(".pak"): continue
            c = scan_one(top, on)
            if c: out.append(c)
    import manage
    manage.mark_conflicts(out)
    log(f"Found {len(out)} Remake mod{'s' if len(out) != 1 else ''}.")
    return out


# ------------------------------------------------------------------ turn off / on
def _mirror(path, on):
    a, b = (disabled_dir(), mods_dir()) if on else (mods_dir(), disabled_dir())
    import manage
    if manage._under(path, a): return os.path.join(b, os.path.relpath(os.path.abspath(path), os.path.abspath(a)))
    return None


def set_enabled(c, on, log=print):
    """Move a Remake mod out of the game's sight (on=False) or back. Nothing is deleted."""
    import manage
    top = c["path"] if isinstance(c, dict) else c
    label = c.get("label") if isinstance(c, dict) else os.path.basename(top)
    if os.path.isfile(top):
        base = os.path.splitext(top)[0]
        moves = [(base + e, _mirror(base + e, on)) for e in (".pak", ".sig") if os.path.isfile(base + e)]
    else:
        moves = [(top, _mirror(top, on))]
    if any(d is None for _, d in moves): raise WardrobeError(f"{label} is already turned {'on' if on else 'off'}")
    for _, d in moves:
        if os.path.exists(d): raise WardrobeError(f"{d} already exists, so {label} can't be moved there; nothing was changed")
    files = [f for s, _ in moves for f in ([s] if os.path.isfile(s) else glob.glob(os.path.join(s, "**", "*.pak"), recursive=True))]
    for f in files:
        try: open(f, "r+b").close()
        except PermissionError: raise WardrobeError(f"{f} is in use. Close the game first; nothing was changed")
    vx = os.path.isdir(top) and os.path.isfile(os.path.join(top, manage.VORTEX_MARK))
    for s, d in moves:
        os.makedirs(os.path.dirname(d), exist_ok=True)
        os.replace(s, d)
    manage._repath(moves)
    log(f"{label}: turned {'on' if on else 'off'}" + ("" if on else f" (its files are in {disabled_dir()})"))
    if vx: log("  Note: Vortex manages this mod and puts it back the next time it deploys; disable it in Vortex to keep it off.")
    return moves[0][1]


# ------------------------------------------------------------------ install a download
def _add_all_versions(src, root, cl, name, log):
    """Every version of a multi-version download. In Remake each one replaces the same outfit, so the
    first is turned on and the rest are installed turned off, ready to switch on the Costumes page."""
    import manage
    stem = name or wardrobe.default_name(src, None)
    groups = {}
    for it in cl["items"]:
        groups.setdefault(it if cl["kind"] == "dresscode" else os.path.dirname(it), []).append(it)
    done = []
    for k, (folder, items) in enumerate(sorted(groups.items()), 1):
        vname = manage._version_name(root, os.path.join(folder, "x") if cl["kind"] == "dresscode" else items[0], stem)
        log(f"[{k}/{len(groups)}] {os.path.relpath(folder, root)}")
        try:
            if cl["kind"] == "remake":
                dst = os.path.join(mods_dir(), vname)
                if os.path.exists(dst): raise WardrobeError(f"{vname} is already installed")
                os.makedirs(dst)
                for p in items:
                    base = os.path.splitext(p)[0]
                    for e in (".pak", ".sig"):
                        if os.path.isfile(base + e): shutil.copy2(base + e, dst)
                m = wardrobe.manifest()
                m[f"{vname} (Remake, added)"] = dict(path=dst, kind="added", label=vname, game="Remake",
                                                     source=os.path.abspath(src), time=time.strftime("%Y-%m-%d %H:%M"),
                                                     backup=None, first_install=True)
                wardrobe._save_manifest(m)
                path = dst
            else:
                import rb2rm
                res = rb2rm.port(folder, name=vname, install=True, log=lambda s: log("  " + s))
                path = res.get("installed") or res.get("mod")
            if done and path and os.path.exists(path):
                path = set_enabled(path, False, log=lambda s: log("  " + s))
            done.append(path)
        except WardrobeError as e:
            log(f"  Error: {e}")
    if not done: raise WardrobeError("no version could be installed")
    log(f"Installed {len(done)} versions; the first is on, switch between them on the Costumes page.")
    return done



def _add_variants(src, variants, name, log):
    """Every version of a download made of shared paks plus alternatives, each in its own folder:
    the first is turned on and the rest are installed turned off."""
    stem = name or wardrobe.default_name(src, None)
    done = []
    for k, (vn, paks) in enumerate(variants.items(), 1):
        vname = f"{stem}_{re.sub(r'[^A-Za-z0-9]+', '_', vn).strip('_')}"[:60]
        log(f"[{k}/{len(variants)}] {vn}")
        dst = os.path.join(mods_dir(), vname)
        if os.path.exists(dst):
            log(f"  Error: {vname} is already installed"); continue
        os.makedirs(dst)
        for p in paks:
            base = os.path.splitext(p)[0]
            for e in (".pak", ".sig"):
                if os.path.isfile(base + e): shutil.copy2(base + e, dst)
        m = wardrobe.manifest()
        m[f"{vname} (Remake, added)"] = dict(path=dst, kind="added", label=vname, game="Remake",
                                             source=os.path.abspath(src), time=time.strftime("%Y-%m-%d %H:%M"),
                                             backup=None, first_install=True)
        wardrobe._save_manifest(m)
        path = dst
        if done: path = set_enabled(path, False, log=lambda s: log("  " + s))
        done.append(path)
    if not done: raise WardrobeError("no version could be installed")
    log(f"Installed {len(done)} versions; the first is on, switch between them on the Costumes page.")
    return done


def add_mod(src, pick=None, name=None, log=print):
    """Install a download into Remake. Remake mods (.pak) are copied into ~mods\\<name>;
    Rebirth costumes are ported to Remake first. Returns [installed paths]."""
    import manage
    root, tmp = manage._extract(src, log)
    try:
        cl = manage.classify(root)
        items = cl["items"]
        variants = manage.remake_variants(items) if cl["kind"] == "remake" else {}
        if variants:
            if not pick:
                raise manage.Options("this download holds several versions; pick one", [manage.ALL_VERSIONS] + list(variants))
            if pick == manage.ALL_VERSIONS:
                return _add_variants(src, variants, name, log)
            hit = [k for k in variants if k.casefold() == pick.casefold()] or [k for k in variants if pick.casefold() in k.casefold()]
            if not hit: raise WardrobeError(f"nothing in the download matches {pick!r}")
            items = variants[hit[0]]
            name = name or f"{wardrobe.default_name(src, None)}_{re.sub(r'[^A-Za-z0-9]+', '_', hit[0]).strip('_')}"
            pick = None
        elif pick == manage.ALL_VERSIONS:
            return _add_all_versions(src, root, cl, name, log)
        if pick:
            items = [i for i in items if pick.lower() in os.path.relpath(i, root).lower()]
            if not items: raise WardrobeError(f"nothing in the download matches {pick!r}")
        elif not variants:
            opts = manage._options(root, items) or ([os.path.relpath(os.path.dirname(i), root) for i in items]
                                                    if cl["fomod"] and len(items) > 1 else [])
            if opts: raise manage.Options("this download holds several versions; pick one", [manage.ALL_VERSIONS] + opts)
        if cl["kind"] != "remake":
            import rb2rm
            log("This is a Rebirth costume: porting it to Remake")
            done = []
            for it in items:
                src_it = it if cl["kind"] == "dresscode" else os.path.dirname(it)
                res = rb2rm.port(src_it, name=name, install=True, log=log)
                done.append(res.get("installed") or res.get("mod"))
            return done
        stem = name or wardrobe.default_name(src, None)
        dst = os.path.join(mods_dir(), re.sub(r'[<>:"/\\|?*]', "_", stem))
        if _mirror(dst, False) and os.path.exists(_mirror(dst, False)):
            raise WardrobeError(f"{stem} is installed but turned off; turn it on or remove it first")
        if os.path.isfile(os.path.join(dst, manage.VORTEX_MARK)):
            raise WardrobeError(f"{dst} is installed by Vortex; update or remove it in Vortex instead (nothing was changed)")
        bk = None
        if os.path.exists(dst):
            bk = os.path.join(wardrobe.BACKUPS, f"{stem}_remake_before_add_{time.strftime('%Y%m%d_%H%M%S')}")
            shutil.copytree(dst, bk); shutil.rmtree(dst)
            log(f"Backed up the installed {stem} to {bk}")
        os.makedirs(dst)
        for p in items:
            base = os.path.splitext(p)[0]
            for e in (".pak", ".sig"):
                if os.path.isfile(base + e): shutil.copy2(base + e, dst)
        m = wardrobe.manifest(); key = f"{stem} (Remake, added)"; prev = m.get(key, {})
        m[key] = dict(path=dst, kind="added", label=stem, game="Remake", source=os.path.abspath(src),
                      time=time.strftime("%Y-%m-%d %H:%M"), backup=bk or prev.get("backup"),
                      first_install=prev.get("first_install", not bk))
        wardrobe._save_manifest(m)
        log(f"Installed {stem} to {dst}")
    finally:
        if tmp: shutil.rmtree(tmp, ignore_errors=True)
    c = scan_one(dst)
    if c and c["models"]:
        others = [o for o in candidates() if o["enabled"] and o["path"] != dst and set(o["meshes"]) & set(c["meshes"])]
        for o in others:
            log(f"Warning: {stem} replaces the same outfit as {o['label']}; only one of them shows in game. "
                "Turn one off on the Costumes page.")
    return [dst]
