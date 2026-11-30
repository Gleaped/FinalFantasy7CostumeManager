"""Body physics + BodySliders support for outfits whose rig has no soft-body chains.

Two parts:
  1. A small shared container (physics/z_WardrobePhysics_P.*) holding each playable
     character's outfit physics assets (BNM) with chest, hips, thigh and belly bodies
     added, at /Game/WardrobeVII/Physics/. It is installed once into
     Paks/~mods/ZZ-WardrobeVII Body Physics.
  2. Per costume: missing Spo -> a_Phy -> b_Phy chains are added, or explicitly selected
     existing chains are refreshed; skin weights are applied around each region, and the
     mesh's physics-asset import is pointed at the matching BNM in the container. BodySliders'
     groups drive those same bones.
"""
import struct, os, sys, re, glob, shutil, functools, hashlib, time, tempfile, uuid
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
_INJECTED_BNM_REGIONS = None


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
    """Install/update the shared physics container as one directory transaction.

    The complete bundle is staged and hash-checked before the live folder is moved. If the
    final directory swap fails, the previous folder is put back. A costume is never allowed
    to commit references before this function has completed successfully.
    """
    dst = os.path.join(game, "End", "Content", "Paks", "~mods", CONTAINER_DIR)
    st = container_status(game)
    if st == "unbundled": raise RuntimeError(f"the physics container is missing from {BUNDLE}")
    if st == "ok": return dst
    parent = os.path.dirname(dst)
    os.makedirs(parent, exist_ok=True)
    stage = os.path.join(parent, ".wardrobe-physics-stage-" + uuid.uuid4().hex)
    displaced = os.path.join(parent, ".wardrobe-physics-old-" + uuid.uuid4().hex)
    had_old = os.path.isdir(dst)
    try:
        shutil.copytree(BUNDLE, stage, ignore=shutil.ignore_patterns("__pycache__"))
        for ext in (".pak", ".ucas", ".utoc"):
            src = os.path.join(BUNDLE, BASE + ext)
            staged = os.path.join(stage, BASE + ext)
            if not os.path.isfile(staged) or _sha(src) != _sha(staged):
                raise RuntimeError(f"staged shared physics file failed SHA-256 verification: {BASE + ext}")
        if had_old:
            os.makedirs(backups, exist_ok=True)
            bk = os.path.join(backups, f"bodyphysics_before_update_{time.strftime('%Y%m%d_%H%M%S')}")
            if os.path.exists(bk): bk += "_" + uuid.uuid4().hex[:8]
            shutil.copytree(dst, bk)
            log(f"Backed up the previous shared physics container to {bk}")
            os.replace(dst, displaced)
        try:
            os.replace(stage, dst)
        except Exception:
            if had_old and os.path.isdir(displaced) and not os.path.exists(dst):
                os.replace(displaced, dst)
            raise
        if os.path.isdir(displaced): shutil.rmtree(displaced, ignore_errors=True)
    finally:
        if os.path.isdir(stage): shutil.rmtree(stage, ignore_errors=True)
        if os.path.isdir(displaced):
            # This should only remain if the new folder committed and cleanup was interrupted.
            if os.path.isdir(dst): shutil.rmtree(displaced, ignore_errors=True)
    log(f"Installed/updated the verified body physics container at {dst}")
    return dst


def mesh_export(raw):
    """Index of the mesh export. Converted mods keep it first; vanilla meshes and most
    replacers put EndCharacterConditionUserData before it, so take the largest export."""
    sizes = [e["size"] for e in zen.ZenPackage(raw).exports]
    return sizes.index(max(sizes))


def _edit_mesh(data, log, regions=None, overwrite_regions=(), preserve_regions=()):
    k = mesh_export(data)
    z, pay = export_payload(data, k); m = modmesh.parse(pay); build.split_template(m, pay)
    names = list(z.names)
    if not inject.inject_mesh(m, names, log=lambda s: log("  " + s.strip()), regions=regions,
                              overwrite_regions=overwrite_regions, preserve_regions=preserve_regions): return data
    import pkgedit
    return splice_export(pkgedit.rewrite(data, names=names), build.serialise(m), k)


def _has_chain(raw, regions=None):
    """True when the rig has every chain it can take (a region whose parent bone the rig
    lacks is skipped, so it does not count)."""
    z, pay = export_payload(raw, mesh_export(raw))
    return not inject.addable_regions(modmesh.parse(pay), z.names, regions)


def _can_chain(raw, log=None, package_name=None):
    """True only when a parseable skeletal mesh has, or can accept, body chains.

    Some exports reference the same BNM as a character but are not skeletal meshes
    (weapons, props, helper assets), and some mesh layouts are not supported by this
    version of modmesh. Neither case should abort a full costume retrofit.
    """
    try:
        z, pay = export_payload(raw, mesh_export(raw))
        m = modmesh.parse(pay)
        have = {b["name"] for b in inject.bone_list(m, z.names)}
        return (any(v in have for v in inject.MARKERS.values())
                or bool(inject.addable_regions(m, z.names)))
    except (ValueError, AssertionError, IndexError, KeyError, struct.error) as exc:
        if log:
            label = package_name or "unidentified export"
            log(f"  {label} is not a supported skeletal mesh ({exc}); skipped")
        return False


def _is_mesh(raw):
    try:
        z, pay = export_payload(raw, mesh_export(raw)); modmesh.parse(pay); return True
    except Exception:
        return False


def _bundled_injected_regions():
    """Map each bundled BNM leaf to the regions Wardrobe VII added to that asset."""
    global _INJECTED_BNM_REGIONS
    if _INJECTED_BNM_REGIONS is not None: return _INJECTED_BNM_REGIONS
    u = os.path.join(BUNDLE, BASE + ".utoc")
    if not os.path.isfile(u): raise RuntimeError(f"the bundled physics container is missing: {u}")
    toc = iostore.Toc(u)
    found = {}
    try:
        for p in rename.read_packages(toc).values():
            if not p["name"].endswith("_BNM"): continue
            raw = toc.read(p["chunk"])
            found[p["name"].rsplit("/", 1)[-1]] = inject.bnm_injected_regions(raw)
    finally:
        toc.close()
    _INJECTED_BNM_REGIONS = found
    return found


def _overwrite_regions(mode, hit, regions=None):
    """Existing regions eligible for replacement; missing selected regions are still added."""
    selected = set(inject.REGION_KEYS if regions is None else regions)
    if mode in ("missing", "all", "body"):
        return inject.overwrite_region_keys(mode, selected)
    if mode == "wardrobe":
        bundled = _bundled_injected_regions()
        owned = set()
        for path, leaf in hit.items():
            if path.casefold().startswith("/game/wardrobevii/physics/"):
                owned.update(bundled.get(leaf, ()))
        return inject.overwrite_region_keys(mode, selected, owned)
    return inject.overwrite_region_keys(mode, selected)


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


def inject_container(u, meshes, out_dir, base, log=print, container_name=None, regions=None, overwrite="missing"):
    """Write out_dir/base.utoc+.ucas: the container `u` with physics chains added to `meshes`
    (lower-cased package names) and their physics asset pointed at the injected BNM.
    Returns the written .utoc, or None when no listed mesh uses a supported BNM."""
    if overwrite == "body":
        selected = inject.REGION_KEYS if regions is None else regions
        regions = tuple(sorted(inject.overwrite_region_keys("body", selected)))
        if not regions: return None
    toc = iostore.Toc(u)
    try:
        pk = rename.read_packages(toc)
        mp, xi, todo, replace_by_mesh = {}, {}, set(), {}
        for p in pk.values():
            raw = toc.read(p["chunk"])
            hit = bnm_refs(raw)
            if not hit: continue
            # every mesh pointing at the physics asset gets bones too, not only the listed
            # ones: the rename repoints them all (e.g. a mod's _Condition variant)
            # Validate the export before parsing it, even when its package name is in
            # the costume mesh list. Props/helper exports must not abort the full retrofit.
            if not _is_mesh(raw):
                log(f"  {p['name'].rsplit('/', 1)[-1]} is not a supported skeletal mesh; skipped")
                continue
            # Every valid mesh pointing at the physics asset gets bones too, not only
            # explicitly listed meshes (e.g. a mod's _Condition variant).
            if not _can_chain(raw, log=log, package_name=p["name"]):
                log(f"  {p['name'].rsplit('/', 1)[-1]} has no compatible body rig; left unchanged")
                continue
            stale = {old: nm for old, nm in hit.items() if old != LEAF[nm]}
            replace = _overwrite_regions(overwrite, hit, regions)
            if not stale and _has_chain(raw, regions) and not replace: continue
            for old, nm in stale.items():
                mp[old.lower()] = LEAF[nm]
                xi[cityhash.object_id(old, nm)] = cityhash.object_id(LEAF[nm], nm)
            todo.add(p["name"].lower())
            replace_by_mesh[p["name"].lower()] = replace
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
                                        post_edit={k: functools.partial(_edit_mesh, log=log, regions=regions,
                                                                       overwrite_regions=replace_by_mesh.get(k, ()),
                                                                       preserve_regions=("chest",) if overwrite == "body" else ())
                                                   for k in todo})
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


def apply(mod_dir, log=print, regions=None, overwrite="missing"):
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
    w = inject_container(u, meshes, tmp, base, log, regions=regions, overwrite=overwrite)
    if w is None:
        log("Body physics: nothing to add (unsupported character, or already up to date)"); return False
    for e in (".ucas", ".utoc"): shutil.copy2(os.path.join(tmp, base + e), src)
    shutil.rmtree(tmp, ignore_errors=True)
    which = ", ".join(inject.REGION_NAMES[k].lower() for k in (regions or inject.REGION_KEYS))
    log(f"Body physics: added ({which} where the rig allows)")
    return True
