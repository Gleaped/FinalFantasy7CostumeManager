"""Wardrobe VII's BodySliders presets: three body presets for women and three for men.

The presets ship in the presets folder next to the app. Applying one to a costume writes BodySliders'
own per-outfit file (see retrofit.apply_preset); installing them copies the six files into BodySliders'
preset folder so they also show in its in-game menu. Replacing the presets moves every other preset
file into the backups folder first, so nothing is deleted.
"""
import glob, json, os, shutil, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(HERE)
BUNDLED = os.path.join(ROOT, "presets")
FEMALE = {"tifa", "aerith", "yuffie", "jessie", "elena", "cissnei", "scarlet", "shera", "chadley", "nayo"}
MALE = {"cloud", "barret", "redxiii", "caitsith", "vincent", "cid", "zack", "sephiroth"}
GENDERS = ("Female", "Male")


def _key(name):
    return "".join(ch for ch in (name or "").casefold() if ch.isalnum())


def gender(character):
    """'Female', 'Male', or None when the character is unknown."""
    k = _key(character)
    if k in FEMALE: return "Female"
    if k in MALE: return "Male"
    return None


def bundled():
    """{preset name: file} for the presets Wardrobe VII ships, e.g. 'Female - Natural'."""
    return {os.path.basename(f)[:-5]: f for f in sorted(glob.glob(os.path.join(BUNDLED, "*.json")))}


def choices(character=None):
    """Preset names for a character (its gender's three), or all six when the character is unknown."""
    names = list(bundled())
    g = gender(character)
    return [n for n in names if n.startswith(g + " - ")] if g else names


def path(name):
    return bundled().get(name)


def load(name):
    p = path(name)
    if not p: raise KeyError(name)
    with open(p, encoding="utf-8-sig") as f:
        return json.load(f)


def presets_dir(game):
    return os.path.join(game, "End", "Binaries", "Win64", "BodySliders Presets")


def available(game):
    return os.path.isdir(presets_dir(game))


def installed_others(game):
    """Preset files in BodySliders' folder that are not Wardrobe VII's six."""
    ours = {n.casefold() for n in bundled()}
    return [f for f in sorted(glob.glob(os.path.join(presets_dir(game), "*.json")))
            if not os.path.basename(f).startswith("_") and os.path.basename(f)[:-5].casefold() not in ours]


def install(game, log=print, replace_others=False, backups=None):
    """Copy the six presets into BodySliders' preset folder. replace_others: first move every other
    preset file into backups (BodySliders then lists only these six). Returns (written, moved)."""
    d = presets_dir(game)
    if not os.path.isdir(d): raise OSError(f"BodySliders is not installed ({d} is missing)")
    moved = []
    if replace_others:
        others = installed_others(game)
        if others:
            if not backups: raise OSError("no backups folder given")
            bk = os.path.join(backups, f"bodysliders_presets_{time.strftime('%Y%m%d_%H%M%S')}")
            os.makedirs(bk, exist_ok=True)
            for f in others:
                shutil.move(f, os.path.join(bk, os.path.basename(f))); moved.append(f)
            log(f"Moved {len(moved)} other preset{'s' if len(moved) != 1 else ''} to {bk}")
    written = []
    for name, src in bundled().items():
        dst = os.path.join(d, name + ".json")
        try:
            same = open(dst, "rb").read() == open(src, "rb").read()
        except OSError:
            same = False
        if not same:
            shutil.copyfile(src, dst); written.append(dst)
    if written: log(f"Installed {len(written)} Wardrobe VII body preset{'s' if len(written) != 1 else ''} into {d}")
    return written, moved
