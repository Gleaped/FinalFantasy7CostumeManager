"""NPC body physics: tuned breast physics for NPC bodies that outfits borrow (Optional extras).

Some costumes are built on an NPC's body rather than a playable character's: the Aerith FOMOD
outfits and Enhanced NPCs (Elena, NSFW AIO) use Kyrie's body, and a few DressCode costumes and
nude mods use Madam M's. Their physics asset (NP####_##_BNM) is the NPC's own, so the per-costume
physics models (which only target playable characters) can't reach them.

The bundle holds, per strength, one container whose packages keep the game's own /Game paths:
installed into Paks/~mods/ZZ-WardrobeVII NPC Physics, it replaces those NPC physics assets
everywhere in the game. The containers are built from the game's own BNM files with the same
three strengths (Natural, Full, Heavy). Motion only: on the free breast bodies (following
L/R_Breast_b_Phy) only bounce, damping, inertia and drag change. Mass, gravity, park rate, cone
limits and offsets stay as the game cooked them, so the chest keeps its size, shape and resting
position; every other body and value is untouched.

    status(game)                 -> dict(level, state, folder)
    install(game, level, backups, log)
    remove(game, backups, log)
    overridden(game)             -> other mods that ship the same NPC physics assets
    affected(game, log)          -> installed costumes that use these NPC bodies
"""
import glob, hashlib, os, re, shutil, sys, time, uuid

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(HERE)
BUNDLE = os.path.join(ROOT, "physics", "npc")
FOLDER = "ZZ-WardrobeVII NPC Physics"
EXTS = (".pak", ".ucas", ".utoc")

LEVELS = (
    dict(id="natural", label="Natural", detail="a light, natural bounce"),
    dict(id="full", label="Full", detail="a livelier bounce that settles quickly"),
    dict(id="heavy", label="Heavy", detail="the most bounce and the longest settle"),
)
# The NPC bodies the containers cover: /Game path -> who that body is.
TARGETS = {
    "/Game/Character/NonPlayer/NP0019_00_Kyrie_Standard/Model/NP0019_00_BNM": "Kyrie",
    "/Game/Character/NonPlayer/NP0019_01_Kyrie_Backpack/Model/NP0019_01_BNM": "Kyrie (backpack outfit)",
    "/Game/Character/NonPlayer/NP0013_00_MadamMom_Standard/Model/NP0013_00_BNM": "Madam M",
}
# NPC bodies with a breast chain that the game cooks in the newer SQEX_BonamikAsset_v2 layout,
# which Wardrobe VII can't edit yet. Named so the Setup page can say they are not covered.
NOT_COVERED = ("Nayo", "Scarlet", "the Honey Bee Inn girls")
_REF_RE = re.compile(rb"/Game/Character/NonPlayer/NP0019_0[01]_Kyrie_[A-Za-z]+/Model/NP0019_0[01]_BNM"
                     rb"|/Game/Character/NonPlayer/NP0013_00_MadamMom_Standard/Model/NP0013_00_BNM")


def _level(level):
    for lv in LEVELS:
        if level.casefold() in (lv["id"], lv["label"].casefold()): return lv
    raise ValueError(f"unknown NPC physics strength {level!r}; use one of: " + ", ".join(l["label"] for l in LEVELS))


def base_name(level):
    return "z_WardrobeVII_NPCPhysics_" + _level(level)["label"] + "_P"


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()


def _dst(game):
    return os.path.join(game, "End", "Content", "Paks", "~mods", FOLDER)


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
        base = base_name(lv["id"])
        if files == sorted(base + e for e in EXTS):
            same = all(_sha(os.path.join(dst, base + e)) == _sha(os.path.join(BUNDLE, lv["id"], base + e))
                       for e in EXTS if os.path.isfile(os.path.join(BUNDLE, lv["id"], base + e)))
            return dict(out, level=lv["id"], state="on" if same else "modified")
    return dict(out, state="modified")


def _backup(dst, backups, why, log):
    os.makedirs(backups, exist_ok=True)
    bk = os.path.join(backups, f"npcphysics_{why}_{time.strftime('%Y%m%d_%H%M%S')}")
    if os.path.exists(bk): bk += "_" + uuid.uuid4().hex[:8]
    shutil.copytree(dst, bk)
    log(f"Backed up {dst} to {bk}")
    return bk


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
        if had:
            _backup(dst, backups, "before_change", log)
            os.replace(dst, old)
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
    bk = _backup(dst, backups, "removed", log)
    shutil.rmtree(dst)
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
        affects="Kyrie and Madam M in the game, and every outfit built on their bodies: the Aerith FOMOD "
                "outfits and Enhanced NPCs (Elena, NSFW AIO) use Kyrie's body; some DressCode costumes and "
                "the Madam M nude mod use Madam M's.",
        changes="Only how the breasts of those bodies move (bounce, damping and inertia). Their size, shape and resting "
                "position stay as the game makes them, on regular and enlarged bodies alike. Hair, skirts and every "
                "other body keep the game's values.",
        overrides="The game's own Kyrie and Madam M physics, and any other mod that replaces them "
                  "(for example Kyrie_BMN_P in the Aerith FOMOD). Your costumes and Wardrobe VII's "
                  "per-costume physics models are not changed.",
        not_covered=", ".join(NOT_COVERED[:-1]) + " and " + NOT_COVERED[-1] + " use a newer physics format "
                    "that can't be tuned yet. Playable characters (Tifa, Aerith, Yuffie...) are set per costume "
                    "with Physics models instead.",
    )
