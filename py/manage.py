"""
manage.py -- Wardrobe VII library management.

  add_mod         install a downloaded mod (archive or folder). DressCode costumes go to End\\Mods,
                  mesh replacers to End\\Content\\Paks\\~mods, Remake mods are converted. A costume made
                  before Rebirth 1.005 is updated automatically; body physics and a BodySliders preset are optional.
  set_enabled     turn a costume off without deleting it (it moves to End\\WardrobeVII_Disabled) or on again
  mark_conflicts  costumes that replace the same outfit mesh
  thumbnail       a costume's DressCode preview picture, as PNG files
  versions        DressCode, Reunion Mod Loader, Mesh Patcher and BodySliders versions (and Nexus updates)
  convert_folder  batch Remake -> Rebirth conversion of a folder of downloads
"""
import os, re, glob, json, shutil, time, hashlib, subprocess, struct, ctypes
import wardrobe
from wardrobe import WardrobeError

END = os.path.join(wardrobe.GAME, "End")
PAKS_MODS = os.path.join(END, "Content", "Paks", "~mods")
DISABLED = os.path.join(END, "WardrobeVII_Disabled")    # outside Content\Paks: the game never mounts it
DIS_MODS, DIS_PAKS = os.path.join(DISABLED, "Mods"), os.path.join(DISABLED, "~mods")
THUMBS = os.path.join(wardrobe.ROOT, "thumbs")
CONTAINER_EXT = (".utoc", ".ucas", ".pak", ".sig")
VORTEX_MARK = "__folder_managed_by_vortex"


class Options(WardrobeError):
    """The download holds several alternative versions; pick one with pick=."""
    def __init__(self, msg, options):
        super().__init__(msg); self.options = options


def _norm(p): return os.path.normcase(os.path.abspath(p))


def _under(p, root):
    p, root = _norm(p), _norm(root)
    return p == root or p.startswith(root.rstrip("\\/") + os.sep)


# ------------------------------------------------------------------ Vortex / Nexus ids
_VX = {}


def _parse_source(s):
    """Vortex staging folder name -> (name, nexus id, version) or None."""
    m = re.match(r"^(.+?) (\d+) ([\w.]+) \d{4}-\d\d-\d\dT\S+(?: \w+)?$", s)      # "Dresscode 1062 1.2.3 2026-07-22T19-03Z Nfx5"
    if m: return m.group(1), int(m.group(2)), m.group(3)
    m = re.match(r"^(.+?)-(\d+)-((?:\d+-)*\d+)-(\d{10})(?:-\d+)?$", s)             # "Reunion Mod Loader-1061-1-2-0-1750702629"
    if m: return m.group(1), int(m.group(2)), m.group(3).replace("-", ".")
    return None


def vortex_index():
    """{normcased top folder of a deployed mod: dict(source, name, id, version)} from Vortex's
    deployment manifests (End\\Mods, ~mods, Binaries\\Win64)."""
    # the deploy targets only (a recursive walk of End takes most of a second)
    files = [f for d in (os.path.join(END, "Mods"), os.path.join(END, "Content", "Paks", "~mods"),
                         os.path.join(END, "Binaries", "Win64"), os.path.join(END, "Binaries", "Win64", "ue4ss", "Mods"))
             for f in glob.glob(os.path.join(d, "vortex.deployment*.json"))]
    sig = tuple((f, os.path.getmtime(f)) for f in sorted(files))
    if _VX.get("sig") == sig: return _VX["idx"]
    idx = {}
    for f in files:
        try: d = json.load(open(f, encoding="utf-8"))
        except (OSError, ValueError): continue
        base = d.get("targetPath") or os.path.dirname(f)
        for e in d.get("files", []):
            rel = e.get("relPath", ""); src = e.get("source", "")
            root = os.path.join(base, e["target"]) if e.get("target") else base      # the sortable ~mods type: one folder per mod
            top = os.path.join(base, e["target"]) if e.get("target") else os.path.join(base, rel.split("\\")[0])
            key = _norm(top)
            if key in idx and idx[key]["source"] == src: continue
            p = _parse_source(src)
            rec = dict(source=src, name=p[0] if p else src, id=p[1] if p else None, version=p[2] if p else None)
            idx.setdefault(key, rec)
            if os.path.splitext(rel)[1].lower() == ".utoc":      # containers inside a shared folder
                idx.setdefault(_norm(os.path.join(root, rel)), rec)
    _VX.update(sig=sig, idx=idx)
    return idx


def vortex_of(path):
    """Vortex's record of the mod at path (a folder or a .utoc), or None."""
    idx = vortex_index()
    p = _norm(path)
    if p in idx: return idx[p]
    for root in (wardrobe.MODS, PAKS_MODS, os.path.join(END, "Binaries", "Win64")):
        if _under(p, root):
            top = os.path.join(root, os.path.relpath(p, _norm(root)).split(os.sep)[0])
            return idx.get(_norm(top))
    return None


def nexus_url(mod_id): return f"{wardrobe.NX}{mod_id}"


# ------------------------------------------------------------------ path bookkeeping
def _repath(pairs):
    """After moving files or folders (old -> new), point the manifest and the scan cache at
    the new places, so physics and 1.005 records still undo cleanly and nothing is re-read."""
    pairs = [(_norm(a), os.path.abspath(b)) for a, b in pairs]
    def fix(p):
        if not p: return p
        a = os.path.abspath(p); n = os.path.normcase(a)
        for old, new in pairs:
            if n == old or n.startswith(old + os.sep): return new + a[len(old):]
        return p
    def same(a, b): return _norm(a) == _norm(b)
    m = wardrobe.manifest(); ch = False
    for rec in m.values():
        u0 = rec.get("utoc"); u1 = fix(u0)
        p1 = fix(rec.get("path"))
        if u0 and u1 != u0 and rec.get("path") and same(rec["path"], os.path.dirname(u0)):
            p1 = os.path.dirname(u1)                     # a replacer: its folder is where its files are
        if (u1, p1) != (u0, rec.get("path")):
            if u0: rec["utoc"] = u1
            rec["path"] = p1; ch = True
    if ch: wardrobe._save_manifest(m)
    try:
        sc = json.load(open(wardrobe.SCAN_CACHE, encoding="utf-8"))
        mods = {}
        for k, v in sc.get("mods", {}).items():
            nk = fix(k); c = v.get("c")
            if c and nk != k:
                old_u = c["utoc"]; c["utoc"] = fix(old_u)
                c["path"] = fix(c["path"]) if c["kind"] == "dresscode" else os.path.dirname(c["utoc"])
            mods[nk] = v
        sc["mods"] = mods
        json.dump(sc, open(wardrobe.SCAN_CACHE, "w", encoding="utf-8"))
    except (OSError, ValueError, KeyError):
        pass


def _unlocked(files):
    for f in files:
        try: open(f, "r+b").close()
        except PermissionError: raise WardrobeError(f"{f} is in use. Close the game (and let Vortex finish deploying); nothing was changed")


def _mirror(path, on):
    """Where `path` goes when the costume is turned on (on=True) or off."""
    a, b = ((DIS_MODS, wardrobe.MODS), (DIS_PAKS, PAKS_MODS)) if on else ((wardrobe.MODS, DIS_MODS), (PAKS_MODS, DIS_PAKS))
    for src, dst in (a, b):
        if _under(path, src): return os.path.join(dst, os.path.relpath(os.path.abspath(path), os.path.abspath(src)))
    return None


# ------------------------------------------------------------------ enable / disable
def set_enabled(target, on, log=print):
    """Turn a costume on or off without deleting it. target: a costume from the scan, or an
    installed record / folder path. Off moves its files to End\\WardrobeVII_Disabled (the game
    never reads that folder); on moves them back. Returns the new location."""
    if isinstance(target, dict) and target.get("kind") == "replacer":
        u = target["utoc"]; base = u[:-5]
        moves = [(base + e, _mirror(base + e, on)) for e in CONTAINER_EXT if os.path.isfile(base + e)]
        where, label = os.path.dirname(u), target.get("label") or os.path.basename(base)
    else:
        path = target["path"] if isinstance(target, dict) else target
        moves = [(path, _mirror(path, on))]
        where, label = path, (target.get("label") if isinstance(target, dict) else None) or os.path.basename(path)
    if not moves or any(d is None for _, d in moves):
        raise WardrobeError(f"{label} is already turned {'on' if on else 'off'}" if moves else f"{label}: no files found")
    for s, d in moves:
        if os.path.exists(d): raise WardrobeError(f"{d} already exists, so {label} can't be moved there; nothing was changed")
    files = [f for s, _ in moves for f in ([s] if os.path.isfile(s) else glob.glob(os.path.join(s, "**", "*.u*"), recursive=True))]
    _unlocked(files)
    live = moves[0][1] if on else moves[0][0]
    vx = vortex_of(live) or (os.path.isdir(moves[0][0]) and os.path.isfile(os.path.join(moves[0][0], VORTEX_MARK)) and
                             dict(name=os.path.basename(moves[0][0])))
    for s, d in moves:
        os.makedirs(os.path.dirname(d), exist_ok=True)
        os.replace(s, d)
    _repath(moves)
    for s, _ in moves:                                   # drop folders the move left empty (in the disabled area only)
        p = os.path.dirname(s)
        while _under(p, DISABLED) and _norm(p) not in (_norm(DISABLED), _norm(DIS_MODS), _norm(DIS_PAKS)):
            try: os.rmdir(p)
            except OSError: break
            p = os.path.dirname(p)
    log(f"{label}: turned {'on' if on else 'off'}" + ("" if on else f" (its files are in {DISABLED})"))
    if vx:
        log(f"  Note: Vortex manages this mod ({vx['name']}). Vortex puts it back the next time it deploys; "
            "to keep it off for good, disable it in Vortex instead.")
    return moves[0][1]


def disabled_installed():
    """Tool-made costumes (wardrobe.json) that are turned off: {name: path}."""
    return {os.path.basename(os.path.dirname(m)): os.path.dirname(m) for m in glob.glob(os.path.join(DIS_MODS, "*", wardrobe.MARKER))}


# ------------------------------------------------------------------ conflicts
def mark_conflicts(cands):
    """Set c['conflicts'] (labels of the other turned-on mods that replace the same outfit mesh)."""
    by = {}
    for c in cands:
        c["conflicts"] = []
        if c.get("enabled") is False: continue
        for m in c.get("models") or ():
            by.setdefault(m.lower(), []).append(c)
    for m, cs in by.items():
        if len(cs) < 2: continue
        for c in cs:
            for o in cs:
                if o is not c and o["label"] not in c["conflicts"]: c["conflicts"].append(o["label"])
    for c in cands:
        if c["conflicts"]: c["conflicts"].sort(key=str.lower)
    return sum(1 for c in cands if c["conflicts"])


def outfit_name(mesh):
    """'/Game/Character/Player/PC0003_07_Aerith_CostaClothing/Model/PC0003_07' -> 'PC0003_07_Aerith_CostaClothing'."""
    parts = mesh.strip("/").split("/")
    return parts[-3] if len(parts) >= 3 and parts[-2].lower() == "model" else parts[-1]


def conflict_groups(cands):
    """[(labels, [outfits])]: each set of turned-on mods that replace the same outfits."""
    by = {}
    for c in cands:
        if c.get("enabled") is False: continue
        for m in c.get("models") or (): by.setdefault(m.lower(), (m, set()))[1].add(c["label"])
    groups = {}
    for m, labels in by.values():
        if len(labels) > 1: groups.setdefault(tuple(sorted(labels, key=str.lower)), set()).add(outfit_name(m))
    return sorted(((list(k), sorted(v, key=str.lower)) for k, v in groups.items()), key=lambda g: g[0][0].lower())


# ------------------------------------------------------------------ thumbnails
def _thumb_key(c):
    u = c["utoc"]; st = os.stat(u)
    return hashlib.md5(f"{os.path.basename(u).lower()}|{st.st_size}|{int(st.st_mtime)}".encode()).hexdigest()[:16]


def _preview_texture(u):
    """(width, height, pixel format, mip bytes) of the first preview picture a DressCode mod ships."""
    import convert, physics, props, tex
    from convert import iostore, rename, export_payload
    toc = iostore.Toc(u)
    try:
        pk = rename.read_packages(toc)
        byname = {p["name"].lower(): p for p in pk.values()}
        for p in physics.data_assets(toc, pk):
            z, body = export_payload(toc.read(p["chunk"]))
            P = props.Props(body, z.names)
            found = []
            def walk(ts):
                for t in ts:
                    if t["type"] == "StructProperty" and t["sub"] == "SoftObjectPath" and t["name"].startswith("PreviewImage"):
                        found.append(props.soft_path(P, t))
                    walk(t["children"])
                    for e in t["elements"]: walk(e["children"])
            try: els = P.find("Character Data")["elements"]
            except KeyError: continue
            for e in els: walk(e["children"])
            for path in found:
                q = byname.get(path.split(".")[0].lower())
                if not q: continue
                d = toc.read(q["chunk"])
                try: t = tex.parse(d)
                except ValueError: continue
                for k, mp in enumerate(t["mips"]):
                    if "inline" in mp and t["format"] in ("PF_DXT1", "PF_DXT5", "PF_BC7", "PF_B8G8R8A8"):
                        return mp["w"] or t["width"], mp["h"] or t["height"], t["format"], tex.mip_bytes(d, t, k)
    finally:
        toc.close()
    return None


def _png(dds_path, out, w, h, side):
    s = side / max(w, h)
    tw, th = max(1, round(w * s)), max(1, round(h * s))
    d = os.path.dirname(out)
    r = subprocess.run([wardrobe.TEXCONV, "-nologo", "-y", "-ft", "png", "-f", "R8G8B8A8_UNORM", "-m", "1",
                        "-w", str(tw), "-h", str(th), "-o", d, dds_path], capture_output=True, text=True)
    made = os.path.join(d, os.path.splitext(os.path.basename(dds_path))[0] + ".png")
    if r.returncode or not os.path.isfile(made): return False
    os.replace(made, out); return True


def thumbnail(c, big=256, small=40):
    """(big png, small png) of a costume's DressCode preview picture, or None. Cached in
    WardrobeVII\\thumbs (delete the folder to rebuild)."""
    if c.get("kind") != "dresscode" or not os.path.isfile(c.get("utoc", "")) or not os.path.isfile(wardrobe.TEXCONV): return None
    key = _thumb_key(c)
    a, b, none = (os.path.join(THUMBS, key + x) for x in (".png", "_s.png", ".none"))
    if os.path.isfile(a) and os.path.isfile(b): return a, b
    if os.path.isfile(none): return None
    os.makedirs(THUMBS, exist_ok=True)
    try: t = _preview_texture(c["utoc"])
    except Exception: t = None
    if not t: open(none, "w").close(); return None
    import dds
    w, h, fmt, data = t
    tmp = os.path.join(THUMBS, key + "_src.dds")
    try:
        dds.write(tmp, fmt, [(w, h, data)])
        ok = _png(tmp, a, w, h, big) and _png(tmp, b, w, h, small)
    finally:
        try: os.remove(tmp)
        except OSError: pass
    if not ok: open(none, "w").close(); return None
    return a, b


# ------------------------------------------------------------------ versions
LOADERS = [  # (name, nexus id, how to find it)
    ("Dresscode", 1062, ("uplugin", "Dresscode")),
    ("Reunion Mod Loader (FF7RML)", 1061, ("uplugin", "FF7RML")),
    ("FFVII Rebirth Mesh Patcher", 2217, ("dir", os.path.join("Binaries", "Win64", "FFVII-Rebirth-Mesh-Patcher"))),
    ("BodySliders", 2407, ("dir", os.path.join("Binaries", "Win64", "BodySliders Presets"))),
]


def _vt(v):
    return tuple(int(x) for x in re.findall(r"\d+", v or ""))


def exe_version(path):
    """File version of a Windows exe, or None."""
    try:
        ver = ctypes.windll.version
        n = ver.GetFileVersionInfoSizeW(path, None)
        if not n: return None
        buf = ctypes.create_string_buffer(n)
        ver.GetFileVersionInfoW(path, 0, n, buf)
        p, ln = ctypes.c_void_p(), ctypes.c_uint()
        ver.VerQueryValueW(buf, "\\", ctypes.byref(p), ctypes.byref(ln))
        ms, ls = struct.unpack_from("<II", ctypes.string_at(p.value, ln.value), 8)
        return f"{ms >> 16}.{ms & 0xFFFF}.{ls >> 16}.{ls & 0xFFFF}"
    except Exception:
        return None


def versions(log=lambda s: None):
    """[dict(name, id, url, installed, vortex, status)] for the mod loaders, read from this PC only.
    Newer versions are not looked up online; each row links to its Nexus Mods page instead."""
    vx = {}
    for rec in vortex_index().values():
        if rec["id"] and rec["version"] and _vt(rec["version"]) > _vt(vx.get(rec["id"], "")): vx[rec["id"]] = rec["version"]
    out = []
    for name, mid, (how, where) in LOADERS:
        inst = None; present = False
        if how == "uplugin":
            up = os.path.join(wardrobe.MODS, where, where + ".uplugin")
            present = os.path.isfile(up)
            if present:
                try: inst = json.load(open(up, encoding="utf-8-sig")).get("VersionName")
                except (OSError, ValueError): inst = "?"
        else:
            present = os.path.isdir(os.path.join(END, where))
        r = dict(name=name, id=mid, url=nexus_url(mid), present=present, installed=inst, vortex=vx.get(mid), latest=None)
        r["status"] = "installed" if present else "not installed"
        out.append(r)
    exe = os.path.join(END, "Binaries", "Win64", "ff7rebirth_.exe")
    gv = exe_version(exe) if os.path.isfile(exe) else None
    out.insert(0, dict(name="FF7 Rebirth", id=None, url=None, present=os.path.isfile(exe), installed=gv, vortex=None,
                       latest=None, status="installed" if gv else "not found"))
    d, rml = out[1], out[2]
    if d["present"] and not rml["present"]: d["status"] += "; needs Reunion Mod Loader"
    return out


# ------------------------------------------------------------------ add from a download
def _extract(src, log):
    """Folder holding the download's files: the folder itself, or a new empty folder the
    archive is extracted into (returned second, to delete afterwards)."""
    src = os.path.abspath(src)
    if os.path.isdir(src): return src, None
    low = src.lower()
    tmp = os.path.join(wardrobe.CACHE, "add_" + time.strftime("%Y%m%d_%H%M%S") + "_" + hashlib.md5(src.encode()).hexdigest()[:6])
    shutil.rmtree(tmp, ignore_errors=True); os.makedirs(tmp)
    if low.endswith(wardrobe.ARCHIVES):
        log(f"Extracting {os.path.basename(src)}")
        wardrobe.extract_archive(src, tmp, log)
    elif low.endswith(CONTAINER_EXT):
        base = os.path.splitext(src)[0]
        for e in CONTAINER_EXT:
            if os.path.isfile(base + e): shutil.copy2(base + e, tmp)
    else:
        raise WardrobeError(f"{src} is not a mod: pick a .zip, .rar, .7z, a .utoc / .pak, or a folder")
    return tmp, tmp


def classify(root):
    """What a download holds: dict(kind=dresscode|replacer|remake, items=[...], fomod=bool).
    dresscode items: plugin folders; replacer items: .utoc paths; remake items: .pak paths."""
    fomod = bool(glob.glob(os.path.join(root, "**", "ModuleConfig.xml"), recursive=True))
    plugins = []
    for up in glob.glob(os.path.join(root, "**", "*.uplugin"), recursive=True):
        d = os.path.dirname(up)
        if glob.glob(os.path.join(d, "Content", "Paks", "WindowsNoEditor", "*.utoc")): plugins.append(d)
    if plugins: return dict(kind="dresscode", items=sorted(plugins), fomod=fomod)
    utocs = sorted(glob.glob(os.path.join(root, "**", "*.utoc"), recursive=True))
    if utocs: return dict(kind="replacer", items=utocs, fomod=fomod)
    paks = sorted(glob.glob(os.path.join(root, "**", "*.pak"), recursive=True))
    if paks: return dict(kind="remake", items=paks, fomod=fomod)
    raise WardrobeError("no mod inside: found no .uplugin, .utoc or .pak")


def _options(root, items):
    """Alternative versions in one download: items under different folders that share a
    name (or a FOMOD). Returns the option folders, or [] when everything goes in."""
    folders = sorted({os.path.relpath(os.path.dirname(i), root) for i in items})
    names = [os.path.basename(i).lower() for i in items]
    return folders if len(folders) > 1 and len(set(names)) < len(names) else []


ALL_VERSIONS = "All versions"
SHARED_PAK = re.compile(r"(?i)(?:^|[^a-z])(common|commun|base|core|shared|main|required)(?:[^a-z]|$)")


def _pak_files(path):
    """Asset paths inside a plain Remake .pak, or None when its index can't be read."""
    try:
        import remakemods
        return {n.casefold() for n in remakemods.pak_files(path)}
    except Exception:
        return None


def _stem_tail(name, siblings):
    """What sets one pak's name apart from its siblings, e.g. 'White' in 'Outfit_White_P'."""
    stems = [re.sub(r"(?i)_p$", "", os.path.splitext(os.path.basename(x))[0]) for x in siblings]
    me = re.sub(r"(?i)_p$", "", os.path.splitext(os.path.basename(name))[0])
    pre = os.path.commonprefix(stems); suf = os.path.commonprefix([x[::-1] for x in stems])[::-1]
    tail = me[len(pre):len(me) - len(suf) if suf and len(pre) + len(suf) < len(me) else len(me)]
    return re.sub(r"[^A-Za-z0-9]+", " ", tail).strip() or me


def remake_variants(items):
    """Remake downloads that are one shared .pak plus alternative .pak files in the same folder
    (for example a common pak and three outfit variants). Returns {version name: [paks]}, where each
    version is the shared paks plus one alternative, or {} when the paks are not alternatives.

    Alternatives are paks that replace the same assets as each other; shared paks overlap none.
    When a pak index can't be read, a pak named common/base/core/shared/main is taken as shared."""
    by = {}
    for p in items: by.setdefault(os.path.dirname(p), []).append(p)
    out = {}
    for folder, paks in by.items():
        if len(paks) < 2: continue
        files = {p: _pak_files(p) for p in paks}
        if all(v is not None for v in files.values()):
            alts = [p for p in paks if any(o is not p and files[p] & files[o] for o in paks)]
        else:
            shared_named = [p for p in paks if SHARED_PAK.search(os.path.splitext(os.path.basename(p))[0])]
            alts = [p for p in paks if p not in shared_named] if shared_named else []
        if len(alts) < 2: continue
        shared = [p for p in paks if p not in alts]
        for a in sorted(alts):
            name = _stem_tail(a, alts)
            while name in out: name += "+"
            out[name] = shared + [a]
    return out


def _convert_version(paks, name, physics, log, regions, display=None):
    """Convert one version (its shared paks plus one alternative) from a temporary folder."""
    import tempfile
    tmp = tempfile.mkdtemp(prefix="_version_", dir=wardrobe.CACHE if os.path.isdir(wardrobe.CACHE) else None)
    try:
        for p in paks:
            for ext in (".pak", ".sig", ".utoc", ".ucas"):
                f = os.path.splitext(p)[0] + ext
                if os.path.isfile(f): shutil.copy2(f, tmp)
        return wardrobe.run(tmp, install=True, physics=None if physics else False, name=name,
                            display=(display or name).replace("_", " "), log=log, regions=regions)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _version_name(root, item, stem):
    """A folder-safe name for one version of a multi-version download."""
    rel = os.path.relpath(os.path.dirname(item), root)
    tail = re.sub(r"[^A-Za-z0-9]+", "_", rel.replace(os.sep, "_")).strip("_")
    tail = re.sub(r"(?i)^(fomod_|options?_|versions?_|\d+_)+", "", tail) or "Version"
    return f"{stem}_{tail}"[:60]


def add_mod(src, physics=False, preset=None, pick=None, name=None, log=print, regions=None):
    """Install a downloaded costume. src: .zip/.rar/.7z, a folder, or a .utoc/.pak.
    pick: which option folder (part of its path) when the download holds several versions,
    or ALL_VERSIONS for every one of them (DressCode costumes and Remake conversions each become
    their own costume; outfit replacers are all installed with only the first turned on).
    Returns [installed paths]."""
    root, tmp = _extract(src, log)
    try:
        cl = classify(root)
        items = cl["items"]
        variants = remake_variants(items) if cl["kind"] == "remake" else {}
        if variants:
            return _add_remake_variants(src, variants, pick, physics, name, log, regions)
        if pick == ALL_VERSIONS:
            return _add_all_versions(src, root, cl, physics, preset, name, log, regions)
        if pick:
            items = [i for i in items if pick.lower() in os.path.relpath(i, root).lower()]
            if not items: raise WardrobeError(f"nothing in the download matches {pick!r}")
        else:
            opts = _options(root, items) or ([os.path.relpath(os.path.dirname(i), root) for i in items]
                                             if cl["fomod"] and len(items) > 1 else [])
            if opts: raise Options("this download holds several versions; pick one", [ALL_VERSIONS] + opts)
        if cl["kind"] == "remake":
            log("This is an FF7 Remake mod: converting it for Rebirth")
            res = wardrobe.run(src, install=True, physics=None if physics else False, name=name, log=log, regions=regions)
            return [res.get("installed") or res["mod"]]
        stem = name or wardrobe.default_name(src, None)
        done = []
        if cl["kind"] == "dresscode":
            for d in items:
                n = [os.path.splitext(f)[0] for f in os.listdir(d) if f.lower().endswith(".uplugin")][0]
                done.append(_place_folder(d, os.path.join(wardrobe.MODS, n), n, src, log))
        else:
            dst = os.path.join(PAKS_MODS, stem)
            done.append(_place_files(items, dst, stem, src, log))
    finally:
        if tmp: shutil.rmtree(tmp, ignore_errors=True)
    _after_add(done, physics, preset, log, regions)
    return done


def _add_remake_variants(src, variants, pick, physics, name, log, regions):
    """Convert a Remake download made of shared paks plus alternatives: one version, or all of them."""
    if not pick:
        raise Options("this download holds several versions; pick one", [ALL_VERSIONS] + list(variants))
    if pick == ALL_VERSIONS:
        todo = list(variants.items())
    else:
        todo = [(k, v) for k, v in variants.items() if k.casefold() == pick.casefold()] or \
               [(k, v) for k, v in variants.items() if pick.casefold() in k.casefold()]
        if not todo: raise WardrobeError(f"nothing in the download matches {pick!r}")
    stem = name or wardrobe.default_name(src, None)
    log(f"This is an FF7 Remake mod with {len(variants)} versions: converting "
        + ("all of them" if len(todo) > 1 else todo[0][0]) + " for Rebirth")
    done, failed = [], []
    for k, (vname, paks) in enumerate(todo, 1):
        cname = f"{stem}_{re.sub(r'[^A-Za-z0-9]+', '_', vname).strip('_')}"[:60] if len(variants) > 1 else stem
        if len(todo) > 1: log(f"[{k}/{len(todo)}] {vname}")
        try:
            res = _convert_version(paks, cname, physics, lambda s: log("  " + s) if len(todo) > 1 else log(s), regions)
            done.append(res.get("installed") or res["mod"])
        except WardrobeError as e:
            log(f"  Error: {e}"); failed.append(vname)
    if not done: raise WardrobeError("no version could be converted")
    if len(todo) > 1:
        log(f"Converted {len(done)} version{'s' if len(done) != 1 else ''}" + (f"; {len(failed)} failed" if failed else ""))
    return done


def _add_all_versions(src, root, cl, physics, preset, name, log, regions):
    """Every version in a multi-version download, each as its own costume."""
    stem = name or wardrobe.default_name(src, None)
    groups = {}
    for it in cl["items"]:
        groups.setdefault(os.path.dirname(it) if cl["kind"] != "dresscode" else it, []).append(it)
    done, failed = [], []
    for k, (folder, items) in enumerate(sorted(groups.items()), 1):
        vname = _version_name(root, items[0] if cl["kind"] != "dresscode" else os.path.join(folder, "x"), stem)
        log(f"[{k}/{len(groups)}] {os.path.relpath(folder, root)}")
        try:
            if cl["kind"] == "remake":
                res = wardrobe.run(folder, install=True, physics=None if physics else False, name=vname,
                                   display=vname.replace("_", " "), log=lambda s: log("  " + s), regions=regions)
                done.append(res.get("installed") or res["mod"])
            elif cl["kind"] == "dresscode":
                n = [os.path.splitext(f)[0] for f in os.listdir(folder) if f.lower().endswith(".uplugin")][0]
                dst = os.path.join(wardrobe.MODS, n)
                if any(_norm(dst) == _norm(d) for d in done):
                    log(f"  {n} is the same DressCode costume as an earlier version; installed turned off")
                    dst = os.path.join(DIS_MODS, vname)
                    done.append(_place_folder(folder, dst, vname, src, log))
                else:
                    done.append(_place_folder(folder, dst, n, src, log))
            else:
                dst = os.path.join(PAKS_MODS, vname)
                path = _place_files(items, dst, vname, src, log)
                if done:                                   # replacers of one outfit: only the first is on
                    path = set_enabled(path, False, log=lambda s: log("  " + s))
                    log("  installed turned off (it replaces the same outfit as the first version)")
                done.append(path)
        except WardrobeError as e:
            log(f"  Error: {e}"); failed.append(folder)
    if not done: raise WardrobeError("no version could be installed")
    on = [p for p in done if not _under(p, DISABLED)]
    if cl["kind"] != "remake": _after_add(on, physics, preset, log, regions)
    log(f"Installed {len(done)} version{'s' if len(done) != 1 else ''}" + (f"; {len(failed)} failed" if failed else ""))
    return done


def _guard(dst):
    if os.path.isfile(os.path.join(dst, VORTEX_MARK)) or vortex_of(dst):
        raise WardrobeError(f"{dst} is installed by Vortex; update or remove it in Vortex instead (nothing was changed)")
    low = os.path.basename(dst).lower()
    if low in {t.lower() for t in wardrobe.templates(quick=True).values()} | {"dresscode", "ff7rml"}:
        raise WardrobeError(f"{os.path.basename(dst)} is a template or a mod loader; not replacing it")


def _backup_existing(dst, n, log):
    if not os.path.exists(dst): return None
    _unlocked(glob.glob(os.path.join(dst, "**", "*.u*"), recursive=True))
    bk = os.path.join(wardrobe.BACKUPS, f"{n}_before_add_{time.strftime('%Y%m%d_%H%M%S')}")
    shutil.copytree(dst, bk); shutil.rmtree(dst)
    log(f"Backed up the installed {n} to {bk}")
    return bk


def _record(n, dst, src, bk):
    m = wardrobe.manifest(); key = f"{n} (added)"; prev = m.get(key, {})
    m[key] = dict(path=dst, kind="added", label=n, game="Rebirth", source=os.path.abspath(src),
                  time=time.strftime("%Y-%m-%d %H:%M"), backup=bk or prev.get("backup"),
                  first_install=prev.get("first_install", not bk))
    wardrobe._save_manifest(m)


def _place_folder(d, dst, n, src, log):
    _guard(dst)
    if _mirror(dst, False) and os.path.exists(_mirror(dst, False)):
        raise WardrobeError(f"{n} is installed but turned off; turn it on or remove it first")
    bk = _backup_existing(dst, n, log)
    shutil.copytree(d, dst, ignore=shutil.ignore_patterns(VORTEX_MARK, "fomod"))
    _record(n, dst, src, bk)
    log(f"Installed {n} to {dst}")
    return dst


def _place_files(utocs, dst, n, src, log):
    _guard(dst)
    bk = _backup_existing(dst, n, log)
    os.makedirs(dst)
    for u in utocs:
        base = u[:-5]
        for e in CONTAINER_EXT:
            if os.path.isfile(base + e): shutil.copy2(base + e, dst)
    _record(n, dst, src, bk)
    log(f"Installed {n} to {dst}")
    return dst


def _after_add(paths, physics, preset, log, regions=None):
    """Update to 1.005 if needed, then body physics and preset, for what add_mod just installed."""
    cands = wardrobe.retrofit_candidates(log)
    mine = [c for c in cands if any(_under(c["utoc"], p) for p in paths)]
    if not mine:
        log("Nothing else to do: it has no costume mesh that needs the 1.005 update or can take body physics.")
        return
    import retrofit as rf
    for c in mine:
        try:
            if c.get("format") == wardrobe.OLD_FORMAT:
                log(f"{c['label']} was made before Rebirth 1.005: updating it")
                wardrobe.update_format(c, log, cands)
            if physics and c["status"] == rf.READY:
                wardrobe.retrofit(c, log, cands, preset=preset, regions=regions)
            elif physics and c["status"] in (rf.HAS, rf.NATIVE):
                log(f"{c['label']}: {c['detail']} (no physics needed)")
                if preset: wardrobe.apply_preset(c, preset, log, cands)
            else:
                if physics: log(f"{c['label']}: physics not added ({c['detail']})")
                if preset and c.get("models") and c.get("character"): wardrobe.apply_preset(c, preset, log, cands)
        except WardrobeError as e:
            log(f"{c['label']}: {e}")
    for c in mine:
        if c.get("conflicts"): log(f"Warning: {c['label']} replaces the same outfit as {', '.join(c['conflicts'])}; "
                                   "only one of them shows in game. Turn one off on the Costumes page.")


# ------------------------------------------------------------------ batch Remake -> Rebirth
def batch_items(folder):
    """Every mod in a folder of downloads: archives, loose .pak files, and subfolders holding .pak files."""
    out = []
    for p in sorted(glob.glob(os.path.join(folder, "*"))):
        if os.path.isfile(p) and p.lower().endswith((".pak",) + wardrobe.ARCHIVES): out.append(p)
        elif os.path.isdir(p) and glob.glob(os.path.join(p, "**", "*.pak"), recursive=True): out.append(p)
    return out


def _already(src):
    """Where a download was converted to before (same file, or a file with the same name), or None."""
    n = os.path.basename(src).lower()
    for rec in wardrobe.installed().values():
        if rec.get("source") and os.path.basename(rec["source"]).lower() == n: return rec["path"]
    for mk in glob.glob(os.path.join(wardrobe.MODS, "*", wardrobe.MARKER)) + glob.glob(os.path.join(DIS_MODS, "*", wardrobe.MARKER)):
        s = wardrobe._marker(os.path.dirname(mk)).get("source")
        if s and os.path.basename(s).lower() == n: return os.path.dirname(mk)
    return None


def convert_folder(folder, install=True, skip_existing=True, physics=None, log=print, out=None):
    """Convert every Remake costume in a folder. Returns (done, skipped, failed) lists of (item, note)."""
    items = batch_items(folder)
    if not items: raise WardrobeError(f"no .pak, .zip, .rar or .7z in {folder}")
    done, skipped, failed = [], [], []
    for k, src in enumerate(items, 1):
        nm = os.path.basename(src)
        log(f"[{k}/{len(items)}] {nm}")
        if skip_existing:
            have = _already(src)
            if have: skipped.append((src, f"already converted ({have})")); log(f"  skipped: already converted ({have})"); continue
        try:
            res = wardrobe.run(src, install=install, physics=physics, out=out or wardrobe.OUT,
                               log=lambda s: log("  " + s))
            done.append((src, res.get("installed") or res["mod"]))
        except WardrobeError as e:
            note = str(e)
            (skipped if "could not tell which character" in note or "no skeletal mesh" in note else failed).append((src, note))
            log(f"  {'skipped' if (src, note) in skipped else 'Error'}: {note}")
        except Exception as e:
            failed.append((src, f"{type(e).__name__}: {e}")); log(f"  Error: {type(e).__name__}: {e}")
    log(f"Done: {len(done)} converted, {len(skipped)} skipped, {len(failed)} failed")
    for src, note in skipped + failed: log(f"  {os.path.basename(src)}: {note}")
    return done, skipped, failed
