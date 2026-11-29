"""Body physics + BodySliders support for outfits whose rig has no soft-body chains.

Two parts:
  1. A small shared container (physics/z_WardrobePhysics_P.*) holding each playable
     character's outfit physics assets (BNM) with chest, hips, thigh and belly bodies
     added, at /Game/WardrobeVII/Physics/. It is installed once into
     Paks/~mods/ZZ-WardrobeVII Body Physics.
  2. Per costume: the missing Spo -> a_Phy -> b_Phy chains are added to the rig and the
     skin around each region is weighted to them (inject.inject_mesh), and the mesh's
     physics-asset import is pointed at the matching BNM in the container. BodySliders'
     groups drive those same bones.
"""
import os, sys, re, glob, shutil, functools, hashlib, time
HERE = os.path.dirname(os.path.abspath(__file__))
import convert                                   # sets up the Mesh Patcher lib path
from convert import iostore, rename, cityhash, modmesh, build, template_looks, export_payload, splice_export
import inject, zen

ROOT = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(HERE)
BUNDLE = os.path.join(ROOT, "physics")
BASE = "z_WardrobePhysics_P"
CONTAINER_DIR = "ZZ-WardrobeVII Body Physics"
TARGETS = {}
try:                                             # every outfit BNM the bundled container injects
    import json as _json
    TARGETS = _json.load(open(os.path.join(BUNDLE, "targets.json"), encoding="utf-8"))
except (OSError, ValueError):
    pass
# characters the container has a physics asset for, read from its outfit folders (PCxxxx_nn_Name_Look)
CHARACTERS = {m.group(1) for m in (re.search(r"/PC\d+_\d\d_([A-Za-z0-9]+)_", k) for k in TARGETS) if m}
LEAF = {old.split("/")[-1]: new for old, new in TARGETS.items()}    # BNM leaf name -> container path
_BNM_RE = re.compile(rb"/Game/(?:[A-Za-z0-9_]+/)+(" + b"|".join(re.escape(k.encode()) for k in LEAF) + rb")") if LEAF else None


def bnm_refs(raw):
    """Physics-asset paths in a package whose leaf is one the container covers, wherever
    they point (the game's own folder or an earlier injected copy): {path: leaf}."""
    if _BNM_RE is None: return {}
    return {m.group(0).decode(): m.group(1).decode() for m in _BNM_RE.finditer(raw)}


def _sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def container_status(game):
    """'ok' / 'missing' / 'old' (installed copy differs from the bundled one) / 'unbundled'."""
    src = os.path.join(BUNDLE, BASE + ".utoc")
    if not os.path.isfile(src): return "unbundled"
    dst = os.path.join(game, "End", "Content", "Paks", "~mods", CONTAINER_DIR)
    if not os.path.isfile(os.path.join(dst, BASE + ".utoc")): return "missing"
    same = all(os.path.isfile(os.path.join(dst, BASE + e)) and _sha(os.path.join(dst, BASE + e)) == _sha(os.path.join(BUNDLE, BASE + e))
               for e in (".pak", ".ucas", ".utoc"))
    return "ok" if same else "old"


def ensure_container(game, backups, log=print):
    """Install (or update) the shared injected-BNM container. Returns its folder."""
    dst = os.path.join(game, "End", "Content", "Paks", "~mods", CONTAINER_DIR)
    st = container_status(game)
    if st == "unbundled": raise RuntimeError(f"the physics container is missing from {BUNDLE}")
    if st == "ok": return dst
    if st == "old":
        bk = os.path.join(backups, f"bodyphysics_before_update_{time.strftime('%Y%m%d_%H%M%S')}")
        shutil.copytree(dst, bk); log(f"Backed up the older physics container to {bk}")
    os.makedirs(dst, exist_ok=True)
    for e in (".pak", ".ucas", ".utoc"): shutil.copy2(os.path.join(BUNDLE, BASE + e), dst)
    log(f"Installed the body physics container to {dst}")
    return dst


def mesh_export(raw):
    """Index of the mesh export. Converted mods keep it first; vanilla meshes and most
    replacers put EndCharacterConditionUserData before it, so take the largest export."""
    sizes = [e["size"] for e in zen.ZenPackage(raw).exports]
    return sizes.index(max(sizes))


def _edit_mesh(data, log, regions=None):
    k = mesh_export(data)
    z, pay = export_payload(data, k); m = modmesh.parse(pay); build.split_template(m, pay)
    names = list(z.names)
    if not inject.inject_mesh(m, names, log=lambda s: log("  " + s.strip()), regions=regions): return data
    import pkgedit
    return splice_export(pkgedit.rewrite(data, names=names), build.serialise(m), k)


def _has_chain(raw, regions=None):
    """True when the rig has every chain it can take (a region whose parent bone the rig
    lacks is skipped, so it does not count)."""
    z, pay = export_payload(raw, mesh_export(raw))
    return not inject.addable_regions(modmesh.parse(pay), z.names, regions)


def _can_chain(raw):
    """True when the rig already has a chain or can take one. A weapon or prop that
    shares the body's physics asset has neither, and must not be pointed at it."""
    z, pay = export_payload(raw, mesh_export(raw)); m = modmesh.parse(pay)
    have = {b["name"] for b in inject.bone_list(m, z.names)}
    return any(v in have for v in inject.MARKERS.values()) or bool(inject.addable_regions(m, z.names))


def _is_mesh(raw):
    try:
        z, pay = export_payload(raw, mesh_export(raw)); modmesh.parse(pay); return True
    except Exception:
        return False


def data_assets(toc, pk):
    """DressCode character data assets: PDA_ModData_Character, or any package (often
    named after the costume) holding a 'Character Data' array."""
    out = []
    for p in pk.values():
        if p["name"].endswith("/PDA_ModData_Character"):
            out.append(p); continue
        if toc.offlen[p["chunk"]][1] > (1 << 20): continue
        raw = toc.read(p["chunk"])
        if b"Character Data" in raw and b"SkeletalMeshData" in raw: out.append(p)
    return out


def costume_meshes(toc, pk):
    """Lower-cased package names of every mesh a DressCode mod's data assets list."""
    out = set()
    for p in data_assets(toc, pk):
        try: out |= {l[1].lower() for l in template_looks(toc.read(p["chunk"]))}
        except Exception: pass
    return out


def inject_container(u, meshes, out_dir, base, log=print, container_name=None, regions=None):
    """Write out_dir/base.utoc+.ucas: the container `u` with physics chains added to `meshes`
    (lower-cased package names) and their physics asset pointed at the injected BNM.
    Returns the written .utoc, or None when no listed mesh uses a supported BNM."""
    toc = iostore.Toc(u)
    try:
        pk = rename.read_packages(toc)
        mp, xi, todo = {}, {}, set()
        for p in pk.values():
            raw = toc.read(p["chunk"])
            hit = bnm_refs(raw)
            if not hit: continue
            # every mesh pointing at the physics asset gets bones too, not only the listed
            # ones: the rename repoints them all (e.g. a mod's _Condition variant)
            if p["name"].lower() not in meshes and not _is_mesh(raw): continue
            if not _can_chain(raw):                    # a weapon or prop sharing the body's physics asset:
                log(f"  {p['name'].rsplit('/', 1)[-1]} has no body bones (weapon or prop); left as it is")
                continue                               # the rename still repoints it, like the game's own BNM
            stale = {old: nm for old, nm in hit.items() if old != LEAF[nm]}
            if not stale and _has_chain(raw, regions): continue           # already up to date
            for old, nm in stale.items():
                mp[old.lower()] = LEAF[nm]
                xi[cityhash.object_id(old, nm)] = cityhash.object_id(LEAF[nm], nm)
            todo.add(p["name"].lower())
        if not todo: return None
        pathof = {v["name"]: os.path.splitext(toc.paths[v["chunk"]])[0] for v in pk.values()}
        # a mod that ships its own physics asset has that package renamed to the injected
        # BNM path, which the container has no file path for yet: derive it from the mount
        # prefix the other packages use (/Game/X -> <prefix>X)
        pre = next((pth[:-len(n) + 6] for n, pth in pathof.items()
                    if n.startswith("/Game/") and pth.endswith(n[6:])), None)
        def path_for(n):
            if n in pathof: return pathof[n]
            if pre is not None and n.startswith("/Game/"): return pre + n[6:]
            raise RuntimeError(f"can't place {n} in this container (unexpected mount layout).")
        shutil.rmtree(out_dir, ignore_errors=True); os.makedirs(out_dir)
        # A mod that bundles its own copy of a game physics asset at the game's path: the
        # meshes move to the shared physics container's copy (the game's asset plus the body
        # chains), so the bundled copy is dropped instead of being renamed onto the shared
        # one's name, where two packages would claim the same id.
        own = [v["name"] for v in pk.values() if v["name"].lower() in mp]
        if own: log(f"  the mod bundles its own {', '.join(n.rsplit('/', 1)[-1] for n in own)}; "
                    "its meshes now use the shared physics copy")
        orig, orig_refuse = rename.rewrite_chunks, rename._refuse_if_needed
        rename.rewrite_chunks = functools.partial(orig, extra_imports=xi)
        rename._refuse_if_needed = lambda *a: None     # the meshes importing it are repointed
        try:
            w = rename.rename_container(toc, mp, toc.mount, path_for, out_dir, base, quiet=True,
                                        container_name=container_name, drop=own or None,
                                        post_edit={k: functools.partial(_edit_mesh, log=log, regions=regions) for k in todo})
        finally:
            rename.rewrite_chunks, rename._refuse_if_needed = orig, orig_refuse
        gone = {pathof[n] for n in own}
        t2 = iostore.Toc(w)
        try:
            p2 = rename.read_packages(t2)
            bad = sum(1 for p in p2.values() if p["name"].lower() in todo
                      and any(o != LEAF[n] for o, n in bnm_refs(t2.read(p["chunk"])).items()))
            chained = all(_has_chain(t2.read(p["chunk"]), regions) for p in p2.values() if p["name"].lower() in todo)
            same = sorted(x for x in toc.paths.values() if os.path.splitext(x)[0] not in gone) == sorted(t2.paths.values())
        finally:
            t2.close()
        ver = rename.verify(w)
    finally:
        toc.close()
    if not (same and not bad and chained and ver == []):
        shutil.rmtree(out_dir, ignore_errors=True)
        raise RuntimeError(f"body physics check failed (old refs {bad}, chain {chained}, paths {same}, verify {ver})")
    return w


def apply(mod_dir, log=print, regions=None):
    """Add physics chains to a DressCode mod folder, in place. regions: region keys to add
    (default all of chest, hips, thighs, belly). Returns True if changed."""
    us = glob.glob(os.path.join(mod_dir, "Content", "Paks", "WindowsNoEditor", "*.utoc"))
    if not us: raise RuntimeError(f"no container in {mod_dir}")
    u = us[0]; src = os.path.dirname(u); base = os.path.basename(u)[:-5]
    toc = iostore.Toc(u)
    try: meshes = costume_meshes(toc, rename.read_packages(toc))
    finally: toc.close()
    tmp = os.path.join(os.path.dirname(mod_dir.rstrip("\\/")), "_physics_tmp")
    log("Body physics: adding physics bones and pointing the mesh at the matching physics asset")
    w = inject_container(u, meshes, tmp, base, log, regions=regions)
    if w is None:
        log("Body physics: nothing to add (unsupported character, or already up to date)"); return False
    for e in (".ucas", ".utoc"): shutil.copy2(os.path.join(tmp, base + e), src)
    shutil.rmtree(tmp, ignore_errors=True)
    which = ", ".join(inject.REGION_NAMES[k].lower() for k in (regions or inject.REGION_KEYS))
    log(f"Body physics: added ({which} where the rig allows)")
    return True
