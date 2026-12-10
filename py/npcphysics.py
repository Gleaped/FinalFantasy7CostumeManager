"""NPC body physics: tuned breast physics for NPC bodies that outfits borrow (Optional extras).

Some costumes are built on an NPC's body rather than a playable character's: the Aerith FOMOD
outfits and Enhanced NPCs (Elena, NSFW AIO) use Kyrie's body, and a few DressCode costumes and
nude mods use Madam M's. Their physics asset (NP####_##_BNM) is the NPC's own, so the per-costume
physics models (which only target playable characters) can't reach them.

The bundle holds one container per strength for Kyrie and Madam M. Scarlet's v2 BNM is built at
install time from the user's local game container, so no game-derived Scarlet package is shipped.
Installed into Paks/~mods/ZZ-WardrobeVII NPC Physics, the containers replace these NPC physics
assets everywhere in the game. Only the breast chain changes; every other body and value stays as
the game cooked it. tools/build_npc_physics.py rebuilds the bundled legacy assets.

    status(game)                 -> dict(level, state, folder)
    install(game, level, backups, log)
    remove(game, backups, log)
    overridden(game)             -> other mods that ship the same NPC physics assets
    affected(game, log)          -> installed costumes that use these NPC bodies
"""
import glob, hashlib, json, os, re, shutil, sys, time, uuid

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(HERE)
BUNDLE = os.path.join(ROOT, "physics", "npc")
FOLDER = "ZZ-WardrobeVII NPC Physics"
EXTS = (".pak", ".ucas", ".utoc")
SCARLET_EXTS = (".ucas", ".utoc")

LEVELS = (
    dict(id="natural", label="Natural", detail="moves like the Natural Bounce physics model"),
    dict(id="full", label="Full", detail="moves like the Springy Bounce physics model"),
    dict(id="heavy", label="Heavy", detail="moves like the Heavy Bounce physics model"),
)
# The NPC bodies the containers cover: /Game path -> who that body is.
TARGETS = {
    "/Game/Character/NonPlayer/NP0019_00_Kyrie_Standard/Model/NP0019_00_BNM": "Kyrie",
    "/Game/Character/NonPlayer/NP0019_01_Kyrie_Backpack/Model/NP0019_01_BNM": "Kyrie (backpack outfit)",
    "/Game/Character/NonPlayer/NP0013_00_MadamMom_Standard/Model/NP0013_00_BNM": "Madam M",
    "/Game/Character/NonPlayer/NP0032_00_Scarlet_Standard/Model/NP0032_00_BNM": "Scarlet",
}
# NPC bodies not included in the global body-physics option.
NOT_COVERED = ("Nayo", "the Honey Bee Inn girls")
SCARLET_TARGET = "/Game/Character/NonPlayer/NP0032_00_Scarlet_Standard/Model/NP0032_00_BNM"
SCARLET_MANIFEST = "scarlet.json"
_REF_RE = re.compile(rb"/Game/Character/NonPlayer/NP0019_0[01]_Kyrie_[A-Za-z]+/Model/NP0019_0[01]_BNM"
                     rb"|/Game/Character/NonPlayer/NP0013_00_MadamMom_Standard/Model/NP0013_00_BNM"
                     rb"|/Game/Character/NonPlayer/NP0032_00_Scarlet_Standard/Model/NP0032_00_BNM")


def _level(level):
    for lv in LEVELS:
        if level.casefold() in (lv["id"], lv["label"].casefold()): return lv
    raise ValueError(f"unknown NPC physics strength {level!r}; use one of: " + ", ".join(l["label"] for l in LEVELS))


def base_name(level):
    return "z_WardrobeVII_NPCPhysics_" + _level(level)["label"] + "_P"


def scarlet_base_name(level):
    return "z_WardrobeVII_ScarletPhysics_" + _level(level)["label"] + "_P"


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()


def _dst(game):
    return os.path.join(game, "End", "Content", "Paks", "~mods", FOLDER)


def _scarlet_source(game):
    import convert  # noqa: F401
    from convert import iostore, rename
    paks = os.path.join(game, "End", "Content", "Paks")
    for source in sorted(glob.glob(os.path.join(paks, "pakchunk*.utoc"))):
        toc = iostore.Toc(source)
        try:
            if any(package["name"].casefold() == SCARLET_TARGET.casefold()
                   for package in rename.read_packages(toc).values()):
                return source
        finally:
            toc.close()
    raise RuntimeError("could not locate Scarlet's physics asset in the base-game containers")


def _build_scarlet_overlay(source_utoc, level, out_dir):
    """Build a Scarlet-only v2 overlay from the user's own base-game package."""
    import physics
    import convert
    from convert import iostore, rename

    lv = _level(level)
    model_dir = {"natural": "bust_subtle", "full": "bust_medium", "heavy": "bust_strong"}[lv["id"]]
    with open(os.path.join(physics.BUILTIN_MODEL_DIR, model_dir, "model.json"), encoding="utf-8") as stream:
        tuning = json.load(stream)["tuning"]
    physics._check_tuning(tuning, model_dir)
    tuning = json.loads(json.dumps(tuning))
    tuning["fields"].update({"m_WindDrag": {"scale": 0.0, "add": 0.002}, "m_MaxLF": {"scale": 0.0}})

    base = scarlet_base_name(lv["id"])
    source_files = {}
    for extension in (".utoc", ".ucas"):
        stat = os.stat(source_utoc[:-5] + extension)
        source_files[extension] = (stat.st_size, stat.st_mtime_ns)
    toc = iostore.Toc(source_utoc)
    try:
        packages = rename.read_packages(toc)
        package = next((p for p in packages.values()
                        if p["name"].casefold() == SCARLET_TARGET.casefold()), None)
        if package is None:
            raise RuntimeError(f"Scarlet's physics asset is missing from {source_utoc}")
        source_header = convert.conheader.read(toc)
        source_info = convert.conheader.parse(source_header) if source_header else None
        if source_info is None:
            raise RuntimeError(f"cannot read the package store in {source_utoc}")
        source_ids = convert.conheader.package_ids(source_header, source_info)
        pid = int.from_bytes(toc.chunk_ids[package["chunk"]][:8], "little")
        if pid not in source_ids:
            raise RuntimeError(f"package-store entry is missing for {SCARLET_TARGET}")
        store_index = source_ids.index(pid)
        store_offset = source_info["store_off"] + store_index * 32
        record = {
            "kind": "npc_bnm",
            "pid": pid,
            "name": SCARLET_TARGET,
            "chunk": package["chunk"],
            "data": physics._tune_package(toc.read(package["chunk"]), tuning),
            "store": source_header[store_offset:store_offset + 32],
            "dependencies": convert.conheader.imported_packages(
                source_header, source_info, store_index),
        }
        bundle_toc = iostore.Toc(os.path.join(physics.BUNDLE, physics.BASE + ".utoc"))
        try:
            header_template = convert.conheader.read(bundle_toc)
            if not header_template:
                raise RuntimeError("the bundled physics container has no readable package-store header")
            physics._write_cutscene_overlay(
                toc, [record], header_template, out_dir, base,
                "WardrobeVII_ScarletPhysics_" + lv["label"],
            )
        finally:
            bundle_toc.close()
        overlay_toc = iostore.Toc(os.path.join(out_dir, base + ".utoc"))
        try:
            written = next(
                (p for p in rename.read_packages(overlay_toc).values()
                 if p["name"].casefold() == SCARLET_TARGET.casefold()),
                None,
            )
            if written is None or overlay_toc.read(written["chunk"]) != record["data"]:
                raise RuntimeError("generated Scarlet physics overlay did not preserve the tuned asset")
        finally:
            overlay_toc.close()
    finally:
        toc.close()

    current_files = {}
    for extension in (".utoc", ".ucas"):
        stat = os.stat(source_utoc[:-5] + extension)
        current_files[extension] = (stat.st_size, stat.st_mtime_ns)
    if current_files != source_files:
        raise RuntimeError("Scarlet's source container changed while the physics overlay was being built")
    return {
        "source": os.path.abspath(source_utoc),
        "source_files": source_files,
        "outputs": {extension: _sha(os.path.join(out_dir, base + extension)) for extension in SCARLET_EXTS},
    }


def _scarlet_overlay_current(directory, level):
    try:
        with open(os.path.join(directory, SCARLET_MANIFEST), encoding="utf-8") as stream:
            manifest = json.load(stream)
        if manifest.get("version") != 1 or manifest.get("level") != level:
            return False
        source = manifest["source"]
        if set(source["files"]) != {".utoc", ".ucas"}:
            return False
        for extension, stamp in source["files"].items():
            stat = os.stat(source["path"][:-5] + extension)
            if (stat.st_size, stat.st_mtime_ns) != tuple(stamp):
                return False
        base = scarlet_base_name(level)
        return all(
            os.path.isfile(os.path.join(directory, base + extension))
            and _sha(os.path.join(directory, base + extension)) == manifest["outputs"][extension]
            for extension in SCARLET_EXTS
        )
    except (OSError, ValueError, KeyError, TypeError):
        return False


def bundled():
    """True when every strength is present beside the program."""
    return all(os.path.isfile(os.path.join(BUNDLE, lv["id"], base_name(lv["id"]) + e)) for lv in LEVELS for e in EXTS)


def status(game):
    """dict(level=id or None, state='off'|'on'|'modified', folder). 'modified': the folder holds
    something other than exactly one bundled strength (an older build or edited files)."""
    dst = _dst(game)
    out = dict(level=None, state="off", folder=dst)
    if not os.path.isdir(dst): return out
    files = sorted(f for f in os.listdir(dst) if f.lower().endswith(EXTS))
    if not files: return out
    for lv in LEVELS:
        bases = (base_name(lv["id"]), scarlet_base_name(lv["id"]))
        expected = sorted(
            [bases[0] + extension for extension in EXTS]
            + [bases[1] + extension for extension in SCARLET_EXTS]
        )
        if files == expected:
            base = bases[0]
            same = all(
                os.path.isfile(os.path.join(BUNDLE, lv["id"], base + extension))
                and _sha(os.path.join(dst, base + extension))
                == _sha(os.path.join(BUNDLE, lv["id"], base + extension))
                for extension in EXTS
            ) and _scarlet_overlay_current(dst, lv["id"])
            return dict(out, level=lv["id"], state="on" if same else "modified")
    return dict(out, state="modified")


def install(game, level, backups, log=print):
    """Install one strength, replacing any strength already installed. The bundle is staged and
    hash-checked first; the folder it replaces is backed up and put back if the swap fails."""
    lv = _level(level); base = base_name(lv["id"]); src = os.path.join(BUNDLE, lv["id"])
    for e in EXTS:
        if not os.path.isfile(os.path.join(src, base + e)):
            raise RuntimeError(f"NPC body physics is missing from {src}; extract Wardrobe VII again")
    if not os.path.isdir(os.path.join(game, "End", "Content", "Paks")):
        raise RuntimeError(f"no game found at {game}")
    dst = _dst(game); parent = os.path.dirname(dst)
    os.makedirs(parent, exist_ok=True)
    st = status(game)
    if st["state"] == "on" and st["level"] == lv["id"]:
        log(f"NPC body physics ({lv['label']}) is already installed."); return dst
    stage = os.path.join(parent, ".wardrobe-npcphysics-stage-" + uuid.uuid4().hex)
    old = os.path.join(parent, ".wardrobe-npcphysics-old-" + uuid.uuid4().hex)
    had = os.path.isdir(dst)
    try:
        os.makedirs(stage)
        for e in EXTS:
            shutil.copy2(os.path.join(src, base + e), os.path.join(stage, base + e))
            if _sha(os.path.join(stage, base + e)) != _sha(os.path.join(src, base + e)):
                raise RuntimeError(f"staged file failed SHA-256 verification: {base + e}")
        source = _scarlet_source(game)
        scarlet = _build_scarlet_overlay(source, lv["id"], stage)
        with open(os.path.join(stage, SCARLET_MANIFEST), "w", encoding="utf-8") as stream:
            json.dump({
                "version": 1,
                "level": lv["id"],
                "source": {
                    "path": scarlet["source"],
                    "files": scarlet["source_files"],
                },
                "outputs": scarlet["outputs"],
            }, stream, indent=2)
        if had:
            os.replace(dst, old)                 # Wardrobe VII's own bundled files: no backup needed
        try:
            os.replace(stage, dst)
        except Exception:
            if had and os.path.isdir(old) and not os.path.exists(dst): os.replace(old, dst)
            raise
    finally:
        if os.path.isdir(stage): shutil.rmtree(stage, ignore_errors=True)
        if os.path.isdir(old) and os.path.isdir(dst): shutil.rmtree(old, ignore_errors=True)
    log(f"Installed NPC body physics ({lv['label']}) at {dst}")
    for o in overridden(game):
        log(f"It takes priority over {o['name']} ({o['mod']}), which ships the same {', '.join(o['bodies'])} physics.")
    log("Restart the game for the change to show.")
    return dst


def remove(game, backups, log=print):
    """Take NPC body physics out of the game; the folder is backed up first."""
    dst = _dst(game)
    if not os.path.isdir(dst):
        log("NPC body physics is not installed."); return None
    shutil.rmtree(dst)                           # Wardrobe VII's own bundled files: no backup needed
    bk = None
    log(f"Removed {dst}. The game uses its own NPC physics again"
        + (", or the other mods' copies listed above." if overridden(game) else ".")
        + " Restart the game for the change to show.")
    return bk


def _containers(game):
    paks = os.path.join(game, "End", "Content", "Paks", "~mods")
    out = glob.glob(os.path.join(paks, "**", "*.utoc"), recursive=True)
    out += glob.glob(os.path.join(game, "End", "Mods", "**", "*.utoc"), recursive=True)
    mine = os.path.normcase(os.path.abspath(_dst(game))) + os.sep
    return [u for u in out if not os.path.normcase(os.path.abspath(u)).startswith(mine)]


def _mod_name(game, utoc):
    rel = os.path.relpath(utoc, os.path.join(game, "End"))
    parts = rel.split(os.sep)
    # Content/Paks/~mods/<mod folder>/... or Mods/<mod folder>/...
    if parts[:3] == ["Content", "Paks", "~mods"] and len(parts) > 4: return parts[3]
    if parts[0] == "Mods" and len(parts) > 2: return parts[1]
    return "~mods"


def overridden(game):
    """Other installed containers that ship one of these NPC physics assets at the game's own path
    (for example Kyrie_BMN_P from the Aerith FOMOD). Compares package IDs from each container's
    table of contents, so nothing is decompressed."""
    import convert  # noqa: F401  (puts the Mesh Patcher's lib on the path)
    from cityhash import package_id
    from convert import iostore
    want = {package_id(k): v for k, v in TARGETS.items()}
    out = []
    for u in _containers(game):
        try:
            toc = iostore.Toc(u)
            try:
                ids = [toc.package_id(i) for i in range(toc.n) if toc.chunk_type(i) == 2]
            finally: toc.close()
        except Exception:
            continue
        hit = sorted({want[i] for i in ids if i in want})
        if hit:
            out.append(dict(name=os.path.basename(u)[:-5], mod=_mod_name(game, u), utoc=u, bodies=hit,
                            physics_only=len(ids) == len(hit)))
    return out


def affected(game, log=lambda s: None):
    """Installed costumes whose meshes use one of these NPC bodies: [dict(name, mod, bodies)].
    Reads the first block of each package, which holds its import names."""
    import convert, retrofit
    from convert import iostore, rename
    who = {k.casefold(): v for k, v in TARGETS.items()}
    out, us = [], _containers(game)
    for n, u in enumerate(us, 1):
        if n % 50 == 0: log(f"Checked {n} of {len(us)} mods…")
        found = set()
        try:
            toc = iostore.Toc(u)
            try:
                for p in rename.read_packages(toc).values():
                    leaf = p["name"].rsplit("/", 1)[-1]
                    if leaf.upper().endswith("_BNM") or leaf.startswith(("T_", "MI_", "M_")): continue
                    try: head = retrofit._head(toc, p["chunk"], 1)
                    except Exception: continue
                    for m in _REF_RE.findall(head):
                        found.add(who.get(m.decode().casefold(), m.decode()))
            finally:
                toc.close()
        except Exception:
            continue
        if found:
            out.append(dict(name=os.path.basename(u)[:-5], mod=_mod_name(game, u), bodies=sorted(found)))
    return sorted(out, key=lambda r: (r["mod"].casefold(), r["name"].casefold()))


def describe():
    """The fixed text the Setup page and the command line show."""
    return dict(
        affects="Kyrie, Madam M and Scarlet in the game, and every outfit built on their bodies: the Aerith FOMOD "
                "outfits and Enhanced NPCs (Elena, NSFW AIO) use Kyrie's body; some DressCode costumes and "
                "the Madam M nude mod use Madam M's. Scarlet's v2 physics asset is tuned from your local game files.",
        changes="Only the breast physics of those bodies. Hair, skirts and every other body keep the game's values.",
        overrides="The game's own Kyrie, Madam M and Scarlet physics, and any other mod that replaces them "
                  "(for example Kyrie_BMN_P in the Aerith FOMOD). Your costumes and Wardrobe VII's "
                  "per-costume physics models are not changed.",
        not_covered=", ".join(NOT_COVERED[:-1]) + " and " + NOT_COVERED[-1] + " are not included. "
                    "Playable characters (Tifa, Aerith...) are set per costume with Physics models instead.",
    )
