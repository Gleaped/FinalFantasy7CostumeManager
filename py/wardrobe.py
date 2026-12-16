"""
Wardrobe VII, an FF7 Remake / Rebirth costume manager.

Installs, checks and manages costume mods for both games: finds costumes likely to crash, converts
Remake costumes to Rebirth DressCode costumes and back, updates costumes made before Rebirth 1.005,
adds body physics, physics models and body presets, and turns mods off and on.

    WardrobeVII.bat costumes [--all]         installed costumes: game format and physics status
    WardrobeVII.bat update [names] [--all]   update pre-1.005 costumes in place (originals backed up)
    WardrobeVII.bat convert <mod .pak | folder | .zip/.rar/.7z> [options]
    WardrobeVII.bat inspect <mod ...>        what is inside, which character, which mesh, cache needs
    WardrobeVII.bat scan <mods or folder>    which costumes need the Remake cache
    WardrobeVII.bat add <download>           install a downloaded costume (.zip/.rar/.7z or folder)
    WardrobeVII.bat off|on <names>           turn costumes off without deleting them, or back on
    WardrobeVII.bat conflicts                costumes that replace the same outfit
    WardrobeVII.bat versions                 DressCode, Reunion Mod Loader, Mesh Patcher, BodySliders versions
    WardrobeVII.bat convert-folder <folder>  convert every Remake mod in a folder of downloads
    WardrobeVII.bat physics-update           bring body physics on patched costumes up to date
    WardrobeVII.bat physics-models           list bundled, imported and installed physics models
    WardrobeVII.bat physics-reapply          build every assigned physics model again after an update
    WardrobeVII.bat physics-import <source>   import isolated physics-only IoStore models
    WardrobeVII.bat physics-model <model>    select a model/profile, inherit a character default, or restore original
    WardrobeVII.bat physics-default <character> <model>  set a character's default physics model
    WardrobeVII.bat physics-apply-defaults   apply saved character defaults to current costumes
    WardrobeVII.bat physics-defaults         list saved character physics defaults
    WardrobeVII.bat lustful [add|remove <costume>...]  list, add or remove Lustful bodies
    WardrobeVII.bat lustful-default <model>  set the physics model every Lustful body follows
    WardrobeVII.bat installed                costumes this tool installed
    WardrobeVII.bat uninstall <name>         remove one (a copy goes to the backups folder)
    WardrobeVII.bat stability [names]        find costumes likely to crash or fail to load
    WardrobeVII.bat setup                    set up what this PC's features need (downloads only what is missing)
    WardrobeVII.bat templates                installed DressCode templates and their looks
    WardrobeVII.bat check                    are all requirements present?
    WardrobeVII.bat help                     the full help page (HELP.md)
    WardrobeVII.bat gui                      the window (same as double-clicking WardrobeVII.bat)

Most commands take --game remake to work on FF7 Remake instead of Rebirth.
"""
import os, sys, re, glob, json, shutil, subprocess, tempfile, time, argparse, hashlib
sys.modules.setdefault("wardrobe", sys.modules[__name__])     # run as a script: "import wardrobe" elsewhere gets this same module

if os.name == "nt":
    # Helper tools (reader, texconv, 7-Zip) are console programs; without this each call pops a console window
    # over the GUI. Every subprocess in the tool goes through Popen, so one default here covers all of them.
    _Popen_init = subprocess.Popen.__init__
    def _quiet_popen_init(self, *a, **kw):
        if not kw.get("creationflags"):
            kw["creationflags"] = subprocess.CREATE_NO_WINDOW
        if kw.get("startupinfo") is None:
            si = subprocess.STARTUPINFO()
            si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            si.wShowWindow = 0
            kw["startupinfo"] = si
        _Popen_init(self, *a, **kw)
    subprocess.Popen.__init__ = _quiet_popen_init

VERSION = "1.7.0"
APP_NAME = "Wardrobe VII"
APP_TAGLINE = "FF7 Costume Manager"
HERE = os.path.dirname(os.path.abspath(__file__))
FROZEN = getattr(sys, "frozen", False)              # running as WardrobeVII.exe
ROOT = os.path.dirname(sys.executable) if FROZEN else os.path.dirname(HERE)
CMD = "WardrobeVII.exe" if FROZEN else "WardrobeVII.bat"   # how the help and messages name the tool
if __doc__: __doc__ = __doc__.replace("WardrobeVII.bat", CMD)
if HERE not in sys.path: sys.path.insert(0, HERE)
from physics_names import canonical_id, physics_label  # noqa: E402
sys.path.insert(0, HERE)

SETTINGS = os.path.join(ROOT, "settings.json")      # this PC only; never packaged


def _settings0():
    try: return json.load(open(SETTINGS, encoding="utf-8"))
    except (OSError, ValueError): return {}


def steam_game(folder):
    """Install folder of a Steam game in any Steam library on this PC, or None."""
    roots = [r"C:\Program Files (x86)\Steam"]
    try:
        import winreg
        for hive, key in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam"),
                          (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam")):
            try:
                with winreg.OpenKey(hive, key) as k:
                    roots.append(winreg.QueryValueEx(k, "SteamPath" if hive == winreg.HKEY_CURRENT_USER else "InstallPath")[0])
            except OSError: pass
    except ImportError: pass
    libs = []
    for r in roots:
        r = os.path.normpath(r); libs.append(r)
        try: libs += [p.replace("\\\\", "\\") for p in re.findall(r'"path"\s+"([^"]+)"', open(os.path.join(r, "steamapps", "libraryfolders.vdf"), encoding="utf-8").read())]
        except OSError: pass
    for lib in dict.fromkeys(libs):
        p = os.path.join(lib, "steamapps", "common", folder)
        if os.path.isdir(p): return p
    return None


_S0 = _settings0()
GAME = (os.environ.get("WARDROBE_REBIRTH") or _S0.get("rebirth") or steam_game("FINAL FANTASY VII REBIRTH")
        or r"C:\Program Files (x86)\Steam\steamapps\common\FINAL FANTASY VII REBIRTH")
MODS = os.path.join(GAME, "End", "Mods")
OUT = os.environ.get("WARDROBE_OUT") or _S0.get("out") or os.path.join(ROOT, "out")
BACKUPS = os.environ.get("WARDROBE_BACKUPS") or _S0.get("backups") or os.path.join(ROOT, "backups")
CACHE = os.environ.get("WARDROBE_CACHE", os.path.join(ROOT, "cache"))
READER = os.environ.get("WARDROBE_READER", os.path.join(ROOT, "reader", "bin", "Release", "net10.0", "WardrobeReader.exe"))
TOOLS = os.path.join(ROOT, "tools")                 # everything `WardrobeVII.bat setup` downloads lands here


def _pick(env, *cands):
    if os.environ.get(env): return os.environ[env]
    return next((c for c in cands if os.path.isfile(c)), cands[0])


SEVENZIP = _pick("WARDROBE_7Z", os.path.join(TOOLS, "7-Zip", "7z.exe"), r"C:\Program Files\7-Zip\7z.exe")
TEXCONV = _pick("WARDROBE_TEXCONV", os.path.join(TOOLS, "texconv.exe"), *([_S0["texconv"]] if _S0.get("texconv") else []))
os.environ["WARDROBE_TEXCONV"] = TEXCONV                  # dds.py reads it
DOTNET_LOCAL = os.path.join(TOOLS, "dotnet")
if os.path.isfile(os.path.join(DOTNET_LOCAL, "dotnet.exe")):   # private .NET runtime from `setup`
    os.environ["DOTNET_ROOT"] = DOTNET_LOCAL
    os.environ["PATH"] = DOTNET_LOCAL + os.pathsep + os.environ.get("PATH", "")
PATCHER = os.environ.get("WARDROBE_PATCHER_LIB", os.path.join(GAME, "End", "Binaries", "Win64", "FFVII-Rebirth-Mesh-Patcher", "lib"))
os.environ["WARDROBE_PATCHER_LIB"] = PATCHER              # convert.py reads it
HELP = os.path.join(ROOT, "HELP.md")
REMAKE = (os.environ.get("WARDROBE_REMAKE") or steam_game("FINAL FANTASY VII REMAKE")
          or r"C:\Program Files (x86)\Steam\steamapps\common\FINAL FANTASY VII REMAKE")
REMAKE_CACHE = os.environ.get("WARDROBE_REMAKE_CACHE", os.path.join(ROOT, "remake_cache"))
AESDUMPSTER = os.environ.get("WARDROBE_AESDUMPSTER", os.path.join(TOOLS, "AESDumpster-Win64.exe"))
AESDUMPSTER_URL = "https://github.com/GHFear/AESDumpster/releases/download/1.2.5/AESDumpster-Win64.exe"
AESDUMPSTER_SHA256 = "2C0C0DE4853EB4988C4739C9714F6960A928B61527B9C98A7BADCA7291C917BB"

# Remake player ids -> character (and the DressCode template that carries a Remake-style rig for it)
CHARACTERS = {"PC0000": "Cloud", "PC0001": "Barret", "PC0002": "Tifa", "PC0003": "Aerith", "PC0005": "Yuffie"}
FEMALE = {"Tifa", "Aerith", "Yuffie"}  # body physics on by default and in bulk runs; others opt in one by one
REGIONS = ("chest", "hips", "thighs", "belly")
OVERWRITE_MODES = {
    "missing": "Add missing only (default)",
    "wardrobe": "Replace Wardrobe VII-injected chains only",
    "all": "Replace all supported chains (including native)",
    "body": "Replace body chains only (preserve chest)",
}


def _key(character): return re.sub(r"[^a-z0-9]", "", (character or "").lower())


def physics_default(character):
    """Body physics default: on for Tifa, Aerith and Yuffie, off for the others."""
    return _key(character) in {_key(c) for c in FEMALE}


def physics_supported(character):
    """Can this character's outfits get body physics at all? Any character the physics
    container has a physics asset for; whether a given costume can take it then depends
    only on its rig (see retrofit-list)."""
    import physics as phys
    return _key(character) in {_key(c) for c in phys.CHARACTERS}


def bulk_repair_characters():
    """Return the character names represented by the bundled physics target table.

    Read the small JSON directly so the GUI can populate its checkboxes even when the
    external Mesh Patcher library is not installed yet.
    """
    path = os.path.join(ROOT, "physics", "targets.json")
    try:
        with open(path, encoding="utf-8") as stream:
            targets = json.load(stream)
    except (OSError, ValueError):
        return []
    names = set()
    for package in targets:
        match = re.search(r"/PC\d{4}_\d{2}_([A-Za-z0-9]+)_", package)
        if match:
            names.add(match.group(1))
    return sorted(names, key=str.casefold)


def _bulk_repair_scope(characters=None):
    """Resolve user-selected character names to canonical names and normalized keys."""
    available = bulk_repair_characters()
    wanted = {_key(c) for c in (characters if characters is not None else available) if c}
    selected = [c for c in available if _key(c) in wanted]
    if not selected:
        raise WardrobeError("Select at least one supported character before running bulk repair.")
    return selected, {_key(c) for c in selected}


def _candidate_in_bulk_scope(candidate, selected_keys):
    """Unknown and unselected characters are deliberately outside bulk-repair scope."""
    return bool(candidate.get("character")) and _key(candidate.get("character")) in selected_keys


def parse_regions(spec):
    """'all' / None -> None (every region); 'chest,hips' -> ('chest', 'hips')."""
    if not spec or spec.strip().lower() == "all": return None
    r = tuple(dict.fromkeys(s.strip().lower() for s in spec.split(",") if s.strip()))
    bad = [s for s in r if s not in REGIONS]
    if bad: raise WardrobeError(f"unknown region {bad[0]!r}; use any of: {', '.join(REGIONS)}, or all")
    return r
EXTRA_TEMPLATES = {"Sephiroth": "Sephiroth_Integrade"}   # no Remake player id; pick with --character
ARCHIVES = (".zip", ".rar", ".7z")
NX = "https://www.nexusmods.com/finalfantasy7rebirth/mods/"
NEXUS = {"Dresscode": NX + "1062", "Reunion Mod Loader": NX + "1061", "Mesh Patcher": NX + "2217", "BodySliders": NX + "2407"}
TEMPLATE_PAGES = {"Cloud": NX + "1246", "Barret": NX + "1260", "Tifa": NX + "1195", "Aerith": NX + "1239",
                  "Yuffie": NX + "1304", "Sephiroth": NX + "1467"}
# what `WardrobeVII.bat setup` downloads: (name, url, sha256, size MB). Each is checked by hash before use.
DOWNLOADS = {
    "texconv": ("https://github.com/microsoft/DirectXTex/releases/download/oct2025/texconv.exe",
                "2cb5703c8ec81a8135bfe40ef63912c172862838f5345062515c93c3744a9f46", 1),
    "7zr": ("https://github.com/ip7z/7zip/releases/download/25.01/7zr.exe",
            "27cbe3d5804ad09e90bbcaa916da0d5c3b0be9462d0e0fb6cb54be5ed9030875", 1),
    "7z": ("https://github.com/ip7z/7zip/releases/download/25.01/7z2501-x64.exe",
           "78afa2a1c773caf3cf7edf62f857d2a8a5da55fb0fff5da416074c0d28b2b55f", 2),
    "dotnet": ("https://builds.dotnet.microsoft.com/dotnet/Runtime/10.0.15/dotnet-runtime-10.0.15-win-x64.zip",
               "c9f219ad2ec570478f4b1950ae56f88a48e76cabba75e7f54764a1d8a9009e87", 37),
}


class WardrobeError(Exception):
    pass


# ------------------------------------------------------------------ checks
# What each feature needs. Setup installs everything it can by itself; the rest are game mods
# from Nexus Mods that each feature needs only when it is used.
FEATURES = (
    ("core", "Wardrobe VII"),
    ("manage", "Manage Rebirth costumes"),
    ("patch", "Update, physics and stability fixes"),
    ("to_rebirth", "Convert Remake costumes to Rebirth"),
    ("to_remake", "Convert Rebirth costumes to Remake"),
    ("extras", "Optional extras"),
)


def reader_needs_dotnet():
    """True when WardrobeReader is a framework-dependent build that needs a .NET 10 runtime.
    The release ships a self-contained reader, so nothing has to be installed for it."""
    cfg = os.path.splitext(READER)[0] + ".runtimeconfig.json"
    try: data = json.load(open(cfg, encoding="utf-8"))
    except (OSError, ValueError): return False
    opts = data.get("runtimeOptions", {})
    return bool(opts.get("framework") or opts.get("frameworks")) and not opts.get("includedFrameworks")


def components():
    """Every component a feature can use: [dict(key, feature, name, ok, optional, auto, detail, fix, url)].
    auto: Setup can install it without the user doing anything."""
    out = []
    def add(key, feature, name, ok, detail, fix="", url=None, auto=False, optional=False):
        out.append(dict(key=key, feature=feature, name=name, ok=bool(ok), detail=detail, fix=fix,
                        url=url, auto=auto, optional=optional))
    if not FROZEN:
        add("python", "core", "Python 3.10+", sys.version_info >= (3, 10), sys.version.split()[0], "Install Python from python.org")
        try:
            import numpy; add("numpy", "core", "numpy", True, numpy.__version__)
        except ImportError:
            add("numpy", "core", "numpy", False, "missing", "Setup installs it with pip", auto=True)
    add("reader", "core", "WardrobeReader", os.path.isfile(READER), READER,
        "The package is incomplete: extract Wardrobe VII again (reader\\bin is part of it)")
    if reader_needs_dotnet():
        ok = _has_dotnet10()
        add("dotnet", "core", ".NET 10 runtime", ok, "found" if ok else "not found", "Setup downloads a private copy", auto=True)
    add("rebirth", "manage", "FINAL FANTASY VII REBIRTH", os.path.isdir(MODS), GAME,
        "Pick the game folder above")
    add("patcher", "patch", "FFVII Rebirth Mesh Patcher", os.path.isdir(os.path.join(PATCHER, "meshedit")), PATCHER,
        "Install it into End\\Binaries\\Win64 with Vortex or by hand", NEXUS["Mesh Patcher"])
    import crashguard
    cg = crashguard.status(GAME)
    add("crashguard", "patch", "Costume-change and weapon-swap crash fix", cg == "ok",
        {"ok": "on (UE4SS mod CrashGuard)", "game-updated": "not available for this game version"}.get(cg, cg),
        {"game-updated": "The game was updated, so the fix can't be applied safely; check for a newer Wardrobe VII",
         "no-ue4ss": "Needs UE4SS, which comes with most Rebirth mod setups",
         "off": "Turned off in ue4ss\\Mods\\mods.txt; Setup turns it back on"}.get(cg, "Setup installs it"),
        auto=cg in ("missing", "stale", "off"), optional=cg in ("no-ue4ss", "game-updated"))
    dc = os.path.isdir(os.path.join(MODS, "Dresscode")) and os.path.isdir(os.path.join(MODS, "FF7RML"))
    add("dresscode", "to_rebirth", "DressCode and Reunion Mod Loader", dc, os.path.join(MODS, "Dresscode"),
        "Install both into End\\Mods", NEXUS["Dresscode"])
    tpl = templates(quick=True)
    add("templates", "to_rebirth", "Character templates", bool(tpl),
        ", ".join(tpl) or "none", "Install the Intergrade template of each character you convert",
        TEMPLATE_PAGES.get("Tifa"))
    add("texconv", "to_rebirth", "texconv (DirectXTex)", os.path.isfile(TEXCONV), TEXCONV,
        "Setup downloads it", auto=True)
    rm = os.path.isdir(remake_paks())
    add("remake", "to_remake", "FINAL FANTASY VII REMAKE INTERGRADE", rm, settings().get("remake") or REMAKE,
        "Only needed to use Remake: pick its folder above", optional=not rm)
    rc = remake_cache_info()
    add("remake_cache", "to_remake", "Remake character files", rc, ", ".join(rc) if rc else "not copied yet",
        "Setup copies them from your own Remake install", auto=rm and not rc, optional=not rm)
    bs = os.path.isdir(os.path.join(GAME, "End", "Binaries", "Win64", "BodySliders Presets"))
    add("bodysliders", "extras", "BodySliders (body presets)", bs, "installed" if bs else "not installed",
        "Only needed for body presets", NEXUS["BodySliders"], optional=True)
    import npcphysics
    nst = npcphysics.status(GAME)
    nlv = {l["id"]: l["label"] for l in npcphysics.LEVELS}.get(nst["level"])
    add("npcphysics", "extras", "NPC body physics (Kyrie, Madam M)", nst["state"] == "on",
        {"on": f"{nlv}: replaces the breast physics of Kyrie and Madam M and every outfit on their bodies",
         "modified": "installed, but changed by hand or by an older version"}.get(nst["state"], "off: the game's own physics"),
        "Off. Tuned bounce for outfits built on Kyrie's or Madam M's body (Aerith FOMOD, Enhanced NPCs); "
        "click Choose... to pick a strength (command line: npc-physics)", optional=True)
    add("sevenzip", "extras", "7-Zip (.rar and .7z downloads)", os.path.isfile(SEVENZIP),
        SEVENZIP if os.path.isfile(SEVENZIP) else "downloaded the first time a .rar or .7z is opened",
        "Downloaded automatically when needed", auto=False, optional=True)
    return out


def requirements():
    """[(name, ok, detail, how to fix)] for the command line check; optional parts are named so."""
    return [((c["name"] + " (optional)") if c["optional"] else c["name"], c["ok"], c["detail"],
             (c["fix"] + (": " + c["url"] if c["url"] else "")) if not c["ok"] else "") for c in components()]


def missing_for(feature):
    """Names of the required components a feature still lacks."""
    order = [k for k, _ in FEATURES]
    need = {"manage": {"core", "manage"}, "patch": {"core", "manage", "patch"},
            "to_rebirth": {"core", "manage", "patch", "to_rebirth"},
            "to_remake": {"core", "manage", "patch", "to_remake"}}.get(feature, {feature})
    return [c["name"] for c in components() if c["feature"] in need and not c["ok"] and not c["optional"]
            and c["key"] not in ("texconv", "remake_cache", "crashguard") and c["feature"] in order]


# ------------------------------------------------------------------ Remake cache
def settings():
    try: return json.load(open(SETTINGS, encoding="utf-8"))
    except (OSError, ValueError): return {}


def save_settings(**kw):
    s = settings(); s.update({k: v for k, v in kw.items() if v is not None})
    json.dump(s, open(SETTINGS, "w", encoding="utf-8"), indent=1)


def remake_paks(remake=None):
    return os.path.join(remake or settings().get("remake") or REMAKE, "End", "Content", "Paks")


def remake_cache_info():
    """Characters whose vanilla Remake files are cached."""
    try: return json.load(open(os.path.join(REMAKE_CACHE, "cached.json"), encoding="utf-8"))["characters"]
    except (OSError, ValueError, KeyError): return []


def _reader_env(key):
    env = dict(os.environ); env["WARDROBE_AES"] = key
    return env


def check_key(key, remake=None, log=print):
    """True when the key opens the installed Remake's paks."""
    paks = remake_paks(remake)
    if not glob.glob(os.path.join(paks, "*.pak")): raise WardrobeError(f"no Remake paks found in {paks}")
    key = key.strip()
    if not re.fullmatch(r"(0x)?[0-9A-Fa-f]{64}", key): raise WardrobeError("the key should be 64 hex digits (optionally starting with 0x)")
    r = subprocess.run([READER, paks, "remake", "keycheck"], capture_output=True, text=True, errors="replace", env=_reader_env(key))
    m = re.search(r"files: (\d+)", r.stdout)
    return bool(m and int(m.group(1)) > 1000)


def ensure_aesdumpster(log=print):
    """AESDumpster (github.com/GHFear/AESDumpster) is not bundled: it has no license that allows
    redistribution, so it is fetched from its own GitHub release on first use and checked by hash."""
    if os.path.isfile(AESDUMPSTER): return AESDUMPSTER
    import urllib.request
    log(f"Downloading AESDumpster 1.2.5 (48 KB) from {AESDUMPSTER_URL}")
    data = urllib.request.urlopen(AESDUMPSTER_URL, timeout=60).read()
    if hashlib.sha256(data).hexdigest().upper() != AESDUMPSTER_SHA256:
        raise WardrobeError("the AESDumpster download does not match the expected file; not running it")
    os.makedirs(os.path.dirname(AESDUMPSTER), exist_ok=True)
    open(AESDUMPSTER, "wb").write(data)
    return AESDUMPSTER


def find_remake_key(remake=None, log=print):
    """Read the AES key out of the user's own installed Remake exe and return the one that opens its paks."""
    exe = os.path.join(remake or settings().get("remake") or REMAKE, "End", "Binaries", "Win64", "ff7remake_.exe")
    if not os.path.isfile(exe): raise WardrobeError(f"Remake's game program was not found: {exe}")
    tool = ensure_aesdumpster(log)
    log(f"Looking for the key in {exe}")
    try:
        r = subprocess.run([tool, exe], capture_output=True, text=True, errors="replace",
                           stdin=subprocess.DEVNULL, timeout=300, cwd=os.path.dirname(tool))
        text = r.stdout + r.stderr
    except subprocess.TimeoutExpired as e:
        text = (e.stdout or b"").decode(errors="replace") if isinstance(e.stdout, bytes) else (e.stdout or "")
    cands = list(dict.fromkeys(m.upper() for m in re.findall(r"(?<![0-9A-Fa-f])(?:0x)?([0-9A-Fa-f]{64})(?![0-9A-Fa-f])", text)))
    log(f"  {len(cands)} candidate key(s); testing each against your paks")
    for c in cands:
        if check_key("0x" + c, remake, log):
            log("  found the key that opens your Remake paks")
            return "0x" + c
    raise WardrobeError("AESDumpster found no key that opens your Remake paks; enter it by hand (Help: Getting your Remake key)")


def cache_remake(key=None, characters=None, remake=None, textures_only=False, log=print):
    """Copy the vanilla Remake player-character files (models, materials, textures) into REMAKE_CACHE.
    The key is the user's own (typed, or read from their own exe); it is kept only in settings.json on this PC."""
    key = (key or os.environ.get("WARDROBE_AES") or settings().get("remake_key") or "").strip()
    if not key:
        key = find_remake_key(remake, log)
    else:
        log("Checking the key against your Remake install")
        if not check_key(key, remake, log): raise WardrobeError("that key does not open your Remake paks")
    save_settings(remake_key=key, remake=remake)
    want = [c.capitalize() for c in characters] if characters else list(CHARACTERS.values())
    ids = {v: k for k, v in CHARACTERS.items()}
    bad = [c for c in want if c not in ids]
    if bad: raise WardrobeError(f"Remake has no player id for {', '.join(bad)}")
    only = r"/(Texture|Textures|Material|Materials|MaterialInstance)/" if textures_only else r"\.(uasset|uexp|ubulk|uptnl)$"
    done = set(remake_cache_info())
    for c in want:
        log(f"Caching vanilla {c} ({ids[c]}) from Remake ... this can take a few minutes")
        r = subprocess.run([READER, remake_paks(remake), "remake", "extract", f"Character/Player/{ids[c]}", REMAKE_CACHE, only],
                           capture_output=True, text=True, errors="replace", env=_reader_env(key))
        if r.returncode: raise WardrobeError("WardrobeReader extract failed:\n  " + "\n  ".join((r.stderr or r.stdout).strip().splitlines()[-6:]))
        n = r.stdout.count("\n  ")
        log(f"  {n} files")
        if n: done.add(c)
    os.makedirs(REMAKE_CACHE, exist_ok=True)
    json.dump({"characters": sorted(done), "textures_only": textures_only, "time": time.strftime("%Y-%m-%d %H:%M")},
              open(os.path.join(REMAKE_CACHE, "cached.json"), "w", encoding="utf-8"), indent=1)
    log(f"Remake cache ready: {REMAKE_CACHE}")
    return sorted(done)


def templates(quick=False):
    """{character: template mod folder name} for every installed template."""
    found = {}
    if not os.path.isdir(MODS): return found
    for c in list(CHARACTERS.values()) + list(EXTRA_TEMPLATES):
        d = EXTRA_TEMPLATES.get(c, f"{c}_Integrade")
        if glob.glob(os.path.join(MODS, d, "Content", "Paks", "WindowsNoEditor", "*.utoc")):
            found[c] = d
    return found


def _template_character(folder):
    """Character for an installed Integrade template, including outfit variants."""
    low = folder.casefold()
    for character in list(CHARACTERS.values()) + list(EXTRA_TEMPLATES):
        prefix = EXTRA_TEMPLATES.get(character, f"{character}_Integrade").casefold()
        if low == prefix or low.startswith(prefix + "_"):
            return character
    return None


def update_templates(log=print):
    """Update installed Integrade template meshes to Rebirth 1.005, backing up each first."""
    import retrofit as rf

    folders = sorted(glob.glob(os.path.join(MODS, "*")))
    outdated, unreadable = [], []
    for folder in folders:
        if not os.path.isdir(folder):
            continue
        character = _template_character(os.path.basename(folder))
        if not character:
            continue
        for utoc in sorted(glob.glob(os.path.join(folder, "Content", "Paks", "WindowsNoEditor", "*.utoc"))):
            try:
                fmt = rf.mf.utoc_format(utoc)
            except Exception as exc:
                unreadable.append(f"{os.path.basename(folder)} ({type(exc).__name__})")
                continue
            if fmt == rf.mf.OLD:
                name = os.path.basename(folder)
                outdated.append(dict(name=name, label=name, path=folder, utoc=utoc,
                                     format=fmt, character=character))
            elif fmt == rf.mf.ERR:
                unreadable.append(f"{os.path.basename(folder)} (mesh format unreadable)")

    if unreadable:
        log("Could not check these Integrade templates: " + ", ".join(unreadable))
    if not outdated:
        log("No installed Integrade templates need a 1.005 update.")
        return [], []

    updated, failed = [], []
    for index, candidate in enumerate(outdated, 1):
        log(f"[{index}/{len(outdated)}] {candidate['label']}")
        try:
            rf.update_format(candidate, OUT, BACKUPS, PATCHER, record_install,
                             log=lambda line: log("  " + line),
                             original=original_backup(candidate, lambda line: log("  " + line)))
            updated.append(candidate)
        except (RuntimeError, OSError, ValueError) as exc:
            log(f"  FAILED: {exc}")
            failed.append(candidate)
    log(f"Template update: {len(updated)} updated" +
        (f", {len(failed)} failed" if failed else ""))
    return updated, failed


def template_looks(character):
    import convert, iostore, rename
    d = os.path.join(MODS, templates()[character])
    toc = iostore.Toc(glob.glob(os.path.join(d, "Content", "Paks", "WindowsNoEditor", "*.utoc"))[0])
    try:
        pk = rename.read_packages(toc)
        pda = next(pid for pid, p in pk.items() if p["name"].endswith("/PDA_ModData_Character"))
        return [n.strip() for n, _ in convert.template_looks(toc.read(pk[pda]["chunk"]))]
    finally:
        toc.close()


# ------------------------------------------------------------------ input
def _run(cmd, log, what):
    r = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    if r.returncode:
        tail = (r.stderr or r.stdout).strip().splitlines()[-6:]
        raise WardrobeError(f"{what} failed:\n  " + "\n  ".join(tail))
    return r.stdout


def extract_archive(src, dst, log=print):
    """Unpack a .zip (built in) or a .rar / .7z (7-Zip, downloaded by Setup the first time one is needed)."""
    os.makedirs(dst, exist_ok=True)
    if src.lower().endswith(".zip"):
        import zipfile
        root = os.path.realpath(dst)
        try:
            with zipfile.ZipFile(src) as z:
                for info in z.infolist():
                    target = os.path.realpath(os.path.join(dst, info.filename))
                    if os.path.commonpath((root, target)) != root:
                        raise WardrobeError(f"{os.path.basename(src)} holds a file outside its own folder ({info.filename}); not extracting it")
                z.extractall(dst)
            return dst
        except (zipfile.BadZipFile, NotImplementedError) as e:
            if not os.path.isfile(SEVENZIP): raise WardrobeError(f"{os.path.basename(src)} could not be opened ({e})")
            log(f"  the built-in unzip could not read it ({e}); trying 7-Zip")
    if not os.path.isfile(SEVENZIP):
        ensure_sevenzip(log)
    _run([SEVENZIP, "x", "-y", f"-o{dst}", src], log, "7-Zip")
    return dst


def ensure_sevenzip(log=print):
    """Download 7-Zip into the tools folder (only .rar and .7z downloads need it)."""
    global SEVENZIP
    if os.path.isfile(SEVENZIP): return SEVENZIP
    log("Opening .rar and .7z files needs 7-Zip; downloading it once")
    dl = os.path.join(TOOLS, "downloads")
    zr = _download("7zr", dl, log); inst = _download("7z", dl, log)
    dst = os.path.join(TOOLS, "7-Zip")
    _run([zr, "x", "-y", f"-o{dst}", inst], log, "7zr")
    SEVENZIP = os.path.join(dst, "7z.exe")
    if not os.path.isfile(SEVENZIP): raise WardrobeError("7-Zip did not unpack as expected")
    shutil.rmtree(dl, ignore_errors=True)
    log(f"7-Zip -> {dst}")
    return SEVENZIP


def ensure_texconv(log=print):
    """Download texconv (DirectXTex) into the tools folder; texture conversion needs it."""
    global TEXCONV
    if os.path.isfile(TEXCONV): return TEXCONV
    dl = os.path.join(TOOLS, "downloads")
    f = _download("texconv", dl, log); TEXCONV = os.path.join(TOOLS, "texconv.exe"); shutil.copy2(f, TEXCONV)
    os.environ["WARDROBE_TEXCONV"] = TEXCONV
    shutil.rmtree(dl, ignore_errors=True)
    log(f"texconv -> {TEXCONV}")
    return TEXCONV


def stage(source, log=print):
    """Unpack a mod into the cache: returns (work dir, raw dir, [pak names])."""
    source = os.path.abspath(source)
    if not os.path.exists(source): raise WardrobeError(f"not found: {source}")
    h = hashlib.md5()
    files = []
    if os.path.isdir(source):
        files = [p for p in glob.glob(os.path.join(source, "**", "*"), recursive=True)
                 if p.lower().endswith((".pak", ".utoc", ".ucas", ".sig") + ARCHIVES)]
    else:
        files = [source]
    if not files: raise WardrobeError(f"no .pak (or archive) found in {source}")
    for f in sorted(files): h.update(f.encode()); h.update(str(os.path.getsize(f)).encode()); h.update(str(os.path.getmtime(f)).encode())
    work = os.path.join(CACHE, re.sub(r"\W+", "_", os.path.splitext(os.path.basename(source))[0])[:40] + "_" + h.hexdigest()[:8])
    paks_dir, raw = os.path.join(work, "paks"), os.path.join(work, "raw")
    if os.path.isfile(os.path.join(work, "staged.ok")):
        log(f"Using cached unpack: {work}")
        return work, raw, sorted(os.path.basename(p) for p in glob.glob(os.path.join(paks_dir, "*.pak")))
    shutil.rmtree(work, ignore_errors=True); os.makedirs(paks_dir)
    for f in files:
        if f.lower().endswith(ARCHIVES):
            log(f"Extracting {os.path.basename(f)}")
            tmp = os.path.join(work, "archive")
            extract_archive(f, tmp, log)
            for p in glob.glob(os.path.join(tmp, "**", "*"), recursive=True):
                if p.lower().endswith((".pak", ".utoc", ".ucas", ".sig")): shutil.copy2(p, paks_dir)
            shutil.rmtree(tmp, ignore_errors=True)
        else:
            shutil.copy2(f, paks_dir)
    paks = sorted(os.path.basename(p) for p in glob.glob(os.path.join(paks_dir, "*.pak")))
    if not paks: raise WardrobeError(f"no .pak inside {source}")
    log(f"Reading {', '.join(paks)}")
    _run([READER, paks_dir, "remake", "extract", "/", raw], log, "WardrobeReader extract")
    open(os.path.join(work, "staged.ok"), "w").write(source)
    return work, raw, paks


def find_meshes(raw):
    """Skeletal mesh candidates, best first: [dict(path, object, size, character)]."""
    out = []
    for ua in glob.glob(os.path.join(raw, "**", "*.uasset"), recursive=True):
        if re.search(r"[\\/](BluePrint|Blueprints?|Animation|Effect)[\\/]", ua, re.I): continue
        if b"SkeletalMesh" not in open(ua, "rb").read(): continue
        name = os.path.splitext(os.path.basename(ua))[0]
        if re.search(r"(_Physics|_PhysicsAsset|_Skeleton|_PA|_Phy|_AnimBP|_ABP)$", name, re.I) or name.startswith(("PA_", "SK_Skel", "ABP_")):
            continue
        rel = os.path.relpath(ua, raw).replace("\\", "/")[:-len(".uasset")]
        size = sum(os.path.getsize(rel_) for rel_ in glob.glob(ua[:-7] + ".u*"))
        m = re.search(r"PC(\d{4})", rel)
        out.append(dict(path=ua, object=f"{rel}.{name}", name=name, size=size,
                        character=CHARACTERS.get(f"PC{m.group(1)}") if m else None,
                        model=("/Model/" in rel)))
    # the standard costume slot (PC0005_00) first, then the biggest mesh
    std = lambda m: bool(re.search(r"PC\d{4}_00[_/]", m["object"] + "/"))
    out.sort(key=lambda m: (m["model"], m["character"] is not None, std(m), m["size"]), reverse=True)
    return out


def export_mesh(work, raw, mesh, log=print):
    paks_dir = os.path.join(work, "paks")
    d = os.path.join(work, "mesh_" + re.sub(r"\W+", "_", mesh["name"]))
    if not os.path.isfile(os.path.join(d, "mesh.json")):
        log(f"Exporting mesh {mesh['object']}")
        _run([READER, paks_dir, "remake", mesh["object"], d], log, "WardrobeReader mesh export")
    if not os.path.isfile(os.path.join(d, "mesh.json")):
        raise WardrobeError(f"{mesh['name']} could not be read as a skeletal mesh")
    return d


def default_name(source, character):
    base = os.path.splitext(os.path.basename(os.path.abspath(source).rstrip("\\/")))[0]
    base = re.sub(r"-\d+(-\d+)*$", "", base)                 # Nexus download suffix (-908-1-0-1650986822)
    base = re.sub(r"\s+\d+\s+[\d.]+\s+\d{4}-\d\d-\d\dT\S*(\s+\w+)?$", "", base)   # newer: " 2149 1 2026-06-14T03-26Z 2fC8G1qdX"
    base = re.sub(r"^z+|_P$", "", base, flags=re.I)          # load-order prefix, _P
    base = re.sub(r"[^A-Za-z0-9]+", "_", base).strip("_")
    base = re.sub(r"(_v?\d+)+$", "", base, flags=re.I).strip("_") or "Costume"   # version numbers
    if character and not base.lower().startswith(character.lower()): base = f"{character}_{base}"
    return base[:48]


def inspect(source, log=print):
    work, raw, paks = stage(source, log)
    meshes = find_meshes(raw)
    if not meshes: raise WardrobeError("no skeletal mesh found in this mod (texture-only mods are not supported yet)")
    return dict(work=work, raw=raw, paks=paks, meshes=meshes)


def cache_needs(source, log=lambda s: None, info=None):
    """Which parts of a costume need the Remake cache: dict(character, parts=[(slot, tris %)],
    needs=bool, headerless=[...]). Parts whose material the mod does not ship are drawn with
    Remake's vanilla textures; without the cache they keep the Rebirth template's pictures,
    which belong to other UVs and look scrambled."""
    import convert, readerio
    info = info or inspect(source, log)
    m = info["meshes"][0]
    src = readerio.load(export_mesh(info["work"], info["raw"], m, log))
    remake = convert.find_remake_textures(info["raw"])
    prefix = convert.source_prefix(remake, src)
    sets = convert.source_sets(src, info["raw"], remake, prefix)
    tri = [0] * len(src["materials"])
    for sct in src["sections"]: tri[sct["material"]] += sct.get("triangles", sct.get("numTriangles", 0))
    total = sum(tri) or 1
    parts = [(mt["slot"], 100.0 * tri[i] / total) for i, mt in enumerate(src["materials"])
             if not sets[i][0] and tri[i] > convert.STUB_TRIS]
    parts.sort(key=lambda x: -x[1])
    face = lambda slot: any(k in slot.lower() for k in convert.NOT_SKIN_TARGET)
    major = [(a, b) for a, b in parts if not face(a) and b >= 2.0]
    return dict(character=m["character"], mesh=m["name"], parts=parts, major=major,
                needs=bool(major), minor=bool(parts) and not major,
                headerless=convert.headerless(info["raw"]),
                cached=(m["character"] in remake_cache_info()))


def scan(paths, log=print):
    """Report, for each mod file or folder, whether it needs the Remake cache."""
    files = []
    for p in paths:
        if os.path.isdir(p) and not glob.glob(os.path.join(p, "*.pak")):
            files += sorted(f for f in glob.glob(os.path.join(p, "*")) if f.lower().endswith((".pak",) + ARCHIVES))
        else:
            files.append(p)
    out = []
    for f in files:
        try:
            r = cache_needs(f)
        except WardrobeError as e:
            log(f"[skip ] {os.path.basename(f)}: {e}"); continue
        tag = "CACHE" if r["needs"] else "face " if r["minor"] else "ok   "
        show = r["major"] if r["needs"] else r["parts"]
        parts = ", ".join(f"{s} {p:.0f}%" for s, p in show[:6]) + (" ..." if len(show) > 6 else "")
        state = " (cached on this PC)" if r["cached"] else " (NOT cached yet: run cache-remake)"
        msg = (f": needs the Remake cache for {parts}{state}" if r["needs"] else
               f": only face parts are vanilla ({parts}); fine without the cache, better with it" if r["minor"] else
               ": the mod ships every texture")
        log(f"[{tag}] {os.path.basename(f)}  {r['character'] or '?'}{msg}")
        out.append((f, r))
    return out


# ------------------------------------------------------------------ convert
def run(source, character=None, look=0, name=None, display=None, install=False, mesh=None,
        out=OUT, cap=None, log=print, physics=None, regions=None):
    missing = [n for n in missing_for("to_rebirth") if n != "DressCode and Reunion Mod Loader"]
    if missing: raise WardrobeError("missing requirements: " + ", ".join(missing) + " (see Setup)")
    ensure_texconv(log)
    info = inspect(source, log)
    meshes = info["meshes"]
    if mesh:
        pick = [m for m in meshes if mesh.lower() in m["object"].lower()]
        if not pick: raise WardrobeError(f"no mesh matching {mesh!r}; found: " + ", ".join(m["name"] for m in meshes))
        m = pick[0]
    else:
        m = meshes[0]
    if len(meshes) > 1:
        log("Meshes in this mod: " + ", ".join(x["name"] + (" (using)" if x is m else "") for x in meshes)
            + "  [choose another with --mesh]")
    character = character or m["character"]
    if not character:
        raise WardrobeError("could not tell which character this is; pass --character (Cloud, Barret, Tifa, Aerith, Yuffie)")
    character = character.capitalize()
    tpl = templates()
    if character not in tpl:
        raise WardrobeError(f"no DressCode template installed for {character}; install {character}_Integrade into {MODS}")
    log(f"Character {character} (template {tpl[character]})")
    mesh_dir = export_mesh(info["work"], info["raw"], m, log)
    name = re.sub(r"[^A-Za-z0-9_]", "_", name or default_name(source, character))
    if name.lower() in {t.lower() for t in tpl.values()} or name.lower() == "dresscode":
        raise WardrobeError(f"{name} is the name of a template or DressCode itself; choose another --name")
    import convert
    kw = dict(display_name=display, log=log, look=look)
    if cap: kw["cap"] = cap
    tex = info["raw"]
    if character in remake_cache_info():
        tex = [info["raw"], REMAKE_CACHE]
        log("Parts the mod leaves vanilla take their textures from your Remake cache")
    elif character in CHARACTERS.values():
        log("Tip: parts the mod leaves vanilla keep template textures; cache Remake (Convert tab) to fix that")
    res = convert.convert(os.path.join(MODS, tpl[character]), mesh_dir, tex, out, name, **kw)
    res["character"] = character
    if res["problems"]:
        raise WardrobeError("the output failed verification, it was not installed: " + "; ".join(map(str, res["problems"][:5])))
    res["body_physics"] = False
    if physics is None: physics = physics_default(character)
    if not physics and not physics_default(character):
        log("Body physics: off by default for this character (turn it on with --physics)")
    if physics:
        import physics as phys
        if physics_supported(character):
            try:
                res["body_physics"] = phys.apply(res["mod"], log, regions)
            except Exception as e:
                log(f"Warning: body physics could not be added ({e}); the costume works without it")
    json.dump(dict(tool="WardrobeVII", source=os.path.abspath(source), character=character, look=res["look"],
                   body_physics=res["body_physics"], time=time.strftime("%Y-%m-%d %H:%M")),
              open(os.path.join(res["mod"], MARKER), "w", encoding="utf-8"), indent=1)
    log(f"Output: {res['mod']}")
    if install: res["installed"] = install_mod(res["mod"], log)
    return res


# ------------------------------------------------------------------ install / uninstall
MARKER = "wardrobe.json"                                    # written into every mod this tool makes
MANIFEST = os.path.join(ROOT, "installed.json")        # what this tool installed, on this PC
SCAN_CACHE = os.path.join(ROOT, "scan_cache.json")     # costume scan results, per container (size + date)
PHYSICS_ASSIGNMENTS = os.path.join(ROOT, "physics_assignments.json")


def physics_assignments():
    """Persistent character defaults; per-costume overrides remain in installed.json."""
    try:
        with open(PHYSICS_ASSIGNMENTS, encoding="utf-8") as stream:
            data = json.load(stream)
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    data.setdefault("schema_version", 1)
    data.setdefault("character_defaults", {})
    return data


def _save_physics_assignments(data):
    parent = os.path.dirname(PHYSICS_ASSIGNMENTS) or "."
    os.makedirs(parent, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix=".physics_assignments_", suffix=".json", dir=parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(data, stream, indent=2, sort_keys=True)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, PHYSICS_ASSIGNMENTS)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def _character_id(character):
    import retrofit
    key = _key(character)
    for pc_id, name in retrofit.PC.items():
        if _key(name) == key or _key(pc_id) == key:
            return pc_id
    raise WardrobeError(f"Unknown character {character!r}; use a character detected by Wardrobe VII")


def character_physics_defaults():
    defaults = physics_assignments().get("character_defaults", {})
    return dict(defaults) if isinstance(defaults, dict) else {}


def manifest():
    try:
        with open(MANIFEST, encoding="utf-8") as stream:
            data = json.load(stream)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_manifest(m):
    parent = os.path.dirname(MANIFEST) or "."
    os.makedirs(parent, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix=".installed_", suffix=".json", dir=parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(m, stream, indent=1)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, MANIFEST)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def install_mod(mod, log=print):
    name = os.path.basename(mod.rstrip("\\/"))
    dst = os.path.join(MODS, name)
    if name.lower() in {t.lower() for t in templates().values()} | {"dresscode"}:
        raise WardrobeError(f"{name} is a template or DressCode itself; not overwriting it")
    bk = None
    if os.path.exists(dst):
        bk = os.path.join(BACKUPS, f"{name}_before_install_{time.strftime('%Y%m%d_%H%M%S')}")
        shutil.copytree(dst, bk)
        log(f"Backed up the installed {name} to {bk}")
        shutil.rmtree(dst)
    shutil.copytree(mod, dst)
    info = {}
    try: info = json.load(open(os.path.join(dst, MARKER), encoding="utf-8"))
    except (OSError, ValueError): pass
    extra = []
    if info.get("body_physics"):
        import physics
        extra.append(physics.ensure_container(GAME, BACKUPS, log))
    m = manifest()
    prev = m.get(name, {})
    m[name] = dict(path=dst, time=time.strftime("%Y-%m-%d %H:%M"), source=info.get("source"),
                   character=info.get("character"), backup=bk if bk else prev.get("backup"),
                   first_install=prev.get("first_install", not bk), shared=extra)
    _save_manifest(m)
    log(f"Installed to {dst}  (restart the game; pick it in DressCode)")
    return dst


def installed():
    """{name: record} for every costume this tool installed that is still there
    (the manifest, plus any End\\Mods folder carrying the tool's marker)."""
    m = {k: v for k, v in manifest().items()
         if v.get("kind") != "physics_model" and os.path.isdir(v.get("path", ""))}
    for mk in glob.glob(os.path.join(MODS, "*", MARKER)) + glob.glob(os.path.join(GAME, "End", "WardrobeVII_Disabled", "Mods", "*", MARKER)):
        n = os.path.basename(os.path.dirname(mk))
        m.setdefault(n, dict(path=os.path.dirname(mk)))
    return m


def backup_folder_size(folder=None):
    """Return the total bytes in the backup folder, excluding symbolic links."""
    path = os.fspath(folder or BACKUPS)
    try:
        os.stat(path)
    except FileNotFoundError:
        return 0
    if not os.path.isdir(path):
        raise NotADirectoryError(path)

    def size(directory):
        total = 0
        with os.scandir(directory) as entries:
            for entry in entries:
                if entry.is_file(follow_symlinks=False):
                    total += entry.stat(follow_symlinks=False).st_size
                elif entry.is_dir(follow_symlinks=False):
                    total += size(entry.path)
        return total

    return size(path)


def uninstall(name, restore=False, log=print):
    """Remove a costume this tool installed. A copy goes to the backups folder first.
    restore=True puts back what was there before the tool's first install of that name."""
    have = installed()
    hit = next((k for k in have if k.lower() == name.lower()), None)
    if hit is None:
        raise WardrobeError(f"{name} was not installed by this tool (installed: {', '.join(sorted(have)) or 'none'})")
    rec = have[hit]; dst = rec["path"]
    if rec.get("inplace"):                      # physics or 1.005 update applied to someone else's mod: put its files back
        # every change goes at once: the costume returns to its original files
        restore_costume(dict(utoc=rec["utoc"], path=rec["path"], label=rec.get("label") or hit), log)
        bk, used = rec.get("backup"), bool(rec.get("body_physics"))
    else:
        bk = os.path.join(BACKUPS, f"{os.path.basename(dst)}_uninstalled_{time.strftime('%Y%m%d_%H%M%S')}")
        shutil.copytree(dst, bk); shutil.rmtree(dst)
        log(f"Removed {dst} (a copy is in {bk})")
        used = _marker(bk).get("body_physics")
        if rec.get("kind") == "added":
            m = manifest(); pre = os.path.normcase(os.path.abspath(dst)) + os.sep
            removed_models = []
            for k in [k for k, v in m.items()
                      if (v.get("inplace") or v.get("kind") == "physics_model")
                      and os.path.normcase(os.path.abspath(v.get("utoc") or "")).startswith(pre)]:
                if m[k].get("kind") == "physics_model": removed_models.append(m[k].get("model_id"))
                used = used or _uses_physics(m[k]); m.pop(k)
            _save_manifest(m)
            for model_id in removed_models: _remove_unused_model_container(model_id)
        if restore and rec.get("backup") and os.path.isdir(rec["backup"]) and not rec.get("first_install", True):
            shutil.copytree(rec["backup"], dst)
            log(f"Restored the earlier copy from {rec['backup']}")
    m = manifest(); m.pop(hit, None); _save_manifest(m)
    # the shared physics container goes once no installed costume needs it
    import physics
    left = [k for k, v in installed().items() if _uses_physics(v)]
    pc = os.path.join(GAME, "End", "Content", "Paks", "~mods", physics.CONTAINER_DIR)
    if not left and os.path.isdir(pc) and used and not _other_physics_users(pc):
        shutil.rmtree(pc)                       # Wardrobe VII's own bundled files; Setup puts them back
        log(f"Removed the shared body physics container (no installed costume uses it)")
    log("Restart the game for the change to show.")
    return bk


def _norm(p):
    return os.path.normcase(os.path.abspath(p)) if p else ""


def records_for(c):
    """Manifest records that belong to one costume from the costume list:
    dict(installed=name or None, patches=[names], model=name or None)."""
    out = dict(installed=None, patches=[], model=None)
    path, utoc = _norm(c.get("path")), _norm(c.get("utoc"))
    for name, rec in manifest().items():
        if rec.get("kind") == "physics_model":
            if _norm(rec.get("utoc")) == utoc: out["model"] = name
        elif rec.get("inplace"):
            if _norm(rec.get("utoc")) == utoc: out["patches"].append(name)
        elif path and (_norm(rec.get("path")) == path or
                       (c.get("kind") == "replacer" and _norm(rec.get("path")) == _norm(os.path.dirname(c.get("utoc") or "")))):
            out["installed"] = name
    if not out["installed"] and c.get("made") and os.path.isfile(os.path.join(c.get("path", ""), MARKER)):
        out["installed"] = os.path.basename(c["path"].rstrip("\\/"))
    # the physics patch is undone before the 1.005 update it was added on top of
    out["patches"].sort(key=lambda n: manifest().get(n, {}).get("kind") == "format")
    return out


def restore_costume(c, log=print):
    """Put a costume back to its original files: undoes every change Wardrobe VII made to it
    (physics model, body physics, 1.005 update) at once, from its one original-files backup."""
    import originals, retrofit as rf
    recs = costume_records(c["utoc"])
    if not recs:
        raise WardrobeError(f"{c['label']}: Wardrobe VII has not changed this costume")
    try:
        original_backup(c, log)
        originals.restore(c["utoc"], c["path"], BACKUPS, rf._replace_all, log)
    except (RuntimeError, OSError) as exc:
        raise WardrobeError(str(exc)) from exc
    m = manifest()
    for k in recs: m.pop(k, None)
    _save_manifest(m)
    for r in recs.values():
        if r.get("kind") == "physics_model": _remove_unused_model_container(r.get("model_id"))
    log(f"{c['label']}: restored to its original files. Restart the game for the change to show.")
    return c


def remove_costume(c, log=print):
    """Uninstall a costume from the list. Ones Wardrobe VII installed go through uninstall();
    any other mod is copied to the backups folder and then removed, unless Vortex manages it."""
    import manage
    recs = records_for(c)
    if recs["model"] or recs["patches"]:
        restore_costume(c, log)
    if recs["installed"]:
        return uninstall(recs["installed"], log=log)
    if c.get("game") == "Remake":
        top = c["path"]
    elif c.get("kind") == "dresscode":
        top = c["path"]
    else:
        top = os.path.dirname(c["utoc"])
    if os.path.isfile(os.path.join(top, manage.VORTEX_MARK)) or manage.vortex_of(top):
        raise WardrobeError(f"{c['label']} is managed by Vortex; remove it in Vortex instead (nothing was changed)")
    root = _norm(top)
    protected = {_norm(MODS), _norm(os.path.join(GAME, "End", "Content", "Paks", "~mods")), _norm(GAME)}
    if root in protected or not os.path.exists(top):
        raise WardrobeError(f"{c['label']}: can't tell which files belong to it; remove it by hand")
    bk = os.path.join(BACKUPS, f"{os.path.basename(top.rstrip(chr(92) + '/'))}_removed_{time.strftime('%Y%m%d_%H%M%S')}")
    if os.path.isfile(top):
        os.makedirs(bk); base = os.path.splitext(top)[0]
        for e in (".pak", ".sig", ".utoc", ".ucas"):
            if os.path.isfile(base + e): shutil.copy2(base + e, bk); os.remove(base + e)
    else:
        shutil.copytree(top, bk); shutil.rmtree(top)
    log(f"Removed {c['label']} (a copy is in {bk}). Restart the game for the change to show.")
    return bk


def backup_usage():
    """(total bytes, bytes that hold originals of patched costumes) in the backups folder."""
    keep = _kept_backups(False)
    total = backup_folder_size()
    held = sum(backup_folder_size(p) for p in keep if os.path.isdir(p))
    return total, held


def consolidate_backups(log=print):
    """Give every costume Wardrobe VII changed its one original-files backup (adopting the oldest
    backup an earlier version made for it), so the per-change backups are no longer needed."""
    done = set()
    for rec in list(manifest().values()):
        u = rec.get("utoc")
        if not u or not rec.get("path") or _norm(u) in done: continue
        if not (rec.get("inplace") or rec.get("kind") == "physics_model"): continue
        done.add(_norm(u))
        if not os.path.isfile(u): continue
        try: original_backup(dict(utoc=u, path=rec["path"], label=rec.get("label") or u), log)
        except (RuntimeError, OSError) as e: log(f"Warning: {rec.get('label') or u}: {e}")
    return len(done)


def _kept_backups(include_originals):
    keep = set()
    for rec in manifest().values():
        bk = rec.get("backup")
        if not bk: continue
        if rec.get("kind") == "physics_model" or (rec.get("inplace") and not include_originals):
            keep.add(_norm(bk))
    return keep


def clear_backups(include_originals=False, log=print):
    """Delete the backups folder's contents. Each costume Wardrobe VII changed keeps its one
    original-files backup (Restore original needs it) unless include_originals is set; then those
    costumes simply keep their current files. Returns the bytes freed."""
    import originals
    if not os.path.isdir(BACKUPS): return 0
    if not include_originals: consolidate_backups(log)
    keep = _kept_backups(include_originals)
    freed = 0
    orig_root = os.path.join(BACKUPS, originals.DIRNAME)
    import retrofit as rf
    skip = {originals.DIRNAME} | (set() if include_originals else {rf.PRESET_ORIGINALS})
    entries = [os.path.join(BACKUPS, e) for e in sorted(os.listdir(BACKUPS)) if e not in skip]
    if os.path.isdir(orig_root):
        entries += [os.path.join(orig_root, e) for e in sorted(os.listdir(orig_root))]
    for p in entries:
        if _norm(p) in keep: continue
        try:
            size = backup_folder_size(p) if os.path.isdir(p) else os.path.getsize(p)
            shutil.rmtree(p) if os.path.isdir(p) and not os.path.islink(p) else os.remove(p)
            freed += size
        except OSError as e:
            log(f"Warning: could not delete {p} ({e})")
    if include_originals:
        m = manifest()
        gone = [k for k, v in m.items() if (v.get("inplace") or v.get("kind") == "physics_model")
                and v.get("backup") and not os.path.isdir(v["backup"])]
        for k in gone: m.pop(k)
        if gone: _save_manifest(m)
    log(f"Freed {freed / 1e6:.0f} MB of backups" + ("" if include_originals else
        f"; kept {len(keep)} original-files backup{'s' if len(keep) != 1 else ''} needed to restore changed costumes"))
    return freed

def record_install(name, rec):
    m = manifest(); m[name] = rec; _save_manifest(m)


def _physics_model_key(c):
    return f"{c['name']} (physics model)"


def _physics_model_record(c):
    rec = manifest().get(_physics_model_key(c))
    if rec and os.path.normcase(rec.get("utoc", "")) == os.path.normcase(c["utoc"]):
        return rec
    return None


def costume_records(utoc):
    """{manifest key: record} of every change Wardrobe VII recorded on one costume container."""
    u = _norm(utoc)
    return {k: v for k, v in manifest().items()
            if v.get("utoc") and _norm(v["utoc"]) == u and (v.get("inplace") or v.get("kind") == "physics_model")}


def original_backup(c, log=print):
    """The costume's one original-files backup (made the first time Wardrobe VII changes it).
    Backups made by earlier versions, one per change, are adopted: the oldest one holds the
    original files. Every record of the costume then points at the one backup."""
    import originals
    recs = costume_records(c["utoc"])
    if not recs: originals.forget_if_stale(c["utoc"], c["path"], BACKUPS, log)
    legacy = [r.get("backup") for r in sorted(recs.values(), key=lambda r: r.get("time", ""))]
    bk = originals.ensure(c["utoc"], c["path"], BACKUPS, legacy, log)
    if any(_norm(r.get("backup") or "") != _norm(bk) for r in recs.values()):
        m = manifest()
        for k in recs: m[k]["backup"] = bk
        _save_manifest(m)
    return bk


def _original_utoc(c, bk):
    return os.path.join(bk, os.path.relpath(c["utoc"], c["path"]))


def rebuild_costume(c, tmp, log=print, model=None, body=None, reformat=None):
    """Stage the costume's container from its original files with Wardrobe VII's changes made
    again: the 1.005 update, body physics, then a physics model. Nothing is written to the
    costume. body / reformat: None follows the costume's records, True/False forces it.
    Returns (staged .utoc, model targets)."""
    import physics as phys, retrofit as rf
    mf = rf.mf
    recs = costume_records(c["utoc"])
    bk = original_backup(c, log)
    src = _original_utoc(c, bk)
    base = os.path.basename(c["utoc"])[:-5]
    body_rec = next((r for r in recs.values() if r.get("inplace") and r.get("kind") != "format" and r.get("body_physics")), None)
    if reformat is None: reformat = any(r.get("kind") == "format" for r in recs.values())
    if body is None: body = body_rec is not None
    if mf.utoc_format(src) == mf.OLD:
        if not reformat:
            raise WardrobeError(f"{c['label']} uses the pre-1.005 format; update it before changing its physics")
        d = os.path.join(tmp, "format")
        if not mf.convert_container(src, d, PATCHER, log=lambda s: log("  " + s)):
            raise WardrobeError(f"{c['label']}: the Mesh Patcher found nothing to convert")
        src = os.path.join(d, base + ".utoc")
    if body:
        toc = phys.iostore.Toc(src)
        try: meshes = phys.costume_meshes(toc, phys.rename.read_packages(toc))
        finally: toc.close()
        w = phys.inject_container(src, meshes, os.path.join(tmp, "body"), base, log,
                                  regions=(body_rec or {}).get("regions"),
                                  overwrite=rig_overwrite(c, (body_rec or {}).get("overwrite", "missing")),
                                  rig=body_rig(c))
        if w: src = w
    targets = []
    if model is not None:
        if phys.tunes_body_physics(model):
            src = phys.prepare_for_tuned_model(src, os.path.join(tmp, "chest"), log, rig=body_rig(c))
        d = os.path.join(tmp, "model"); os.makedirs(d, exist_ok=True)
        src, targets = phys.retarget_container(src, model, d)
    return src, targets


def _reset_costume(c, log=print):
    """Put the costume's original files back, then make its recorded 1.005 update again."""
    import originals, retrofit as rf
    bk = original_backup(c, log)
    originals.restore(c["utoc"], c["path"], BACKUPS, rf._replace_all, log)
    if any(r.get("kind") == "format" for r in costume_records(c["utoc"]).values()):
        c["format"] = OLD_FORMAT
        rf.update_format(c, OUT, BACKUPS, PATCHER, record_install, log, original=bk)


def _write_staged(c, staged):
    import retrofit as rf
    files = rf._container_files(c["utoc"])
    pairs = [(os.path.join(os.path.dirname(staged), os.path.basename(f)), f) for f in files
             if os.path.basename(f).lower().endswith((".utoc", ".ucas"))]
    if len(pairs) != 2 or any(not os.path.isfile(a) for a, _ in pairs):
        raise WardrobeError(f"{c['label']}: the staged container is incomplete; nothing was changed")
    rf._replace_all(pairs)
    return [os.path.relpath(f, c["path"]) for _, f in pairs]


def _is_costume_physics_override(record):
    # Records created before assignment scopes were added represent explicit choices.
    return record is not None and record.get("assignment_scope") not in ("character_default", LUSTFUL_SCOPE)


# ---- Lustful bodies -----------------------------------------------------------------------------
# A separate category for very large, soft bodies (the cow costumes and the like). A Lustful body
# gets its own rig (inject.RIGS["lustful"]: nearly all of the breast, belly, hips and thighs follow
# their chains, out to a wider radius) and follows the Lustful bodies default physics model instead
# of its character's default. Both are made again whenever the costume is rebuilt.
LUSTFUL_SCOPE = "lustful_default"
LUSTFUL_MODEL = "Builtin_LustfulQuiver"


def lustful_bodies():
    """{costume name: dict(label, character, added)} for the costumes marked as Lustful bodies."""
    v = physics_assignments().get("lustful_bodies")
    return dict(v) if isinstance(v, dict) else {}


def is_lustful(c):
    name = c.get("name") if isinstance(c, dict) else c
    return bool(name) and name in lustful_bodies()


def body_rig(c):
    """The skin-weight rig body physics uses for costume c."""
    return "lustful" if is_lustful(c) else "standard"


def rig_overwrite(c, mode):
    """The overwrite mode body physics uses for costume c. A Lustful body replaces the costume's
    own chains too ("all"), so its own chest (often a native breast chain) gets the Lustful rig."""
    return "all" if is_lustful(c) and mode in ("missing", "wardrobe") else mode


def lustful_default_model():
    d = physics_assignments().get("lustful_default")
    model_id = d.get("model_id") if isinstance(d, dict) else d
    return canonical_id(model_id) if isinstance(model_id, str) and model_id else LUSTFUL_MODEL


def _save_lustful(name, entry):
    data = physics_assignments()
    bodies = data.get("lustful_bodies")
    if not isinstance(bodies, dict): bodies = {}
    if entry is None: bodies.pop(name, None)
    else: bodies[name] = entry
    data["lustful_bodies"] = bodies
    _save_physics_assignments(data)


def set_lustful_body(costume, on, log=print, cands=None, models=None):
    """Mark a costume as a Lustful body (on) or put it back to a standard body (off), and build it
    again: body physics with the matching rig, then the Lustful bodies default model (on) or its
    character default / its own model choice (off). The original files are backed up first."""
    import retrofit as rf
    cands = cands if cands is not None else retrofit_candidates(log)
    c = costume if isinstance(costume, dict) else _find(costume, cands)
    if bool(on) == is_lustful(c):
        log(f"{c['label']}: already {'a Lustful body' if on else 'a standard body'}")
        return c
    if on and not physics_supported(c.get("character")):
        raise WardrobeError(f"{c['label']}: body physics isn't supported for {c.get('character') or 'this character'}")
    before = lustful_bodies().get(c["name"])
    previous = _physics_model_record(c)
    body = _prev(c)
    _save_lustful(c["name"], dict(label=c["label"], character=c.get("character"),
                                  added=time.strftime("%Y-%m-%d %H:%M")) if on else None)
    try:
        if on:
            log(f"{c['label']}: Lustful body (fuller, softer rig and the Lustful bodies physics)")
            if not (body and body.get("body_physics")):
                retrofit(c, log, cands, redo=c.get("status") == rf.DONE)
            apply_physics_model(lustful_default_model(), c, log, cands, models,
                                assignment_scope=LUSTFUL_SCOPE, rebuild=True)
        else:
            log(f"{c['label']}: back to a standard body")
            if previous and previous.get("assignment_scope") == LUSTFUL_SCOPE:
                inherit_character_physics_model(c, log, cands, models)
            elif previous:
                apply_physics_model(previous.get("model_id"), c, log, cands, models,
                                    assignment_scope=previous.get("assignment_scope") or "costume_override", rebuild=True)
            elif body and body.get("body_physics"):
                # no model to rebuild the costume with: make its body physics again with the standard rig
                retrofit(c, log, cands, redo=True, regions=body.get("regions"))
    except Exception:
        _save_lustful(c["name"], before)
        raise
    return c


def set_lustful_default(model_name, log=print):
    """Save the physics model every Lustful body follows and apply it to them now (a Lustful body
    with its own model choice keeps it)."""
    import physics as phys
    models = phys.model_candidates(GAME, log=log)
    key = canonical_id(model_name).casefold()
    matches = [m for m in models if key in (m["name"].casefold(), m.get("label", m["name"]).casefold(), m["id"].casefold())]
    if len(matches) != 1:
        raise WardrobeError(f"No available physics model matches {model_name!r}" if not matches else
                            f"{model_name!r} matches several models: " + ", ".join(m["label"] for m in matches))
    model = matches[0]
    if model.get("enabled"):
        raise WardrobeError(f"{model['label']} is enabled globally; turn it off before assigning it")
    data = physics_assignments()
    data["lustful_default"] = dict(model_id=model["id"], model=model["name"], label=model["label"],
                                   updated=time.strftime("%Y-%m-%d %H:%M"))
    _save_physics_assignments(data)
    cands = retrofit_candidates(log)
    done, failed, skipped = [], [], []
    for c in cands:
        if not is_lustful(c): continue
        existing = _physics_model_record(c)
        if existing and existing.get("assignment_scope") not in (LUSTFUL_SCOPE, "character_default"):
            skipped.append(c); log(f"{c['label']}: kept its own model choice"); continue
        try:
            apply_physics_model(model["id"], c, log, cands, models, assignment_scope=LUSTFUL_SCOPE)
            done.append(c)
        except WardrobeError as exc:
            failed.append(c); log(f"{c['label']}: {exc}")
    log(f"Lustful bodies default set to {model['label']}: {len(done)} applied, {len(skipped)} kept their own choice, "
        f"{len(failed)} failed.")
    return done, failed, skipped


def _remove_unused_model_container(model_id):
    if not model_id or not re.fullmatch(r"[A-Za-z0-9_]+", model_id): return
    if any(v.get("kind") == "physics_model" and v.get("model_id") == model_id
           for v in manifest().values()):
        return
    import physics as phys
    path = os.path.join(GAME, "End", "Content", "Paks", "~mods",
                        phys.MODEL_CONTAINER_DIR, model_id)
    if os.path.isdir(path): shutil.rmtree(path)


def update_physics_models(log=print, models=None):
    """Build again every assigned physics model whose installed copy is out of date (made
    from an earlier version of the model). Costumes keep pointing at the same assets, so
    only the model copy changes. Returns the names updated. The game must be closed."""
    import physics as phys
    used = {canonical_id(r.get("model_id")) for r in manifest().values()
            if r.get("kind") == "physics_model" and r.get("model_id")}
    if not used: return []
    models = models if models is not None else phys.model_candidates(GAME, log=log)
    done = []
    for m in models:
        if m["id"] in used and not phys.model_container_current(m, GAME):
            phys.ensure_model_container(m, GAME, OUT, log)
            done.append(m["name"])
    return done


def cleanup_unused_physics_models(log=print):
    """Remove orphaned Wardrobe VII model copies that have no costume assignments."""
    import physics as phys
    root = os.path.join(GAME, "End", "Content", "Paks", "~mods", phys.MODEL_CONTAINER_DIR)
    if not os.path.isdir(root):
        return 0
    used = {record.get("model_id") for record in manifest().values()
            if record.get("kind") == "physics_model" and record.get("model_id")}
    removed = 0
    for name in os.listdir(root):
        if not re.fullmatch(r"[A-Za-z0-9_]+", name) or name in used:
            continue
        path = os.path.join(root, name)
        if os.path.isdir(path):
            shutil.rmtree(path)
            removed += 1
            log(f"Removed unused physics model copy {name}")
    return removed


def toggle_physics_model_source(model, enabled, log=print):
    """Turn an installed global physics source container on or off."""
    import manage
    if model.get("source_kind") != "installed":
        raise WardrobeError("only installed global source models can be toggled")
    if bool(model.get("enabled")) == bool(enabled):
        raise WardrobeError(f"{model['label']} is already {'on' if enabled else 'off'} globally")
    return manage.set_enabled(dict(model, kind="replacer"), enabled, log)


def remove_imported_physics_model(source_model_id, log=print, models=None):
    """Remove an imported source model unless an assigned costume still uses it."""
    import physics as phys
    models = models if models is not None else phys.model_candidates(
        GAME, log=log, include_profiles=False
    )
    model = next((candidate for candidate in models
                  if candidate.get("source_model_id", candidate["id"]) == source_model_id), None)
    if not model:
        raise WardrobeError(f"physics model {source_model_id!r} is not available")
    if model.get("source_kind") != "imported":
        raise WardrobeError("only imported physics models can be removed")
    if any(record.get("kind") == "physics_model"
           and record.get("source_model_id", record.get("model_id")) == source_model_id
           for record in manifest().values()):
        raise WardrobeError("restore every costume using this model before removing it")
    library = os.path.normcase(os.path.abspath(phys.MODEL_LIBRARY_DIR))
    path = os.path.normcase(os.path.abspath(model.get("source_dir", "")))
    try:
        inside_library = os.path.commonpath((library, path)) == library
    except ValueError:
        inside_library = False
    if not inside_library or path == library:
        raise WardrobeError("the imported model path is outside Wardrobe VII's physics library")
    if os.path.isdir(path):
        shutil.rmtree(path)
    cleanup_unused_physics_models(log)
    log(f"Removed imported physics model {model['label']}")
    return model


def stability_context():
    """What the stability checks need to know about this install (see stability.check)."""
    import physics
    ctx = dict(container_status=physics.container_status(GAME),
               models_dir=os.path.join(GAME, "End", "Content", "Paks", "~mods", physics.MODEL_CONTAINER_DIR))
    try:
        ctx["stale_models"] = {m["id"] for m in physics.model_candidates(GAME, include_profiles=False)
                               if os.path.isdir(os.path.join(ctx["models_dir"], m["id"]))
                               and not physics.model_container_current(m, GAME)}
    except Exception:
        ctx["stale_models"] = set()
    try:
        import meshformat as mf
        ctx["templates_old"] = [ch for ch, d in templates(quick=True).items()
                                for u in glob.glob(os.path.join(MODS, d, "Content", "Paks", "WindowsNoEditor", "*.utoc"))
                                if mf.utoc_format(u) == mf.OLD]
    except Exception:
        ctx["templates_old"] = []
    return ctx


def stability_report(names=(), log=print):
    """Full stability checks for the named costumes (every costume when none are named).
    Returns (unstable, warnings) counts."""
    import stability
    cands = retrofit_candidates(log)
    ctx = stability_context()
    stability.check_all(cands, ctx)
    selected = [_find(n, cands) for n in names] if names else cands
    return stability.check_selected(cands, selected, ctx, log)


def apply_physics_model(model_name, costume, log=print, cands=None, models=None, assignment_scope="costume_override",
                        rebuild=False):
    """Assign a disabled IoStore physics mod to one costume, or restore its prior state.
    rebuild: build the costume again even when it already uses this model."""
    import physics as phys
    import retrofit as rf

    cands = cands if cands is not None else retrofit_candidates(log)
    c = costume if isinstance(costume, dict) else _find(costume, cands)
    key = _physics_model_key(c)
    previous = _physics_model_record(c)
    if model_name.casefold() == "default":
        if not previous:
            log(f"{c['label']}: already using its original physics model")
            return c
        others = {k: v for k, v in costume_records(c["utoc"]).items() if k != key}
        try:
            if not others:
                import originals
                original_backup(c, log)
                originals.restore(c["utoc"], c["path"], BACKUPS, rf._replace_all, log)
            else:                       # keep the 1.005 update and body physics, drop only the model
                tmp = tempfile.mkdtemp(prefix="_physics_model_costume_", dir=OUT)
                try: _write_staged(c, rebuild_costume(c, tmp, log)[0])
                finally: shutil.rmtree(tmp, ignore_errors=True)
        except (RuntimeError, OSError, ValueError) as exc: raise WardrobeError(str(exc)) from exc
        m = manifest(); m.pop(key, None); _save_manifest(m)
        _remove_unused_model_container(previous.get("model_id"))
        log(f"{c['label']}: back to its original physics")
        return c

    _on(c)
    if c.get("format") == OLD_FORMAT and not any(r.get("kind") == "format" for r in costume_records(c["utoc"]).values()):
        raise WardrobeError(f"{c['label']} uses the pre-1.005 format; update it before assigning a physics model")
    models = models if models is not None else phys.model_candidates(GAME, log=log)
    model_name = canonical_id(model_name)
    matches = [m for m in models if model_name.casefold() in (
        m["name"].casefold(), m.get("label", m["name"]).casefold(), m["id"].casefold(),
        (m.get("profile") or {}).get("label", "").casefold(),
        (m.get("profile") or {}).get("legacy_label", "").casefold())]
    if not matches:
        raise WardrobeError(f"no available IoStore physics model matches {model_name!r} (see: {CMD} physics-models)")
    if len(matches) > 1:
        raise WardrobeError(f"{model_name!r} matches several physics models: " + ", ".join(m["name"] for m in matches))
    model = matches[0]
    if not phys.model_available_for_costume(model, c):
        raise WardrobeError(f"{model['name']} has no physics targets to assign")
    if model["enabled"]:
        raise WardrobeError(f"{model['name']} is globally enabled; turn it off first with {CMD} off {model['name']} "
                            "to use it only on selected costumes")
    if previous and previous.get("model_id") == model["id"] and not rebuild:
        if previous.get("assignment_scope") != assignment_scope:
            previous["assignment_scope"] = assignment_scope
            m = manifest()
            m[key] = previous
            _save_manifest(m)
        log(f"{c['label']}: already using {model['name']}")
        return c
    os.makedirs(OUT, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="_physics_model_costume_", dir=OUT)
    try:
        # always from the original files, so switching models never builds on an earlier one
        backup = original_backup(c, log)
        staged, targets = rebuild_costume(c, tmp, log, model=model)
        phys.ensure_model_container(model, GAME, OUT, log)
        files = _write_staged(c, staged)
        record_install(key, dict(
            path=c["path"], utoc=c["utoc"], kind="physics_model", costume=c["name"],
            label=f"{c['label']} ({model['name']})", character=c.get("character"),
            backup=backup, files=files,
            model_id=model["id"], model=model["name"], targets=targets,
            source_model_id=model.get("source_model_id", model["id"]),
            assignment_scope=assignment_scope,
            time=time.strftime("%Y-%m-%d %H:%M"),
        ))
    except (RuntimeError, ValueError, OSError) as exc:
        _remove_unused_model_container(model["id"])
        raise WardrobeError(str(exc)) from exc
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if previous: _remove_unused_model_container(previous.get("model_id"))
    log(f"{c['label']}: selected {model['name']} for {len(targets)} physics target(s)")
    return c


def inherit_character_physics_model(costume, log=print, cands=None, models=None):
    """Reset one costume override to its character default, or original if none exists."""
    import physics as phys
    cands = cands if cands is not None else retrofit_candidates(log)
    c = costume if isinstance(costume, dict) else _find(costume, cands)
    if is_lustful(c):
        return apply_physics_model(lustful_default_model(), c, log, cands, models,
                                   assignment_scope=LUSTFUL_SCOPE)
    names = c.get("characters") or ([c.get("character")] if c.get("character") else [])
    ids = set()
    for name in names:
        try:
            ids.add(_character_id(name))
        except WardrobeError:
            continue
    if len(ids) != 1:
        raise WardrobeError(f"{c['label']}: cannot determine one compatible character for inheritance")
    pc_id = next(iter(ids))
    assignment = character_physics_defaults().get(pc_id)
    if not assignment:
        return apply_physics_model("default", c, log, cands, models,
                                   assignment_scope="character_default")
    model_id = canonical_id(assignment.get("model_id") if isinstance(assignment, dict) else assignment)
    models = models if models is not None else phys.model_candidates(GAME, log=log)
    if not any(m["id"] == model_id for m in models):
        raise WardrobeError(f"{c['label']}: saved {pc_id} default model {model_id!r} is not installed")
    return apply_physics_model(model_id, c, log, cands, models,
                               assignment_scope="character_default")


def set_character_physics_default(character, model_name, log=print):
    """Save a character default and apply it to current costumes without overrides."""
    import physics as phys
    import retrofit
    pc_id = _character_id(character)
    candidates = retrofit_candidates(log)
    models = phys.model_candidates(GAME, log=log)
    matches = [m for m in models if model_name.casefold() in
               (m["name"].casefold(), m.get("label", m["name"]).casefold(), m["id"].casefold(),
                (m.get("profile") or {}).get("label", "").casefold(),
                (m.get("profile") or {}).get("legacy_label", "").casefold())]
    if len(matches) != 1:
        if not matches:
            raise WardrobeError(f"No available physics model matches {model_name!r}")
        raise WardrobeError(f"{model_name!r} matches several models: " + ", ".join(m["label"] for m in matches))
    model = matches[0]
    if model.get("enabled"):
        raise WardrobeError(f"{model['label']} is enabled globally; turn it off before assigning it")
    char_name = retrofit.PC.get(pc_id, character)
    if not phys.model_available_for_costume(model, {"character": char_name}):
        raise WardrobeError(f"{model['label']} has no physics target for {char_name} ({pc_id})")
    todo = [c for c in candidates if any(_key(n) == _key(char_name) for n in
             (c.get("characters") or ([c.get("character")] if c.get("character") else [])))]
    done, failed, skipped = [], [], []
    for c in todo:
        existing = _physics_model_record(c)
        if is_lustful(c):
            skipped.append(c)
            log(f"{c['label']}: Lustful body; follows the Lustful bodies default")
            continue
        if _is_costume_physics_override(existing):
            skipped.append(c)
            log(f"{c['label']}: kept explicit costume override")
            continue
        try:
            apply_physics_model(model["id"], c, log, candidates, models,
                                assignment_scope="character_default")
            done.append(c)
        except WardrobeError as exc:
            failed.append(c)
            log(f"{c['label']}: {exc}")
    data = physics_assignments()
    defaults = data.get("character_defaults")
    if not isinstance(defaults, dict):
        defaults = {}
        data["character_defaults"] = defaults
    defaults[pc_id] = {
        "model_id": model["id"], "model": model["name"],
        "label": model["label"], "updated": time.strftime("%Y-%m-%d %H:%M"),
    }
    _save_physics_assignments(data)
    log(f"{char_name} default set to {model['label']}: {len(done)} applied, "
        f"{len(skipped)} explicit overrides preserved, {len(failed)} failed."
        + (" No current costumes were found; the preference is saved for later." if not todo else ""))
    return done, failed, skipped


def apply_character_physics_defaults(log=print):
    """Apply saved character defaults to current costumes, preserving explicit overrides."""
    defaults = character_physics_defaults()
    if not defaults:
        log("No character physics defaults have been saved.")
        return [], []
    import physics as phys
    candidates = retrofit_candidates(log)
    models = phys.model_candidates(GAME, log=log)
    done, failed = [], []
    for pc_id, assignment in defaults.items():
        model_id = canonical_id(assignment.get("model_id") if isinstance(assignment, dict) else assignment)
        model = next((m for m in models if m["id"] == model_id), None)
        if not model:
            log(f"{pc_id}: saved default model {model_id!r} is not currently installed; skipped")
            continue
        for c in candidates:
            names = c.get("characters") or ([c.get("character")] if c.get("character") else [])
            detected_ids = set()
            for name in names:
                try:
                    detected_ids.add(_character_id(name))
                except WardrobeError:
                    continue
            if pc_id not in detected_ids or is_lustful(c):
                continue
            existing = _physics_model_record(c)
            if _is_costume_physics_override(existing):
                continue
            try:
                apply_physics_model(model_id, c, log, candidates, models,
                                    assignment_scope="character_default")
                done.append(c)
            except WardrobeError as exc:
                failed.append(c)
                log(f"{c['label']}: {exc}")
    log(f"Saved defaults: {len(done)} applied, {len(failed)} failed.")
    return done, failed


def reapply_physics_models(log=print):
    """Build every costume's physics model again with this version, from its original files.
    Each costume keeps its model (older model ids map to their current ones) and whether it
    follows a character default or is its own choice. Use after updating Wardrobe VII."""
    import physics
    recs = [r for r in manifest().values() if r.get("kind") == "physics_model" and r.get("utoc")]
    if not recs:
        log("No costume has a physics model assigned.")
        return [], []
    cands = retrofit_candidates(log)
    by_utoc = {os.path.normcase(c["utoc"]): c for c in cands}
    models = physics.model_candidates(GAME, log=log)
    update_physics_models(log, models)
    done, failed = [], []
    for i, r in enumerate(sorted(recs, key=lambda r: r.get("label", "").casefold()), 1):
        c = by_utoc.get(os.path.normcase(r["utoc"])) or dict(
            name=r.get("costume") or os.path.basename(r["path"]), label=r.get("costume") or os.path.basename(r["path"]),
            path=r["path"], utoc=r["utoc"], character=r.get("character"))
        log(f"[{i}/{len(recs)}] {c['label']}")
        try:
            apply_physics_model(canonical_id(r.get("model_id") or r.get("model") or ""), c,
                                lambda line: log("  " + line), cands, models,
                                assignment_scope=r.get("assignment_scope") or "costume_override", rebuild=True)
            done.append(c)
        except WardrobeError as exc:
            log(f"  FAILED: {exc}")
            failed.append(c)
    log(f"Physics models rebuilt: {len(done)}" + (f", {len(failed)} failed (left as they were)" if failed else ""))
    return done, failed


def apply_physics_model_many(model_name, names=(), characters=(), all_costumes=False, log=print):
    """Apply a model to named costumes, current costumes of selected characters, or all."""
    cands = retrofit_candidates(log)
    todo = [_find(name, cands) for name in names or ()]
    wanted = {re.sub(r"[^a-z0-9]", "", name.casefold()) for name in characters or ()}
    if wanted:
        todo.extend(c for c in cands
                    if re.sub(r"[^a-z0-9]", "", (c.get("character") or "").casefold()) in wanted)
    if all_costumes:
        todo.extend(c for c in cands if c.get("status") in ("ready", "has physics", "native", "retrofitted"))
    if not todo:
        raise WardrobeError("Name a costume, use --character, or use --all.")
    seen, models = set(), None
    done, failed = [], []
    for c in todo:
        if c["utoc"] in seen: continue
        seen.add(c["utoc"])
        if models is None and model_name.casefold() not in ("default",):
            import physics
            models = physics.model_candidates(GAME, log=log)
        try:
            if model_name.casefold() == "inherit":
                inherit_character_physics_model(c, log, cands, models)
            else:
                apply_physics_model(model_name, c, log, cands, models)
            done.append(c)
        except WardrobeError as exc:
            log(f"{c['label']}: {exc}")
            failed.append(c)
    log(f"Physics model selection: {len(done)} updated" + (f", {len(failed)} failed" if failed else ""))
    return done, failed


def _uses_physics(rec):
    if rec.get("inplace"): return rec.get("kind") != "format"
    return bool(_marker(rec["path"]).get("body_physics"))


# ------------------------------------------------------------------ body physics retrofit
def retrofit_candidates(log=lambda s: None):
    """Installed costumes (DressCode mods and ~mods mesh replacers) and whether body
    physics can be added to each. Takes about a minute for a few hundred mods."""
    import retrofit as rf
    recs = [r for r in manifest().values() if r.get("inplace") and r.get("utoc")]
    done = [r["utoc"] for r in recs if r.get("kind") != "format"]
    updated = [r["utoc"] for r in recs if r.get("kind") == "format"]
    import manage
    cands = rf.candidates(GAME, templates(quick=True).values(), log, done, updated, SCAN_CACHE, manage.DISABLED)
    manage.mark_conflicts(cands)
    return cands


def _on(c):
    if c.get("enabled") is False:
        raise WardrobeError(f"{c['label']} is turned off; turn it on first")
    return c


def _find(name, cands):
    n = name.lower()
    hit = [c for c in cands if n in (c["name"].lower(), c["label"].lower())] or \
          [c for c in cands if n in c["label"].lower()]
    if not hit: raise WardrobeError(f"no installed costume matches {name!r} (see: {CMD} retrofit-list)")
    if len(hit) > 1: raise WardrobeError(f"{name!r} matches several costumes: " + ", ".join(c["label"] for c in hit))
    return hit[0]


def _prev(c):
    r = manifest().get(c["name"])
    return r if r and r.get("inplace") and r.get("kind") != "format" and os.path.normcase(r.get("utoc", "")) == os.path.normcase(c["utoc"]) else None


def retrofit(name, log=print, cands=None, redo=False, preset=None, regions=None, overwrite="missing"):
    """Add body physics to an installed costume, in place (the original files are backed up
    first). Add-only redo restores the original; explicit overwrite modes edit the current
    mesh while retaining that original backup.
    preset: a BodySliders preset or body type to set for the costume (see presets()).
    regions: region keys to add/replace (default every region the rig can take).
    overwrite: missing, wardrobe, all, or body; see OVERWRITE_MODES."""
    import retrofit as rf
    if overwrite not in OVERWRITE_MODES: raise WardrobeError(f"unknown physics overwrite mode: {overwrite}")
    cands = cands if cands is not None else retrofit_candidates()
    c = _on(name if isinstance(name, dict) else _find(name, cands))
    model = _physics_model_record(c)
    if model:
        # body physics goes under the model: take the model off, change the body, put it back
        log(f"{c['label']} uses {model.get('model') or model.get('model_id')}; it is put back after the body physics")
        apply_physics_model("default", c, log, cands)
        try:
            return retrofit(c, log, cands, redo, preset, regions, overwrite)
        finally:
            apply_physics_model(model.get("model_id"), c, log, None, None,
                                assignment_scope=model.get("assignment_scope") or "costume_override", rebuild=True)
    try:
        bk = original_backup(c, log)
        if c.get("format") == OLD_FORMAT and c["status"] in (rf.READY, rf.DONE):
            log("This costume was made before Rebirth 1.005; updating it first")
            rf.update_format(c, OUT, BACKUPS, PATCHER, record_install, log, original=bk)
        if c["status"] == rf.DONE and overwrite == "missing" and not redo:
            log(f"{c['label']} already has body physics added; skipped")
        else:
            prev = _prev(c) if c["status"] == rf.DONE else None
            rf.retrofit(c, GAME, OUT, BACKUPS, record_install, prev, log, regions, rig_overwrite(c, overwrite),
                        original=bk, reset=lambda: _reset_costume(c, log), rig=body_rig(c))
            action = "updated" if overwrite != "missing" else "added"
            c["status"], c["detail"] = rf.DONE, f"body physics {action} (original backed up)"
        if preset: rf.apply_preset(c, GAME, preset, BACKUPS, log)
    except (RuntimeError, ValueError) as e:
        raise WardrobeError(str(e))
    return c


def refresh_physics(log=print):
    """Bring the body physics of costumes this tool converted up to date (new regions, the
    current physics container). Each mod folder is backed up first. Returns how many changed."""
    import physics as phys
    n = 0
    for name, rec in installed().items():
        if manifest().get(f"{name} (physics model)"):
            log(f"{name}: reset its selected physics model before updating body physics"); continue
        mk = _marker(rec["path"]); ch = mk.get("character")
        if not physics_supported(ch) or not (mk.get("body_physics") or physics_default(ch)): continue
        # a costume Wardrobe VII installed itself: reinstalling makes it again, so the copy taken
        # here only guards the update and is dropped afterwards
        bk = os.path.join(BACKUPS, f".{name}_updating")
        try:
            shutil.rmtree(bk, ignore_errors=True); shutil.copytree(rec["path"], bk)
            changed = phys.apply(rec["path"], lambda s: log("  " + s))
        except Exception as e:
            if os.path.isdir(bk):
                shutil.rmtree(rec["path"], ignore_errors=True); shutil.copytree(bk, rec["path"])
                shutil.rmtree(bk, ignore_errors=True)
            log(f"{name}: not changed ({e})"); continue
        shutil.rmtree(bk, ignore_errors=True)
        if not changed: continue
        mk["body_physics"] = True
        json.dump(mk, open(os.path.join(rec["path"], MARKER), "w", encoding="utf-8"), indent=1)
        m = manifest()
        if name in m:
            m[name]["shared"] = [phys.ensure_container(GAME, BACKUPS, log)]; _save_manifest(m)
        log(f"{name}: updated"); n += 1
    if n: phys.ensure_container(GAME, BACKUPS, log)
    log(f"Updated {n} costume{'s' if n != 1 else ''}")
    return n


def retrofit_many(names=(), all_ready=False, redo=False, preset=None, log=print, regions=None, overwrite="missing"):
    """Bulk retrofit with one scan. names: costumes to do; all_ready: every Ready costume of
    Tifa, Aerith and Yuffie (and with redo/overwrite, any existing physics); other
    characters' costumes are only done when named. Returns (done, failed)."""
    import retrofit as rf
    if overwrite not in OVERWRITE_MODES: raise WardrobeError(f"unknown physics overwrite mode: {overwrite}")
    cands = retrofit_candidates(log)
    todo = [_find(n, cands) for n in names]
    if all_ready:
        todo += [c for c in cands if c.get("enabled", True) and physics_default(c.get("character"))
                 and (c["status"] == rf.READY or
                      (redo and c["status"] == rf.DONE) or
                      (overwrite != "missing" and c["status"] in (rf.DONE, rf.HAS)))]
    seen, ok, bad = set(), [], []
    for c in todo:
        if id(c) in seen: continue
        seen.add(id(c))
        if c["status"] not in (rf.READY, rf.DONE) and not (overwrite != "missing" and c["status"] == rf.HAS):
            log(f"{c['label']}: skipped ({c['detail']})"); continue
        log(c["label"])
        try: retrofit(c, lambda s: log("  " + s), cands, redo, preset, regions, overwrite); ok.append(c)
        except WardrobeError as e: log(f"  Error: {e}"); bad.append(c)
    log(f"Done: {len(ok)} costume{'s' if len(ok) != 1 else ''}" + (f", {len(bad)} failed" if bad else ""))
    return ok, bad


# ------------------------------------------------------------------ 1.005 update
OLD_FORMAT, NEW_FORMAT = "1.004", "1.005"


def update_format(name, log=print, cands=None):
    """Update an installed costume (or any mod with a skeletal mesh) built before Rebirth 1.005
    to the current mesh format, in place. Its files are backed up first; Uninstall undoes it."""
    import retrofit as rf
    c = _on(name if isinstance(name, dict) else _find(name, cands if cands is not None else retrofit_candidates()))
    if _physics_model_record(c):
        raise WardrobeError(f"{c['label']} has a selected physics model; restore it with "
                            f"{CMD} physics-model default {c['name']} before updating its format")
    try: rf.update_format(c, OUT, BACKUPS, PATCHER, record_install, log, original=original_backup(c, log))
    except RuntimeError as e: raise WardrobeError(str(e))
    return c


def update_many(names=(), all_old=False, log=print):
    cands = retrofit_candidates(log)
    todo = [_find(n, cands) for n in names] + ([c for c in cands if c.get("format") == OLD_FORMAT and c.get("enabled", True)] if all_old else [])
    seen, ok, bad = set(), [], []
    for c in todo:
        if id(c) in seen: continue
        seen.add(id(c))
        if c.get("format") != OLD_FORMAT:
            log(f"{c['label']}: already {c.get('format') or 'no mesh'}; skipped"); continue
        log(c["label"])
        try: update_format(c, lambda s: log("  " + s), cands); ok.append(c)
        except WardrobeError as e: log(f"  Error: {e}"); bad.append(c)
    if all_old and not todo: log("Every installed costume is already in the 1.005 format.")
    else: log(f"Done: updated {len(ok)}" + (f", {len(bad)} failed" if bad else ""))
    return ok, bad


def validate(costumes, log=print):
    """Review selected Rebirth costumes for known 1.005 crash risks and unreadable files."""
    selected = list(costumes or [])
    if not selected:
        raise WardrobeError("Select at least one costume to validate.")

    likely_crash = [c for c in selected if c.get("format") == OLD_FORMAT]
    unreadable = [c for c in selected if c.get("format") == "?"]
    no_known_risk = [c for c in selected if c.get("format") not in (OLD_FORMAT, "?")]

    log(f"Validation: reviewed {len(selected)} selected costume(s).")
    for c in selected:
        label = c.get("label") or c.get("name") or "Unknown costume"
        disabled = " (disabled)" if c.get("enabled") is False else ""
        if c.get("format") == OLD_FORMAT:
            log(f"LIKELY CRASH RISK: {label}{disabled} uses Rebirth 1.004; update to 1.005.")
        elif c.get("format") == "?":
            log(f"UNVERIFIED: {label}{disabled} could not be read; runtime safety cannot be checked.")
        else:
            fmt = c.get("format") or "no skeletal mesh"
            log(f"No known 1.005-format crash risk: {label}{disabled} ({fmt}).")
    return dict(costumes=selected, likely_crash=likely_crash, unreadable=unreadable,
                no_known_risk=no_known_risk)


def repair_and_validate(costumes, log=print):
    """Update selected enabled pre-1.005 costumes, then re-scan and validate that selection."""
    selected = list(costumes or [])
    initial = validate(selected, log)
    outdated = initial["likely_crash"]
    disabled = [c for c in outdated if c.get("enabled") is False]
    todo = [c for c in outdated if c.get("enabled") is not False]
    updated, failed = [], []

    for c in disabled:
        log(f"Not repaired: {c.get('label') or c.get('name') or 'Unknown costume'} is disabled; turn it on first.")
    for i, c in enumerate(todo, 1):
        log(f"[{i}/{len(todo)}] Repairing {c.get('label') or c.get('name') or 'Unknown costume'}")
        try:
            update_format(c, log=lambda s: log("  " + s), cands=selected)
            updated.append(c)
        except WardrobeError as e:
            log(f"  FAILED: {e}")
            failed.append(c)

    if updated:
        try:
            if os.path.isfile(SCAN_CACHE):
                os.remove(SCAN_CACHE)
        except OSError as e:
            raise WardrobeError(f"could not refresh the costume scan after repair: {e}") from e

    fresh = retrofit_candidates(log) if updated else selected
    selected_keys = {os.path.normcase(os.path.abspath(c["utoc"])) for c in selected if c.get("utoc")}
    current = [c for c in fresh if c.get("utoc") and
               os.path.normcase(os.path.abspath(c["utoc"])) in selected_keys]
    found_keys = {os.path.normcase(os.path.abspath(c["utoc"])) for c in current}
    missing = [c for c in selected if c.get("utoc") and
               os.path.normcase(os.path.abspath(c["utoc"])) not in found_keys]
    for c in missing:
        log(f"UNVERIFIED: {c.get('label') or c.get('name') or 'Unknown costume'} was not found in the final scan.")
    final = validate(current, log) if current else dict(costumes=[], likely_crash=[], unreadable=[], no_known_risk=[])
    return dict(updated=updated, failed=failed, disabled=disabled, missing=missing, validation=final)


def repair_all_bodies(log=print, characters=None):
    """Bring selected enabled character meshes to 1.005 and add physics where supported.

    `characters` is an iterable of names from bulk_repair_characters(). None means all
    bundled target characters. Unknown-character mods are deliberately excluded rather
    than guessed. Static validation cannot certify a live game launch.
    """
    import retrofit as rf
    selected_names, selected_keys = _bulk_repair_scope(characters)
    in_scope = lambda c: _candidate_in_bulk_scope(c, selected_keys)

    changed_format, format_failed = [], []
    changed_physics, physics_failed = [], []

    # Keep the complete candidate list for update/retrofit routines that cross-reference
    # sibling packages, but only mutate entries whose detected character is selected.
    cands = retrofit_candidates(log)
    enabled = [c for c in cands if c.get("enabled", True)]
    scoped = [c for c in enabled if in_scope(c)]
    skipped_unknown = [c for c in enabled if not c.get("character")]
    skipped_other = [c for c in enabled if c.get("character") and not in_scope(c)]
    log("Bulk repair character scope: " + ", ".join(selected_names))
    log(f"Scope contains {len(scoped)} enabled mod(s); excluded {len(skipped_other)} other-character and {len(skipped_unknown)} unknown-character mod(s).")

    # Phase 1: update only selected enabled pre-1.005 meshes.
    outdated = [c for c in scoped if c.get("format") == OLD_FORMAT]
    log(f"Phase 1/3: current-build conversion for {len(outdated)} selected outdated mod(s)")
    for i, c in enumerate(outdated, 1):
        log(f"[{i}/{len(outdated)}] {c['label']}")
        try:
            update_format(c, log=lambda s: log("  " + s), cands=cands)
            changed_format.append(c)
        except WardrobeError as e:
            log(f"  FAILED: {e}"); format_failed.append(c)

    # Phase 2: refresh scan; only selected, supported and eligible body meshes are touched.
    cands = retrofit_candidates(log)
    scoped = [c for c in cands if c.get("enabled", True) and in_scope(c)]
    dependency_error = None
    if any(c.get("status") == rf.DONE for c in scoped):
        try:
            import physics as phys
            phys.ensure_container(GAME, BACKUPS, log)
        except Exception as e:
            dependency_error = f"shared physics container could not be verified/updated: {type(e).__name__}: {e}"
            log("WARNING: " + dependency_error)
    eligible = [c for c in scoped if physics_supported(c.get("character")) and c.get("status") == rf.READY]
    if dependency_error:
        log("New physics injection skipped until the shared dependency is repaired.")
        physics_failed.extend(eligible)
        eligible = []
    log(f"Phase 2/3: body physics for {len(eligible)} selected eligible costume(s); already-physics, unsupported, disabled and non-body mods are left alone")
    for i, c in enumerate(eligible, 1):
        log(f"[{i}/{len(eligible)}] {c['label']} ({c.get('character') or 'unknown character'})")
        try:
            retrofit(c, log=lambda s: log("  " + s), cands=cands, redo=False, regions=None)
            changed_physics.append(c)
        except WardrobeError as e:
            log(f"  FAILED: {e}"); physics_failed.append(c)

    # Phase 3: invalidate cache, rescan disk and report only selected characters.
    try:
        if os.path.isfile(SCAN_CACHE): os.remove(SCAN_CACHE)
    except OSError: pass
    final_all = retrofit_candidates(log)
    final = [c for c in final_all if c.get("enabled", True) and in_scope(c)]
    old_left = [c for c in final if c.get("format") == OLD_FORMAT]
    unreadable = [c for c in final if c.get("format") == "?"]
    physics_errors = [c for c in final if c.get("status") in (rf.UNSUPPORTED, rf.STREAMED)]
    not_supported = [c for c in final if c.get("status") == rf.NOPHYS]
    log("Phase 3/3: on-disk verification of selected characters")
    log(f"Current format: {len(final) - len(old_left) - len(unreadable)} current/no-mesh; {len(old_left)} outdated remain; {len(unreadable)} unreadable")
    log(f"Physics: {len(changed_physics)} newly patched; {sum(1 for c in final if c.get('status') in (rf.DONE, rf.HAS, rf.NATIVE))} already/native; {len(physics_errors)} unsupported/streamed; {len(not_supported)} no supported body physics asset")
    if old_left: log("WARNING: outdated mods remain: " + ", ".join(c['label'] for c in old_left[:20]))
    if unreadable: log("WARNING: unreadable mods remain: " + ", ".join(c['label'] for c in unreadable[:20]))
    if physics_errors: log("INFO: not modified (unsupported/streamed): " + ", ".join(c['label'] for c in physics_errors[:20]))
    return dict(characters=selected_names, candidates=final, format_updated=changed_format,
                format_failed=format_failed, physics_updated=changed_physics, physics_failed=physics_failed,
                outdated_remaining=old_left, unreadable=unreadable,
                unsupported_physics=physics_errors, no_physics_asset=not_supported,
                dependency_error=dependency_error, excluded_other=skipped_other,
                excluded_unknown=skipped_unknown)


def presets(character=None):
    """Body presets for a character: the three for its gender, or all six (see bodypresets.py)."""
    import bodypresets
    return bodypresets.choices(character)


def apply_preset(name, preset, log=print, cands=None):
    """Set a BodySliders preset for an installed costume (any costume, with physics or not)."""
    import retrofit as rf
    c = _on(name if isinstance(name, dict) else _find(name, cands if cands is not None else retrofit_candidates()))
    try: return rf.apply_preset(c, GAME, preset, BACKUPS, log)
    except RuntimeError as e: raise WardrobeError(str(e))


def _marker(d):
    try: return json.load(open(os.path.join(d, MARKER), encoding="utf-8"))
    except (OSError, ValueError): return {}


def _other_physics_users(pc):
    """True if a mod not made by this tool points at the injected physics assets."""
    for u in glob.glob(os.path.join(MODS, "*", "Content", "Paks", "WindowsNoEditor", "*.ucas")):
        d = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(u))))
        if os.path.isfile(os.path.join(d, MARKER)): continue
        import physics
        raw = open(u, "rb").read()
        if any(p == physics.LEAF[n] for p, n in physics.bnm_refs(raw).items()): return True
    return False


# ------------------------------------------------------------------ setup (downloads)
def _download(key, dest_dir, log):
    """Fetch DOWNLOADS[key] into dest_dir, check its SHA-256, return the file path."""
    import urllib.request
    url, sha, mb = DOWNLOADS[key]
    os.makedirs(dest_dir, exist_ok=True)
    out = os.path.join(dest_dir, url.rsplit("/", 1)[-1])
    if os.path.isfile(out) and hashlib.sha256(open(out, "rb").read()).hexdigest() == sha: return out
    log(f"Downloading {url} ({mb} MB)")
    h = hashlib.sha256(); tmp = out + ".part"
    with urllib.request.urlopen(url, timeout=120) as r, open(tmp, "wb") as f:
        while True:
            b = r.read(1 << 20)
            if not b: break
            h.update(b); f.write(b)
    if h.hexdigest() != sha:
        os.remove(tmp); raise WardrobeError(f"{os.path.basename(out)} does not match the expected file (hash); not using it")
    os.replace(tmp, out)
    return out


def setup(log=print, aes=True, remake_cache=True):
    """Set up everything Wardrobe VII can by itself, for the features this PC can use:
    the tools it downloads (each checked against a fixed SHA-256), the costume-change and weapon-swap crash fix,
    1.005 updates of outdated DressCode templates, the shared body-physics container, the body
    presets, and a copy of the Remake character files when Remake is installed.
    Game mods from Nexus Mods (DressCode, Mesh Patcher, templates) need the user's own download;
    they are listed with their pages, and only for the features that use them."""
    os.makedirs(TOOLS, exist_ok=True)
    dl = os.path.join(TOOLS, "downloads")
    if not FROZEN:
        try:
            import numpy  # noqa
        except ImportError:
            log("Installing numpy (pip)")
            r = subprocess.run([sys.executable, "-m", "pip", "install", "--user", "numpy"], capture_output=True, text=True)
            if r.returncode: raise WardrobeError("pip could not install numpy:\n" + r.stdout[-800:] + r.stderr[-800:])
    if reader_needs_dotnet() and not _has_dotnet10():
        z = _download("dotnet", dl, log)
        import zipfile
        shutil.rmtree(DOTNET_LOCAL, ignore_errors=True)
        zipfile.ZipFile(z).extractall(DOTNET_LOCAL)
        os.environ["DOTNET_ROOT"] = DOTNET_LOCAL
        os.environ["PATH"] = DOTNET_LOCAL + os.pathsep + os.environ.get("PATH", "")
        log(f".NET 10 runtime -> {DOTNET_LOCAL} (private to this tool; nothing installed system-wide)")
    have_rebirth = os.path.isdir(MODS)
    have_remake = os.path.isdir(remake_paks())
    if have_rebirth or have_remake:
        ensure_texconv(log)
    shutil.rmtree(dl, ignore_errors=True)
    if have_rebirth:
        import crashguard
        cg = crashguard.status(GAME)
        if cg in ("missing", "stale", "off"):
            try: crashguard.install(GAME, BACKUPS, log)
            except (OSError, RuntimeError) as e: log(f"Warning: the crash fix could not be installed ({e})")
        elif cg == "no-ue4ss":
            log("Note: the crash fix needs UE4SS, which is not installed; skipped")
        if os.path.isdir(os.path.join(PATCHER, "meshedit")):
            try:
                update_templates(log)
            except Exception as e:
                log(f"Warning: the DressCode templates could not be checked ({type(e).__name__}: {e})")
            try:
                import physics as phys
                if phys.container_status(GAME) in ("missing", "old") and any(_uses_physics(r) for r in installed().values()):
                    phys.ensure_container(GAME, BACKUPS, log)
            except Exception as e:
                log(f"Warning: the shared body-physics container could not be checked ({type(e).__name__}: {e})")
            try:
                update_physics_models(log)
            except Exception as e:
                log(f"Warning: the physics models could not be updated ({type(e).__name__}: {e})")
        import bodypresets
        if bodypresets.available(GAME):
            try: bodypresets.install(GAME, log)
            except OSError as e: log(f"Warning: the body presets could not be installed ({e})")
    if have_remake and remake_cache and not remake_cache_info():
        try:
            cache_remake(log=log)
        except WardrobeError as e:
            log(f"Warning: the Remake character files could not be copied ({e}); Remake conversion needs them")
    log("")
    bad = 0
    for c in components():
        if c["ok"] or c["optional"]: continue
        if c["feature"] == "to_remake" and not have_remake: continue
        log(f"[--] {c['name']}: {c['fix']}" + (f"  {c['url']}" if c["url"] else ""))
        bad += 1
    log("Setup finished: everything is ready." if not bad else
        "Setup finished. Each item marked -- is only needed for the feature it is listed under on the Setup page.")
    return not bad


def _has_dotnet10():
    for exe in (os.path.join(DOTNET_LOCAL, "dotnet.exe"), "dotnet"):
        try:
            r = subprocess.run([exe, "--list-runtimes"], capture_output=True, text=True)
            if "Microsoft.NETCore.App 10." in r.stdout: return True
        except OSError:
            pass
    return False


# ------------------------------------------------------------------ cli
def main(argv=None):
    a = argparse.ArgumentParser(prog="WardrobeVII", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = a.add_subparsers(dest="cmd")
    c = sub.add_parser("convert", help="convert a Remake costume mod")
    c.add_argument("source", help=".pak, folder holding the .pak, or a .zip/.rar/.7z download")
    c.add_argument("--character", help="Cloud, Barret, Tifa, Aerith, Yuffie, Sephiroth (normally auto-detected)")
    c.add_argument("--look", default="0", help=f"template look to build on: number or part of its name (see: {CMD} templates)")
    c.add_argument("--name", help="mod folder name (default: from the file name)")
    c.add_argument("--display", help="name shown in DressCode (default: the mod name with spaces)")
    c.add_argument("--mesh", help="which mesh, if the mod has more than one (part of its name)")
    c.add_argument("--out", default=OUT, help=f"output folder (default {OUT})")
    c.add_argument("--cap", type=int, help="largest texture size, default 4096")
    c.add_argument("--install", action="store_true", help=f"copy into {MODS} (backs up any existing copy first)")
    pg = c.add_mutually_exclusive_group()
    pg.add_argument("--physics", dest="phys", action="store_const", const=True,
                    help="add body physics and the matching BodySliders group (default for Tifa and Aerith; use for Cloud costumes with a female body)")
    pg.add_argument("--no-physics", dest="phys", action="store_const", const=False, help="don't add body physics")
    c.add_argument("--regions", help="body physics regions: all (default) or any of chest,hips,thighs,belly")
    tr = sub.add_parser("to-remake", help="port a Rebirth costume mod back to FF7 Remake (replaces the standard outfit)")
    tr.add_argument("source", help="Rebirth mod folder (End\\Mods\\X), .utoc, or a .zip/.rar/.7z download")
    tr.add_argument("--character", help="Cloud, Barret, Tifa, Aerith, Yuffie (normally auto-detected)")
    tr.add_argument("--mesh", help="which mesh, if the mod has more than one (part of its name)")
    tr.add_argument("--name", help="output name (default: from the folder name)")
    tr.add_argument("--out", default=OUT, help=f"output folder (default {OUT})")
    tr.add_argument("--install", action="store_true", help="copy into Remake's Paks\\~mods (backs up any existing copy first)")
    tr.add_argument("--mode", choices=("standard", "outfit_manager"), default="standard",
                    help="outfit_manager: add bust physics in the layout Outfit Manager (Nexus FF7 Remake mod 2289) uses")
    sc = sub.add_parser("scan", help="flag which costumes need the Remake cache")
    sc.add_argument("paths", nargs="+", help=".pak / archive files or folders of them")
    ad = sub.add_parser("add", help="install a downloaded costume (DressCode, ~mods replacer, or Remake mod)")
    ad.add_argument("source", help=".zip/.rar/.7z download, a folder, or a .utoc/.pak")
    ad.add_argument("--physics", action="store_true", help="also add body physics when the costume can take it")
    ad.add_argument("--preset", help="also set this BodySliders preset or body type")
    ad.add_argument("--regions", help="body physics regions: all (default) or any of chest,hips,thighs,belly")
    ad.add_argument("--pick", help="which version, when the download holds several (part of its folder name)")
    ad.add_argument("--name", help="folder name for a ~mods replacer (default: from the file name)")
    ad.add_argument("--game", choices=("rebirth", "remake"), default="rebirth",
                    help="install into Rebirth (default) or Remake; Rebirth costumes are ported for Remake")
    for nm, hp in (("off", "turn costumes off without deleting them"), ("on", "turn costumes back on")):
        o = sub.add_parser(nm, help=hp); o.add_argument("names", nargs="+")
        o.add_argument("--game", choices=("rebirth", "remake"), default="rebirth")
    cfp = sub.add_parser("conflicts", help="costumes that replace the same outfit mesh")
    cfp.add_argument("--game", choices=("rebirth", "remake"), default="rebirth")
    sub.add_parser("versions", help="DressCode, Reunion Mod Loader, Mesh Patcher and BodySliders versions on this PC")
    th = sub.add_parser("thumbs", help="make the preview pictures for the costume list")
    th.add_argument("names", nargs="*")
    cf = sub.add_parser("convert-folder", help="convert every Remake costume in a folder of downloads")
    cf.add_argument("folder")
    cf.add_argument("--no-install", action="store_true", help="only build into the output folder")
    cf.add_argument("--again", action="store_true", help="also convert ones that were converted before")
    pg2 = cf.add_mutually_exclusive_group()
    pg2.add_argument("--physics", dest="phys", action="store_const", const=True)
    pg2.add_argument("--no-physics", dest="phys", action="store_const", const=False)
    sub.add_parser("installed", help="list costumes this tool installed")
    u = sub.add_parser("uninstall", help="remove a costume this tool installed")
    u.add_argument("name")
    u.add_argument("--restore", action="store_true", help="put back what was installed under that name before")
    cl = sub.add_parser("costumes", help="installed costumes: game format (1.004 / 1.005) and physics status")
    cl.add_argument("--all", action="store_true", help="every costume, not only ones that need an update or can take physics")
    cl.add_argument("--game", choices=("rebirth", "remake"), default="rebirth")
    up = sub.add_parser("update", help="update costumes made before Rebirth 1.005, in place (originals are backed up first)")
    up.add_argument("names", nargs="*")
    up.add_argument("--all", action="store_true", help="every installed mod that needs it")
    rc = sub.add_parser("cache-rebirth", help="cache Rebirth outfit textures for porting to Remake")
    rc.add_argument("what", nargs="*", help="character names (standard outfit) or Character/Player/<folder>; default: all five")
    rc.add_argument("--list", action="store_true", help="show what is cached")
    rc.add_argument("--clear", action="store_true", help="delete the cache (it is refilled when needed)")
    rn = sub.add_parser("rebirth-needs", help="which game outfit folders a Rebirth mod borrows textures from")
    rn.add_argument("source")
    rl = sub.add_parser("retrofit-list", help="list installed costumes and whether body physics can be added")
    rl.add_argument("--all", action="store_true", help="also list costumes that already have physics or can't take it")
    rt = sub.add_parser("retrofit", help="add body physics to installed costumes, in place (originals are backed up first)")
    rt.add_argument("names", nargs="*", help="mod folder names or parts of the names shown by retrofit-list")
    rt.add_argument("--all-ready", action="store_true", help="every Tifa and Aerith costume that can take physics (name other characters' costumes)")
    rt.add_argument("--regions", help="body physics regions: all (default) or any of chest,hips,thighs,belly")
    rt.add_argument("--overwrite", choices=tuple(OVERWRITE_MODES), default="missing",
                    help="existing chain policy: missing (default), wardrobe, all, or body")
    rt.add_argument("--redo", action="store_true", help="rebuild costumes that already had physics added (from the original backup)")
    rt.add_argument("--preset", help=f"also set this BodySliders preset or body type (see: {CMD} presets)")
    sub.add_parser("physics-update", help="update the body physics of costumes this tool converted (backed up first)")
    sub.add_parser("physics-models", help="list bundled, imported and installed physics models")
    pi = sub.add_parser("physics-import", help="import isolated physics-only models from .utoc, folder, or .zip")
    pi.add_argument("source", help="model .utoc, folder containing .utoc files, or .zip mod archive")
    pm = sub.add_parser("physics-model", help="select an available physics model/profile for costumes")
    pm.add_argument("model", help="model/profile name or ID, 'inherit' to use the character default, or 'default' to restore original")
    pm.add_argument("names", nargs="*", help="costume names; use --character or --all to select a group")
    pm.add_argument("--character", action="append", help="apply to all current costumes for this character (repeatable)")
    pm.add_argument("--all", action="store_true", help="apply to all current costumes with physics targets")
    sub.add_parser("physics-reapply", help="build every assigned physics model again with this version (after an update)")
    pd = sub.add_parser("physics-default", help="set a character's default physics model; explicit costume overrides are preserved")
    pd.add_argument("character", help="character name, e.g. Tifa or Cloud")
    pd.add_argument("model", help="available disabled physics model/profile name or ID")
    sub.add_parser("physics-apply-defaults", help="apply saved character defaults to current costumes, preserving explicit overrides")
    sub.add_parser("physics-defaults", help="show saved character physics defaults")
    lb = sub.add_parser("lustful", help="list Lustful bodies, or add/remove costumes (rebuilt with the Lustful rig and model)")
    lb.add_argument("action", nargs="?", choices=("list", "add", "remove"), default="list")
    lb.add_argument("names", nargs="*")
    ld = sub.add_parser("lustful-default", help="set the physics model every Lustful body follows")
    ld.add_argument("model", help="available disabled physics model name or ID")
    sub.add_parser("presets", help="list the BodySliders presets and body types")
    ap = sub.add_parser("preset", help="set a BodySliders preset for installed costumes")
    ap.add_argument("preset", help="preset name, or a body type listed by 'presets' (each character uses their own version of it)")
    ap.add_argument("names", nargs="+")
    npp = sub.add_parser("npc-physics", help="tuned breast physics for Kyrie and Madam M bodies (used by Aerith FOMOD and Enhanced NPCs outfits)")
    npp.add_argument("action", nargs="?", default="status", choices=["status", "natural", "full", "heavy", "off"])
    npp.add_argument("--affected", action="store_true", help="also list installed costumes that use these bodies (slow)")
    st = sub.add_parser("setup", help="set up everything this PC's features need")
    st.add_argument("--no-remake-cache", action="store_true", help="don't copy the Remake character files")
    i = sub.add_parser("inspect", help="show what is inside a mod")
    i.add_argument("source")
    k = sub.add_parser("cache-remake", help="cache vanilla Remake character files from your own Remake install")
    k.add_argument("--key", help="your Remake AES key (hex); saved only in settings.json on this PC")
    k.add_argument("--remake", help=f"Remake game folder (default {REMAKE})")
    k.add_argument("--character", action="append", help="only this character (repeatable); default all five")
    k.add_argument("--textures-only", action="store_true", help="only texture and material folders (smaller)")
    sub.add_parser("templates", help="list installed templates and their looks")
    sub.add_parser("check", help="check requirements")
    sb = sub.add_parser("stability", help="find costumes likely to crash or fail to load (every costume when none are named)")
    sb.add_argument("names", nargs="*")
    sub.add_parser("help", help="show the help page")
    sub.add_parser("gui", help="open the window")
    x = a.parse_args(argv)
    try:
        if x.cmd == "convert":
            run(x.source, x.character, x.look, x.name, x.display, x.install, x.mesh, x.out, x.cap, physics=x.phys,
                regions=parse_regions(x.regions))
        elif x.cmd == "to-remake":
            import rb2rm; rb2rm.port(x.source, x.character, x.mesh, x.name, x.out, x.install, mode=x.mode)
        elif x.cmd == "scan":
            scan(x.paths)
        elif x.cmd == "add":
            import manage
            try:
                if x.game == "remake":
                    import remakemods; remakemods.add_mod(x.source, x.pick, x.name)
                else: manage.add_mod(x.source, x.physics, x.preset, x.pick, x.name, regions=parse_regions(x.regions))
            except manage.Options as e:
                print("This download holds several versions; run again with --pick and one of:")
                for o in e.options: print("   ", o)
                sys.exit(2)
        elif x.cmd in ("off", "on") and x.game == "remake":
            import remakemods
            cands = remakemods.candidates()
            pool = [c for c in cands if c["enabled"] == (x.cmd == "off")]
            for n in x.names: remakemods.set_enabled(_find(n, pool), x.cmd == "on")
            print("Restart the game for the change to show.")
        elif x.cmd in ("off", "on"):
            import manage
            cands = retrofit_candidates()
            pool = [c for c in cands if (c.get("enabled", True) is False) == (x.cmd == "on")]
            if x.game == "rebirth":
                import physics as phys
                pool.extend(dict(model, kind="replacer", label=model["label"])
                            for model in phys.model_candidates(GAME)
                            if model.get("source_kind") == "installed"
                            and model["enabled"] == (x.cmd == "off"))
            mine = {k.lower(): v for k, v in installed().items() if not v.get("inplace") and v.get("game", "Rebirth") == "Rebirth"}
            for n in x.names:
                manage.set_enabled(dict(mine[n.lower()], label=n) if n.lower() in mine else _find(n, pool), x.cmd == "on")
            print("Restart the game for the change to show.")
        elif x.cmd == "conflicts":
            import manage
            if x.game == "remake":
                import remakemods; g = manage.conflict_groups(remakemods.candidates(print))
            else: g = manage.conflict_groups(retrofit_candidates(print))
            for labels, outfits in g:
                print(" + ".join(labels))
                print(f"    both replace: {', '.join(outfits)}")
            print(f"Only one of each set shows in game; turn the others off ({CMD} off <name>)." if g else
                  "No two turned-on mods replace the same outfit.")
        elif x.cmd == "versions":
            import manage
            for r in manage.versions(log=print):
                have = r["vortex"] or r["installed"] or "-"
                print(f"{r['name']:<30} {have:<12} {r['status']:<34} {r['url'] or ''}")
        elif x.cmd == "thumbs":
            import manage
            cands = [c for c in retrofit_candidates(print) if c["kind"] == "dresscode"]
            if x.names: cands = [_find(n, cands) for n in x.names]
            got = 0
            for k, c in enumerate(cands, 1):
                t = manage.thumbnail(c); got += bool(t)
                if x.names or k % 25 == 0: print(f"[{k}/{len(cands)}] {c['label']}: {t[0] if t else 'no picture'}")
            print(f"{got} of {len(cands)} costumes have a picture ({manage.THUMBS})")
        elif x.cmd == "convert-folder":
            import manage
            ok, skip, bad = manage.convert_folder(x.folder, not x.no_install, not x.again, x.phys)
            if bad: sys.exit(1)
        elif x.cmd == "installed":
            have = installed()
            for n, r in sorted(have.items()):
                mk = _marker(r["path"])
                print(f"{n:<48} {mk.get('character') or r.get('character') or '?':<9} "
                      f"{'body physics' if mk.get('body_physics') else '':<15} {r['path']}")
            if not have: print("none")
        elif x.cmd == "uninstall":
            uninstall(x.name, x.restore)
        elif x.cmd == "costumes" and x.game == "remake":
            import remakemods
            for c in remakemods.candidates(print):
                st = "Clash" if c["conflicts"] else ("on" if c["enabled"] else "off")
                tp = "Port" if c["kind"] == "port" else "Remake mod"
                print(f"{st:<6} {tp:<11} {c['character'] or '?':<9} {c['label']:<50} {c['detail']}")
        elif x.cmd == "costumes":
            for c in retrofit_candidates(print):
                if x.all or c.get("format") == OLD_FORMAT or c["status"] in ("ready", "retrofitted"):
                    fm = (c.get("format") or "-") + ("*" if c.get("updated") else "")
                    print(f"{fm:<7} {c['status']:<13} {c['character'] or '?':<9} {c['label']:<60} {c['detail']}")
            print("(* = updated to 1.005 by this tool)")
        elif x.cmd == "stability":
            crash, warn = stability_report(x.names)
            print(f"{crash} unstable, {warn} with warnings")
            sys.exit(1 if crash else 0)
        elif x.cmd == "update":
            if not x.names and not x.all: raise WardrobeError("name a costume, or use --all")
            ok, bad = update_many(x.names, x.all)
            if bad: sys.exit(1)
        elif x.cmd == "cache-rebirth":
            import rb2rm
            if x.clear: rb2rm.clear_rebirth_cache()
            elif x.list or False:
                for f, (n, b) in rb2rm.rebirth_cache_info().items(): print(f"{f:<56} {n:>5} files {b / 1e6:8.0f} MB")
            else: rb2rm.cache_rebirth(x.what or list(CHARACTERS.values()))
        elif x.cmd == "rebirth-needs":
            import rb2rm
            src = x.source if os.path.exists(x.source) or not os.path.isdir(os.path.join(MODS, x.source)) else os.path.join(MODS, x.source)
            r = rb2rm.rebirth_cache_needs(src)
            print(f"Format: {r['format'] or 'no mesh'}")
            for f, ok in r["folders"].items(): print(f"  {'cached ' if ok else 'missing'}  {f}")
            if not r["folders"]: print("  ships every texture it uses")
        elif x.cmd == "retrofit-list":
            for c in retrofit_candidates(print):
                if x.all or c["status"] in ("ready", "retrofitted"):
                    print(f"{c['status']:<13} {c['character'] or '?':<9} {c['label']:<60} {c['detail']}")
        elif x.cmd == "retrofit":
            if not x.names and not x.all_ready: raise WardrobeError("name a costume, or use --all-ready")
            ok, bad = retrofit_many(x.names, x.all_ready, x.redo, x.preset,
                                    regions=parse_regions(x.regions), overwrite=x.overwrite)
            if bad: sys.exit(1)
        elif x.cmd == "physics-update":
            refresh_physics()
        elif x.cmd == "physics-models":
            import physics
            models = physics.model_candidates(GAME, log=print)
            if not models:
                print("No bundled, imported, or installed IoStore physics models contain player physics targets.")
                print("Legacy .pak-only mods can still be managed with add/on/off, but their targets cannot be listed here.")
            for model in models:
                source_kind = model.get("source_kind")
                state = ("on globally" if model["enabled"] else "off globally") if source_kind == "installed" else source_kind
                outfits = ", ".join(t.split("/Model/", 1)[0].rsplit("/", 1)[-1] for t in model["targets"])
                print(f"{state:<3} {model['label']:<44} {model['id']}  {', '.join(model['characters'])}: {outfits}")
        elif x.cmd == "physics-import":
            import physics
            import zipfile
            try:
                imported = physics.import_physics_models(x.source, log=print)
            except (OSError, RuntimeError, ValueError, KeyError, zipfile.BadZipFile) as exc:
                raise WardrobeError(str(exc)) from exc
            for model in imported:
                print(f"{model['name']}: {model['id']} ({len(model['targets'])} physics target(s))")
        elif x.cmd == "physics-model":
            _, failed = apply_physics_model_many(x.model, x.names, x.character, x.all)
            if failed: sys.exit(1)
        elif x.cmd == "physics-reapply":
            _, failed = reapply_physics_models()
            if failed: sys.exit(1)
        elif x.cmd == "physics-default":
            _, failed, _ = set_character_physics_default(x.character, x.model)
            if failed: sys.exit(1)
        elif x.cmd == "physics-apply-defaults":
            _, failed = apply_character_physics_defaults()
            if failed: sys.exit(1)
        elif x.cmd == "physics-defaults":
            defaults = character_physics_defaults()
            if not defaults:
                print("No character physics defaults are saved.")
            for pc_id, assignment in sorted(defaults.items()):
                print(f"{pc_id}: {assignment.get('label', assignment.get('model_id', 'unknown'))}")
        elif x.cmd == "lustful":
            if x.action == "list":
                bodies = lustful_bodies()
                print(f"Lustful bodies default: {physics_label(lustful_default_model())}")
                if not bodies: print("No Lustful bodies yet.")
                for name, e in sorted(bodies.items()):
                    print(f"  {name} ({(e or {}).get('character') or '?'})")
            else:
                if not x.names: raise WardrobeError("name at least one costume")
                cands = retrofit_candidates(); failed = 0
                for n in x.names:
                    try: set_lustful_body(_find(n, cands), x.action == "add", cands=cands)
                    except WardrobeError as e: print(f"{n}: {e}"); failed += 1
                if failed: sys.exit(1)
        elif x.cmd == "lustful-default":
            _, failed, _ = set_lustful_default(x.model)
            if failed: sys.exit(1)
        elif x.cmd == "presets":
            for p in presets(): print(p)
        elif x.cmd == "preset":
            cands = retrofit_candidates()
            for n in x.names: apply_preset(n, x.preset, cands=cands)
        elif x.cmd == "npc-physics":
            import npcphysics
            if x.action == "off": npcphysics.remove(GAME, BACKUPS)
            elif x.action != "status": npcphysics.install(GAME, x.action, BACKUPS)
            st = npcphysics.status(GAME)
            lv = {l["id"]: l["label"] for l in npcphysics.LEVELS}.get(st["level"], "")
            print(f"NPC body physics: {st['state']}{' (' + lv + ')' if lv else ''}  {st['folder']}")
            for k, v in npcphysics.describe().items(): print(f"  {k.replace('_', ' ').capitalize()}: {v}")
            for o in npcphysics.overridden(GAME):
                print(f"  {'Overrides' if st['state'] != 'off' else 'Would override'} {o['name']} ({o['mod']}): {', '.join(o['bodies'])}")
            if x.affected:
                for r in npcphysics.affected(GAME, print): print(f"  Uses {', '.join(r['bodies'])}: {r['name']} ({r['mod']})")
        elif x.cmd == "setup":
            sys.exit(0 if setup(remake_cache=not x.no_remake_cache) else 1)
        elif x.cmd == "inspect":
            info = inspect(x.source)
            print(f"Paks: {', '.join(info['paks'])}\nUnpacked to: {info['raw']}")
            for k, m in enumerate(info["meshes"]):
                print(f"  {'*' if k == 0 else ' '} {m['name']:<28} {m['character'] or '?':<8} {m['size'] / 1e6:6.1f} MB  {m['object']}")
            print(f"Suggested name: {default_name(x.source, info['meshes'][0]['character'])}")
            r = cache_needs(x.source, info=info)
            pl = lambda ps: ", ".join(f"{a} {b:.0f}%" for a, b in ps)
            if r["needs"]:
                print("Remake cache: NEEDED for " + pl(r["major"]) + (" (cached on this PC)" if r["cached"] else " (not cached yet: run cache-remake)"))
            elif r["minor"]:
                print("Remake cache: optional (only face parts are vanilla: " + pl(r["parts"]) + ")")
            else:
                print("Remake cache: not needed (the mod ships textures for every part)")
        elif x.cmd == "cache-remake":
            cache_remake(x.key, x.character, x.remake, x.textures_only)
        elif x.cmd == "templates":
            for ch, d in templates().items():
                print(f"{ch}  ({os.path.join(MODS, d)})")
                for k, n in enumerate(template_looks(ch)): print(f"   {k:>2}  {n}")
        elif x.cmd == "check":
            bad = 0
            for c in components():
                print(f"[{'OK' if c['ok'] else '--'}] {c['name']}{' (optional)' if c['optional'] else ''}: {c['detail']}"
                      + ("" if c["ok"] else f"\n       {c['fix']}" + (f"  {c['url']}" if c["url"] else "")))
                bad += (not c["ok"]) and not c["optional"] and c["feature"] in ("core", "manage")
            sys.exit(1 if bad else 0)
        elif x.cmd == "help":
            print(open(HELP, encoding="utf-8").read())
        else:
            import wardrobe_gui; wardrobe_gui.main()
    except WardrobeError as e:
        print(f"Error: {e}", file=sys.stderr); sys.exit(2)


if __name__ == "__main__":
    main()
