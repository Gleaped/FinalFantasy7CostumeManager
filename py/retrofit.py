"""Physics retrofit: add body physics (chest, hips, thighs, belly) to costumes that are already in Rebirth, without
converting anything or changing which character or outfit slot they use.

Two kinds of costume are found, and both are patched in place, so DressCode lists each
costume once:
  * DressCode mods (End\\Mods\\<X>)
  * Mesh replacers in Paks\\~mods (a /Game/... standard-outfit mesh)
The whole mod folder is copied to the backups folder first, then its .utoc/.ucas are
replaced by ones with physics bones added. Each file is deleted before the new one is
written, so a Vortex hardlink is broken instead of written through into Vortex's staging
copy. Removing the physics puts the backed-up files back.

Only meshes stored the way mods store them (one LOD, inline) can be edited. Vanilla
meshes stream six LODs from a .ubulk and are reported as not supported yet.

Game-version format: every scanned mod also gets a `format` (meshformat.OLD for costumes
built before Rebirth 1.005, which crash the current game). update_format() converts one in
place, the same way: container files backed up first, then replaced.

Scan results are cached per container (by file size and date) in scan_cache.json, so only
new or changed mods are read again.

BodySliders presets are applied by writing BodySliders' own per-outfit file
(BodySliders Presets\\_characters\\<mesh path>.json), which it loads when that outfit
appears. The preset files themselves are only read.
"""
import os, re, glob, json, shutil, time, tempfile
import convert                                   # sets up the Mesh Patcher lib path
from convert import iostore, rename
import physics
import meshformat as mf

PC = {"PC0000": "Cloud", "PC0001": "Barret", "PC0002": "Tifa", "PC0003": "Aerith", "PC0004": "Red XIII",
      "PC0005": "Yuffie", "PC0006": "Cait Sith", "PC0007": "Vincent", "PC0008": "Cid"}
# The bundled physics target table is the authoritative list of supported player rigs.
# Populate IDs not in the original hard-coded roster (currently Zack and Sephiroth).
for _target in physics.TARGETS:
    _m = re.search(r"/(PC\d{4})_\d\d_([A-Za-z0-9]+)_", _target)
    if _m:
        PC.setdefault(_m.group(1), _m.group(2))
SKIP_MODS = {"dresscode", "ff7rml", "ff7rmodmenu", "ff7rmodtoolsapi", "partymodmenu"}
BNM_RE = re.compile(rb"/Game/(?:[A-Za-z0-9_]+/)+?(PC\d{4})_\d\d[A-Za-z0-9_]*_BNM")
VANILLA_MESH = re.compile(r"^/Game/Character/Player/PC\d{4}_\d\d_[A-Za-z0-9]+_[A-Za-z0-9_]+/Model/PC\d{4}_\d\d[A-Za-z0-9_]*$")
MARKER_BYTES = {k: v.encode() for k, v in physics.inject.MARKERS.items()}

SCAN_VERSION = 11                                 # 11: physics references kept for the stability check
READY, HAS, NATIVE, UNSUPPORTED, STREAMED, NOPHYS, DONE = (
    "ready", "has physics", "native", "unsupported", "vanilla LODs", "no physics", "retrofitted")


WHY = {   # outfit physics we can't extend, and why (shown in the Notes column)
    "PC0005_01": "Moogle outfit physics use a newer format the tool can't edit yet",
    "PC0000_06": "Soldier disguise: the game splits its physics in two files the mesh doesn't name",
    "PC0000_08": "Soldier disguise: the game splits its physics in two files the mesh doesn't name",
    "PC0003_05": "Soldier disguise: the game splits its physics in two files the mesh doesn't name",
    "PC0003_06": "Soldier disguise: the game splits its physics in two files the mesh doesn't name",
}


def _head(toc, i, blocks=4):
    """The first few 64 KB blocks of chunk i: enough for the zen header and name table."""
    offset, length = toc.offlen[i]
    b, out, rem = offset // toc.block_size, bytearray(), min(length, blocks * toc.block_size)
    while rem > 0:
        pos, csize, usize, method = toc.blocks[b]
        toc.ucas.seek(pos); raw = toc.ucas.read(csize)
        name = toc.methods[method].lower() if 0 < method < len(toc.methods) else ""
        out += raw[:usize] if method == 0 else iostore.oodle_decompress(raw, usize) if name == "oodle" \
            else __import__("zlib").decompress(raw)[:usize]
        rem -= usize; b += 1
    return bytes(out)


def _has_bulk(toc, pid):
    return any(toc.chunk_ids[i][11] in (3, 4) and int.from_bytes(toc.chunk_ids[i][:8], "little") == pid
               for i in range(toc.n))


def mesh_status(toc, pid, p):
    """(status, primary character, detail, detected characters) of one mesh package."""
    h = _head(toc, p["chunk"])
    hits = BNM_RE.findall(h)
    characters = sorted({PC[hit.decode()] for hit in hits if hit.decode() in PC}, key=str.casefold)
    char = characters[0] if characters else None
    if any(hit.decode() in physics.EXCLUDED_IDS for hit in hits):
        return UNSUPPORTED, char, "body physics isn't offered for this character", characters
    have = [k for k, b in MARKER_BYTES.items() if b in h]
    if len(have) == len(MARKER_BYTES): return HAS, char, "already has body physics", characters
    if physics.bnm_refs(h):
        if _has_bulk(toc, pid):
            return STREAMED, char, "vanilla-style mesh with streamed LODs (not supported yet)", characters
        miss = [physics.inject.REGION_NAMES[k].lower() for k in MARKER_BYTES if k not in have]
        return READY, char, "physics can be added (" + ", ".join(miss) + ")", characters
    if have:
        return HAS, char, "has its own " + ", ".join(physics.inject.REGION_NAMES[k].lower() for k in have) + " physics", characters
    if hits:
        leaf = re.search(rb"PC\d{4}_\d\d[A-Za-z0-9_]*_BNM", h).group().decode()
        return UNSUPPORTED, char, WHY.get(leaf[:9], f"uses {leaf}, which the physics container does not cover"), characters
    return NOPHYS, None, "no physics asset found", characters


ANY_BNM_RE = re.compile(rb"/Game/(?:[A-Za-z0-9_]+/)+[A-Za-z0-9_]*_BNM")


def _physics_refs(toc, listed):
    """Every physics-asset path the costume's meshes name (for the stability check)."""
    refs = set()
    for _pid, p in listed:
        try: refs.update(m.decode() for m in ANY_BNM_RE.findall(_head(toc, p["chunk"])))
        except Exception: continue
    return sorted(refs)


def physics_refs(utoc):
    """Physics references of an installed costume container, read now (not from the scan cache)."""
    toc = iostore.Toc(utoc)
    try:
        pk = rename.read_packages(toc)
        meshes = physics.costume_meshes(toc, pk)
        listed = [(pid, p) for pid, p in pk.items()
                  if p["name"].lower() in meshes or VANILLA_MESH.match(p["name"])]
        return _physics_refs(toc, listed)
    finally:
        toc.close()


def _summary(rows):
    order = [READY, STREAMED, UNSUPPORTED, HAS, NATIVE, NOPHYS]
    rows.sort(key=lambda r: order.index(r[0]))
    return rows[0][:3] if rows else (NOPHYS, None, "no mesh found")


def _scan_dresscode(d, made=False):
    us = glob.glob(os.path.join(d, "Content", "Paks", "WindowsNoEditor", "*.utoc"))
    if not us: return None
    name = os.path.basename(d)
    toc = iostore.Toc(us[0])
    try:
        fmt = mf.container_format(toc)
        pk = rename.read_packages(toc)
        meshes = physics.costume_meshes(toc, pk)
        listed = [(pid, p) for pid, p in pk.items() if p["name"].lower() in meshes]
        rows = [mesh_status(toc, pid, p) for pid, p in listed]
        refs = _physics_refs(toc, listed)
    finally:
        toc.close()
    if not meshes:
        if fmt != mf.OLD: return None
        rows = [(NOPHYS, None, "not a costume (no outfit list)", [])]
    st, char, detail = _summary(rows)
    char = char or next((r[1] for r in rows if r[1]), None)
    characters = sorted({name for r in rows for name in r[3]}, key=str.casefold)
    if made:                                 # converted by this tool: its own record names the character
        try: mk = json.load(open(os.path.join(d, "wardrobe.json"), encoding="utf-8"))
        except (OSError, ValueError): mk = {}
        char = mk.get("character") or char
        detail = "converted by Wardrobe VII" + (f"; {detail}" if detail else "")
    return dict(kind="dresscode", name=name, label=name, path=d, utoc=us[0], status=st, character=char,
                characters=characters, detail=detail, meshes=sorted(meshes),
                models=sorted(p["name"] for _, p in listed), format=fmt, made=made, physics_refs=refs)


def _label(u):
    folder = os.path.basename(os.path.dirname(u))
    label = re.sub(r"^[A-Z]{3}-", "", folder)
    return re.sub(r"[\s-]+\d[\d.]*\s.*$", "", label).strip() or folder          # drop Vortex's version/date tail


def _scan_replacer(u):
    toc = iostore.Toc(u)
    try:
        fmt = mf.container_format(toc)
        pk = rename.read_packages(toc)
        hits = {pid: p for pid, p in pk.items() if VANILLA_MESH.match(p["name"])}
        rows = [mesh_status(toc, pid, p) for pid, p in hits.items()]
        refs = _physics_refs(toc, hits.items())
    finally:
        toc.close()
    if not hits:
        if fmt != mf.OLD: return None
        rows = [(NOPHYS, None, "not an outfit replacer", [])]
    stem = os.path.basename(u)[:-5]
    st, char, detail = _summary(rows)
    char = char or next((r[1] for r in rows if r[1]), None)
    characters = sorted({name for r in rows for name in r[3]}, key=str.casefold)
    return dict(kind="replacer", name=stem, label=f"{_label(u)} ({stem})", path=os.path.dirname(u), utoc=u,
                status=st, character=char, characters=characters, detail=detail,
                meshes=sorted(p["name"].lower() for p in hits.values()),
                models=sorted(p["name"] for p in hits.values()), format=fmt, physics_refs=refs)


def _sig(u):
    out = []
    for f in (u, u[:-5] + ".ucas"):
        try: st = os.stat(f); out += [st.st_size, int(st.st_mtime)]
        except OSError: out += [0, 0]
    return out


def _load_cache(path):
    try:
        with open(path, encoding="utf-8") as f:
            c = json.load(f)
        mods = c["mods"]
        if c.get("v") == SCAN_VERSION:
            return mods
        if c.get("v") in (9, 10):                 # still valid; physics_refs is read again on demand
            for entry in mods.values():
                candidate = entry.get("c") if isinstance(entry, dict) else None
                if isinstance(candidate, dict) and "characters" not in candidate:
                    character = candidate.get("character")
                    candidate["characters"] = [character] if character else []
            return mods
        return {}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def candidates(game, templates=(), log=lambda s: None, done=(), updated=(), cache=None, disabled=None):
    """Every installed costume, with whether body physics can be retrofitted onto it and its
    game-version format. Mods that are not costumes are listed only when they need the 1.005
    update. done / updated: .utoc paths this tool already added physics to / updated in place
    (from its manifest). cache: scan_cache.json path (None = read everything).
    disabled: the folder costumes turned off in Wardrobe VII are moved to (its Mods and ~mods
    are listed too, with enabled=False)."""
    done = {os.path.normcase(x) for x in done}
    updated = {os.path.normcase(x) for x in updated}
    mods = os.path.join(game, "End", "Mods")
    paks_mods = os.path.join(game, "End", "Content", "Paks", "~mods")
    skip = SKIP_MODS | {t.lower() for t in templates}
    old = _load_cache(cache) if cache else {}
    new, out, n_read = {}, [], 0

    def one(u, scan, fallback=None, enabled=True):
        nonlocal n_read
        key, sig = os.path.normcase(u), _sig(u)
        hit = old.get(key)
        if hit and hit.get("sig") == sig:
            c = hit.get("c")
        else:
            n_read += 1
            if n_read == 1: log("Reading new or changed mods...")
            try:
                c = scan()
            except Exception as e:
                log(f"Skipped {u}: {type(e).__name__}: {e}")
                c = fallback(e) if fallback else None
        new[key] = dict(sig=sig, c=c)
        if c:
            c = dict(c)
            if key in done:
                if c["status"] == READY:                     # added by an earlier version: more regions can go on
                    c["detail"] = "physics added earlier; " + c["detail"].replace("physics can be added", "can add")
                else:
                    c["status"], c["detail"] = DONE, "physics added (original backed up)"
            c["updated"] = key in updated
            c["enabled"] = enabled
            out.append(c)

    roots = [(mods, paks_mods, True)]
    if disabled: roots.append((os.path.join(disabled, "Mods"), os.path.join(disabled, "~mods"), False))
    for mods, paks_mods, on in roots:
        for d in sorted(glob.glob(os.path.join(mods, "*"))):
            n = os.path.basename(d)
            if not os.path.isdir(d) or n.lower() in skip or n.lower().endswith("_integrade"): continue
            made = os.path.isfile(os.path.join(d, "wardrobe.json"))                # converted by this tool
            us = glob.glob(os.path.join(d, "Content", "Paks", "WindowsNoEditor", "*.utoc"))
            if not us: continue
            one(us[0], lambda d=d, made=made: _scan_dresscode(d, made),
                lambda e, d=d, n=n, u=us[0]: dict(kind="dresscode", name=n, label=n, path=d, utoc=u, status=NOPHYS,
                                                   character=None, detail=f"could not read ({type(e).__name__})",
                                                   meshes=[], models=[], format=mf.ERR), on)
        for u in sorted(glob.glob(os.path.join(paks_mods, "**", "*.utoc"), recursive=True)):
            folder = os.path.relpath(u, paks_mods).split(os.sep)[0]
            if folder.startswith(("ZZ-", "ZZZ-")): continue                     # shared physics containers
            one(u, lambda u=u: _scan_replacer(u), None, on)
    if cache:
        try:
            with open(cache, "w", encoding="utf-8") as f: json.dump(dict(v=SCAN_VERSION, mods=new), f)
        except OSError: pass
    if n_read: log(f"Read {n_read} mod{'s' if n_read != 1 else ''}; the rest came from the scan cache.")
    return out


# ------------------------------------------------------------------ in-place retrofit
def _replace_file(src, dst):
    """Copy src over dst without writing through a hardlink (Vortex deploys mods as hardlinks
    into its staging folder; writing into one would change Vortex's copy too)."""
    if os.path.lexists(dst): os.remove(dst)
    shutil.copyfile(src, dst)


LOCKED = "is in use. Close the game (and let Vortex finish deploying), then try again; nothing was changed"


def _check_unlocked(files):
    for f in files:
        if os.path.exists(f):
            try: open(f, "r+b").close()
            except PermissionError: raise RuntimeError(f"{f} {LOCKED}") from None


def _replace_all(pairs):
    """Commit a set of container files transactionally.

    New bytes are staged beside each destination and checked before any destination is
    replaced. If a later os.replace fails, every destination already swapped is restored
    from a same-directory rollback copy. This avoids a .utoc/.ucas mismatch on failure.
    """
    _check_unlocked([d for _, d in pairs])
    staged, rollback, committed = [], {}, []
    try:
        for src, dst in pairs:
            parent = os.path.dirname(dst) or "."
            fd, tmp = tempfile.mkstemp(prefix=".wardrobe-stage-", dir=parent)
            os.close(fd)
            shutil.copy2(src, tmp)
            if os.path.getsize(tmp) != os.path.getsize(src):
                raise RuntimeError(f"staged file size check failed for {os.path.basename(dst)}")
            staged.append((tmp, dst))
            if os.path.isfile(dst):
                fd, rb = tempfile.mkstemp(prefix=".wardrobe-rollback-", dir=parent)
                os.close(fd)
                shutil.copy2(dst, rb)
                rollback[dst] = rb
            else:
                rollback[dst] = None
        for tmp, dst in staged:
            os.replace(tmp, dst)
            committed.append(dst)
    except Exception as e:
        failed_dst = locals().get("dst", "container file")
        for dst in reversed(committed):
            rb = rollback.get(dst)
            try:
                if rb and os.path.isfile(rb): os.replace(rb, dst)
                elif os.path.exists(dst): os.remove(dst)
            except OSError:
                pass
        if isinstance(e, PermissionError):
            reason = e.strerror or str(e)
            raise RuntimeError(f"{failed_dst} could not be replaced ({reason}). Close the game; originals remain in the backup") from None
        raise
    finally:
        for tmp, _ in staged:
            try:
                if os.path.exists(tmp): os.remove(tmp)
            except OSError: pass
        for rb in rollback.values():
            try:
                if rb and os.path.exists(rb): os.remove(rb)
            except OSError: pass


def _container_files(utoc):
    base = utoc[:-5]
    return [base + e for e in (".utoc", ".ucas") if os.path.isfile(base + e)]


def _backup_files(folder, files, bk, log):
    for f in files:
        dst = os.path.join(bk, os.path.relpath(f, folder))
        os.makedirs(os.path.dirname(dst), exist_ok=True); shutil.copy2(f, dst)
    log(f"Backup: {bk}")


def update_format(c, out_root, backups, lib, record, log=print, original=None):
    """Convert costume (or mod) `c` from the pre-1.005 mesh layout to the current one, in
    place, with the FFVII Rebirth Mesh Patcher. Its .utoc/.ucas/.pak are copied to the
    backups folder first; the manifest record lets Uninstall put them back."""
    if c.get("format") != mf.OLD:
        raise RuntimeError(f"{c['label']} does not need the 1.005 update (format: {c.get('format') or 'no mesh'})")
    folder, u = c["path"], c["utoc"]
    base = u[:-5]
    files = [base + e for e in (".utoc", ".ucas", ".pak") if os.path.isfile(base + e)]
    _check_unlocked(files)
    if original:
        bk = original                                    # the costume's one original-files backup
    else:
        bk = os.path.join(backups, f"{os.path.basename(folder)}_before_1005_{time.strftime('%Y%m%d_%H%M%S')}")
        log(f"Backing up {c['label']}")
        _backup_files(folder, files, bk, log)
    tmp = os.path.join(out_root, "_1005_tmp_" + re.sub(r"[^A-Za-z0-9_]", "_", c["name"]))
    shutil.rmtree(tmp, ignore_errors=True)
    log(f"Updating {c['label']} to the 1.005 mesh format")
    try:
        if not mf.convert_container(u, tmp, lib, log=lambda s: log("  " + s)):
            raise RuntimeError("the Mesh Patcher found nothing to convert")
        nu = os.path.join(tmp, os.path.basename(u))
        detected = mf.utoc_format(nu)
        if detected != mf.NEW:
            raise RuntimeError(f"the staged copy did not validate as the current 1.005 mesh format (detected {detected!r}); nothing was changed")
        problems = rename.verify(nu)
        if problems:
            raise RuntimeError("the staged current-build container failed package verification: " + "; ".join(map(str, problems[:8])))
        keep = files[:2]                                     # .pak is unchanged and stays as it is
        _replace_all([(os.path.join(tmp, os.path.basename(f)), f) for f in keep])
        rel = [os.path.relpath(f, folder) for f in keep]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    record(format_key(c), dict(path=folder, utoc=u, inplace=True, kind="format", costume=c["name"],
                               label=f"{c['label']} (1.005 update)", character=c.get("character"), backup=bk,
                               files=rel, body_physics=False, first_install=False, shared=[],
                               time=time.strftime("%Y-%m-%d %H:%M")))
    c["format"], c["updated"] = mf.NEW, True
    log(f"Updated {u} in place (restart the game)")
    return u


def format_key(c):
    return f"{c['name']} (1.005 update)"


def restore(rec, log=print):
    """Put back the files a retrofit replaced, from its backup. Returns how many."""
    bk, path = rec.get("backup"), rec["path"]
    if not bk or not os.path.isdir(bk): raise RuntimeError(f"the backup {bk} is missing; nothing to restore from")
    pairs = []
    for rel in rec.get("files", []):
        src = os.path.join(bk, rel)
        if not os.path.isfile(src): raise RuntimeError(f"{src} is missing from the backup")
        pairs.append((src, os.path.join(path, rel)))
    _replace_all(pairs); n = len(pairs)
    log(f"Put back the original files from {bk}")
    return n


def retrofit(c, game, out_root, backups, record, prev=None, log=print, regions=None, overwrite="missing",
             original=None, reset=None):
    """Add body physics to candidate `c` (from candidates()) in place: back up its folder,
    then replace its .utoc/.ucas. prev is the original backup record for earlier retrofits;
    add-only redo restores it, while explicit overwrite modes edit the current patched mesh."""
    if c["status"] == DONE:
        if not prev: raise RuntimeError(f"{c['label']}: physics was added, but the record of it is missing")
        if overwrite == "missing": reset() if reset else restore(prev, log)
    elif c["status"] not in (READY, HAS):
        raise RuntimeError(f"{c['label']}: {c['detail']}")
    folder = c["path"]
    _check_unlocked(_container_files(c["utoc"]))
    if original:
        bk = original                                         # the costume's one original-files backup
    elif prev and prev.get("backup") and os.path.isdir(prev["backup"]):
        bk = prev["backup"]                                   # keep the original, not a patched copy
    else:
        bk = os.path.join(backups, f"{os.path.basename(folder)}_before_physics_{time.strftime('%Y%m%d_%H%M%S')}")
        log(f"Backing up {folder}")
        shutil.copytree(folder, bk, ignore=shutil.ignore_patterns("__folder_managed_by_vortex"))
        log(f"Backup: {bk}")
    u = c["utoc"]; base = os.path.basename(u)[:-5]
    tmp = os.path.join(out_root, "_physics_tmp_" + re.sub(r"[^A-Za-z0-9_]", "_", c["name"]))
    log(f"{'Updating' if overwrite != 'missing' else 'Adding'} physics bones in {c['label']}")
    try:
        w = physics.inject_container(u, set(c["meshes"]), tmp, base, log, regions=regions,
                                     overwrite=overwrite)
        if w is None:
            if overwrite == "wardrobe":
                raise RuntimeError("no selected Wardrobe VII-injected chains or missing chains were found; no costume files changed")
            if c["status"] == HAS:
                raise RuntimeError("it already has its own chains for every selected region; use Body physics, "
                                   "Replace every supported chain to use Wardrobe VII's chains instead")
            raise RuntimeError("no mesh uses a supported physics asset or needs the selected update")
        detected = mf.utoc_format(w)
        if detected != mf.NEW:
            raise RuntimeError(f"physics output is not in the current 1.005 mesh format (detected {detected!r}); installed files were not changed")
        problems = rename.verify(w)
        if problems:
            raise RuntimeError("physics output failed package verification: " + "; ".join(map(str, problems[:8])))
        # Install/update the shared BNM container BEFORE any costume starts referencing it.
        # A failed dependency copy must never leave the game with dangling physics imports.
        shared_path = physics.ensure_container(game, backups, log)
        cf = _container_files(u)
        _replace_all([(os.path.join(tmp, os.path.basename(f)), f) for f in cf])
        files = [os.path.relpath(f, folder) for f in cf]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    shared = [shared_path]
    record(c["name"], dict(path=folder, utoc=u, inplace=True, kind=c["kind"], label=c["label"],
                           character=c["character"], backup=bk, files=files, body_physics=True,
                           regions=list(regions) if regions is not None else None, overwrite=overwrite,
                           first_install=False, shared=shared, time=time.strftime("%Y-%m-%d %H:%M")))
    log(f"Patched {folder} in place (restart the game)")
    return folder


# ------------------------------------------------------------------ BodySliders presets
def presets_dir(game):
    return os.path.join(game, "End", "Binaries", "Win64", "BodySliders Presets")


def presets(game):
    """{name: path} of Wardrobe VII's six body presets (three per gender; see bodypresets.py)."""
    import bodypresets
    return bodypresets.bundled()


def preset_choices(game, character=None):
    """The three presets for a character's gender, or all six."""
    import bodypresets
    return bodypresets.choices(character)


def pick_preset(game, choice, character):
    """The preset file for `choice` on `character`. A gender-neutral body type ("Natural") picks the
    character's own gender version. None when there is no such preset."""
    import bodypresets
    ps = bodypresets.bundled()
    if choice in ps: return ps[choice]
    g = bodypresets.gender(character)
    return ps.get(f"{g} - {choice}") if g else None


PRESET_ORIGINALS = "BodySliders originals"


def apply_preset(c, game, choice, backups, log=print):
    """Write BodySliders' per-outfit file for every mesh of costume `c`, holding the chosen
    preset. Existing per-outfit files are backed up first. Returns the files written."""
    src = pick_preset(game, choice, c.get("character"))
    if not src: raise RuntimeError(f"no BodySliders preset {choice!r} for {c.get('character') or 'this costume'}")
    data = json.load(open(src, encoding="utf-8-sig"))
    root = os.path.join(presets_dir(game), "_characters")
    out = []
    for model in c.get("models") or []:
        rel = model.strip("/").replace("/", os.sep) + ".json"
        dst = os.path.join(root, rel)
        bk = os.path.join(backups, PRESET_ORIGINALS, rel)
        if os.path.isfile(dst) and not os.path.isfile(bk):     # only the first time: the outfit's own settings
            os.makedirs(os.path.dirname(bk), exist_ok=True); shutil.copy2(dst, bk)
            log(f"Kept the outfit's original BodySliders settings in {bk}")
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        rec = {"model": model}; rec.update({k: v for k, v in data.items() if k != "model"})
        with open(dst, "w", encoding="utf-8") as f: json.dump(rec, f, indent=2)
        out.append(dst)
    if not out: raise RuntimeError("no mesh found to apply a preset to")
    log(f"BodySliders preset {os.path.basename(src)[:-5]} set for {len(out)} mesh{'es' if len(out) != 1 else ''}")
    return out
