"""Stability checks for installed costumes.

A costume can crash the game, or fail to load, for many reasons that have nothing to do with how it
looks. This module collects every check Wardrobe VII knows of into one place so the Costumes page can
flag a costume before it is worn:

  * container problems: a .utoc without its .ucas or .pak, empty or truncated files
  * game-format problems: meshes built for Rebirth 1.004, which crash 1.005 and later
  * unreadable packages, which cannot be checked at all
  * DressCode problems: a costume without its .uplugin, or one built on an outdated template
  * physics problems: costumes pointing at a physics container or physics model that is missing or
    out of date, and weapons or props pointed at body physics they have no bones for
  * conflicts: two turned-on mods replacing the same outfit (only one shows, and the pair can leave
    mismatched mesh and physics data in memory)

Each finding is (level, code, message). Levels: CRASH (likely to crash or fail to load), WARN (works
but has a known problem), INFO. A costume with no findings is not proven safe; these are offline
structural checks, so in-game testing is still the final word.
"""
import os, re, glob

CRASH, WARN, INFO = "crash", "warning", "info"
LEVELS = {CRASH: 0, WARN: 1, INFO: 2}
OLD_FORMAT, UNREADABLE = "1.004", "?"
WEAPON = re.compile(r"/(?:Weapon|Weapons|Prop|Props|Accessory)/|/WE\d{4}|_WE\d{2}|Weapon", re.I)
INJECTED_PREFIX = "/Game/WardrobeVII/"


def _finding(level, code, message):
    return dict(level=level, code=code, message=message)


def _container_findings(c):
    out = []
    utoc = c.get("utoc") or ""
    if not utoc or c.get("game") == "Remake":
        return out
    if not os.path.isfile(utoc):
        return [_finding(CRASH, "missing-utoc", "The costume's .utoc file is missing.")]
    base = utoc[:-5]
    if not os.path.isfile(base + ".ucas"):
        out.append(_finding(CRASH, "missing-ucas", "The .ucas file next to the .utoc is missing, so the game reads past the end of the container."))
    elif os.path.getsize(base + ".ucas") == 0:
        out.append(_finding(CRASH, "empty-ucas", "The .ucas file is empty."))
    if os.path.getsize(utoc) < 64:
        out.append(_finding(CRASH, "truncated-utoc", "The .utoc file is too small to be a valid container."))
    if not os.path.isfile(base + ".pak"):
        out.append(_finding(WARN, "missing-pak", "There is no .pak with the same name, so the game never mounts this container."))
    return out


def _dresscode_findings(c, templates_old=()):
    out = []
    if c.get("kind") != "dresscode":
        return out
    path = c.get("path") or ""
    if path and os.path.isdir(path) and not glob.glob(os.path.join(path, "*.uplugin")):
        out.append(_finding(WARN, "missing-uplugin", "This DressCode costume has no .uplugin file, so the mod loader skips it."))
    if c.get("made") and c.get("character") in set(templates_old):
        out.append(_finding(CRASH, "old-template",
                            f"Converted on the {c['character']} template, which is still in the 1.004 format. "
                            "Update the templates in Setup, then convert this costume again."))
    return out


def _physics_findings(c, ctx):
    out = []
    refs = c.get("physics_refs") or ()
    injected = [r for r in refs if r.startswith(INJECTED_PREFIX)]
    if injected and ctx.get("container_status") in ("missing", "old"):
        what = "missing" if ctx["container_status"] == "missing" else "out of date"
        out.append(_finding(CRASH, "physics-container",
                            f"Uses Wardrobe VII body physics, but the shared physics container is {what}. Run Setup."))
    models_dir = ctx.get("models_dir")
    for r in injected:
        m = re.match(r"/Game/WardrobeVII/PhysicsModels/([A-Za-z0-9_]+)/", r)
        if m and models_dir and not os.path.isdir(os.path.join(models_dir, m.group(1))):
            out.append(_finding(CRASH, "physics-model-missing",
                                f"Points at physics model {m.group(1)}, which is no longer installed. "
                                "Choose Physics model, Original, or assign the model again."))
            break
        if m and m.group(1) in (ctx.get("stale_models") or ()):
            out.append(_finding(CRASH, "physics-model-stale",
                                f"Uses physics model {m.group(1)}, whose installed copy is from an earlier version "
                                "and doesn't match this costume. Run Setup (or physics-reapply) with the game closed."))
            break
    meshes = " ".join(c.get("models") or ())
    if refs and WEAPON.search(meshes) and any("_BNM" in r for r in refs) and c.get("status") in ("retrofitted",):
        out.append(_finding(CRASH, "weapon-body-physics",
                            "A weapon or prop mesh was given body physics. It has no body bones, which crashes the game "
                            "when the costume changes. Restore its original files."))
    if c.get("status") == "vanilla LODs":
        out.append(_finding(INFO, "streamed-lods", "Uses the game's streamed LODs; body physics can't be added to it."))
    return out


LOADER_CORE = re.compile(r"/(?:FF7RML|Dresscode)/(?:Core|Blueprints?|Data|UI)/|/Game/Mods/FF7RML/|/FF7RML/", re.I)


def container_blocks_ok(toc, ucas_size):
    """True when every compression block of a container lies inside its .ucas file."""
    for pos, csize, _usize, _method in toc.blocks:
        if pos < 0 or csize < 0 or pos + csize > ucas_size:
            return False
    return True


def deep_check(c, log=lambda s: None):
    """Read a costume's container and add the findings that need its contents:
    blocks pointing past the end of the .ucas (the loader then reads wrong-sized data), packages that
    are copies of the mod loader's own files, and the physics references of its meshes.
    Fills c['physics_refs'] and c['assets'] (character assets it supplies) as a side effect."""
    out = []
    utoc = c.get("utoc")
    if c.get("game") == "Remake" or not utoc or not os.path.isfile(utoc) or not os.path.isfile(utoc[:-5] + ".ucas"):
        return out
    try:
        import convert  # noqa: F401  (Mesh Patcher lib path)
        from convert import iostore, rename
        import retrofit
    except Exception as e:
        log(f"  deep check skipped: the Mesh Patcher library is not available ({type(e).__name__})")
        return out
    try:
        toc = iostore.Toc(utoc)
    except Exception as e:
        return [_finding(CRASH, "unreadable-container", f"The container can't be opened ({type(e).__name__}: {e}).")]
    try:
        if not container_blocks_ok(toc, os.path.getsize(utoc[:-5] + ".ucas")):
            out.append(_finding(CRASH, "block-out-of-range",
                                "The .utoc lists data past the end of its .ucas, so the game loads wrong-sized data. "
                                "The .ucas is from another version of the mod; reinstall it from the download."))
        try:
            pk = rename.read_packages(toc)
        except Exception as e:
            out.append(_finding(CRASH, "unreadable-packages", f"The package list can't be read ({type(e).__name__})."))
            pk = {}
        names = [p["name"] for p in pk.values()]
        folder = os.path.basename(c.get("path") or "").casefold()
        core = [n for n in names if LOADER_CORE.search(n)]
        if core and folder not in ("ff7rml", "dresscode"):
            out.append(_finding(CRASH, "loader-copy",
                                f"Ships {len(core)} copies of the mod loader's own files (for example {core[0]}), "
                                "which replace the real ones. Remove those files or reinstall the mod without them."))
        c["assets"] = sorted(n for n in names if n.startswith("/Game/Character/"))
        try:
            c["physics_refs"] = retrofit.physics_refs(utoc)
        except Exception:
            pass
    finally:
        toc.close()
    return out


def mark_shared_assets(cands):
    """c['shared_assets']: other turned-on mods that supply the same character asset (from deep checks)."""
    by = {}
    for c in cands:
        c["shared_assets"] = []
        if c.get("enabled") is False: continue
        for a in c.get("assets") or ():
            by.setdefault(a.casefold(), []).append(c)
    for cs in by.values():
        if len(cs) < 2: continue
        for c in cs:
            for o in cs:
                if o is not c and o["label"] not in c["shared_assets"] and o["label"] not in (c.get("conflicts") or ()):
                    c["shared_assets"].append(o["label"])


def check(c, ctx=None):
    """Findings for one costume candidate (a dict from the costume scan).

    ctx: dict(container_status=..., models_dir=..., stale_models={model id, ...}, templates_old=[character, ...]).
    """
    ctx = ctx or {}
    out = []
    fmt = c.get("format")
    if fmt == OLD_FORMAT:
        out.append(_finding(CRASH, "format-1.004",
                            "Built for Rebirth 1.004. Its mesh crashes the current game. Use Update to 1.005."))
    elif fmt == UNREADABLE:
        out.append(_finding(WARN, "unreadable",
                            "The container could not be read, so it can't be checked. Reinstall it from the download."))
    out += _container_findings(c)
    out += _dresscode_findings(c, ctx.get("templates_old", ()))
    out += _physics_findings(c, ctx)
    if c.get("shared_assets") and c.get("enabled", True):
        out.append(_finding(WARN, "shared-assets",
                            "Supplies some of the same character files as " + ", ".join(sorted(c["shared_assets"])[:4]) +
                            ". The game uses one copy, which can mix files from both mods."))
    if c.get("conflicts") and c.get("enabled", True):
        out.append(_finding(WARN, "conflict",
                            "Replaces the same outfit as " + ", ".join(c["conflicts"]) + ". Only one shows; turn the others off."))
    out.sort(key=lambda f: LEVELS[f["level"]])
    return out


def worst(findings):
    """The most severe level in a list of findings, or None."""
    return min((f["level"] for f in findings), key=LEVELS.get, default=None)


def summary(findings):
    level = worst(findings)
    if level == CRASH: return "Unstable"
    if level == WARN: return "Check"
    return "OK"


def check_all(cands, ctx=None, log=lambda s: None):
    """Annotate every candidate with c['stability'] (findings) and return the unstable ones."""
    bad = []
    for c in cands:
        c["stability"] = check(c, ctx)
        if worst(c["stability"]) == CRASH:
            bad.append(c)
    if bad:
        log(f"{len(bad)} costume{'s' if len(bad) != 1 else ''} may crash the game or fail to load.")
    return bad


def check_selected(cands, selected, ctx=None, log=print):
    """Deep-check the selected costumes and report every finding. Returns (crash, warn) counts."""
    for k, c in enumerate(selected, 1):
        if len(selected) > 1: log(f"[{k}/{len(selected)}] {c.get('label')}")
        extra = deep_check(c, log)
        c["stability"] = check(c, ctx) + extra
        c["stability"].sort(key=lambda f: LEVELS[f["level"]])
    mark_shared_assets(cands)
    for c in selected:
        shared = [f for f in check(c, ctx) if f["code"] == "shared-assets"]
        have = {f["code"] for f in c["stability"]}
        c["stability"] += [f for f in shared if f["code"] not in have]
    return report(selected, log)


def report(cands, log=print):
    """Log every finding for the given candidates; returns (crash, warn) counts."""
    crash = warn = 0
    for c in cands:
        f = c.get("stability")
        if f is None: f = c["stability"] = check(c)
        label = c.get("label") or c.get("name") or "Unknown costume"
        if not f:
            log(f"OK: {label}: no known problem.")
            continue
        for x in f:
            tag = {CRASH: "Unstable", WARN: "Warning", INFO: "Note"}[x["level"]]
            log(f"{tag}: {label}: {x['message']}")
        crash += worst(f) == CRASH
        warn += worst(f) == WARN
    return crash, warn
