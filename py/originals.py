"""originals.py -- one backup per costume, of its files as they were before Wardrobe VII changed them.

Every change Wardrobe VII makes to a costume's own container (the 1.005 update, body physics, a
physics model) starts by calling ensure(): the first time, the costume's .utoc/.ucas/.pak are
copied to <backups>/Originals/<name>; after that the same copy is used and nothing new is backed
up. Restoring a costume puts that copy back, which undoes every change at once.

    ensure(utoc, folder, backups, legacy=(), log)  -> the backup folder (created once)
    restore(utoc, folder, backups, log)            -> puts the original files back
    path_for(utoc, backups)                        -> where a costume's original is kept

legacy: backup folders made by earlier versions (one per change), oldest first. The oldest one
that holds the container files becomes the costume's original, as it predates every change.
"""
import hashlib, json, os, re, shutil, time

DIRNAME = "Originals"
MARK = "original.json"
EXTS = (".utoc", ".ucas", ".pak")


def _norm(p):
    return os.path.normcase(os.path.abspath(p))


def path_for(utoc, backups):
    stem = os.path.basename(utoc)[:-5]
    tag = hashlib.sha1(_norm(utoc).encode("utf-8")).hexdigest()[:8]
    return os.path.join(backups, DIRNAME, re.sub(r"[^A-Za-z0-9_.-]+", "_", stem)[:80] + "_" + tag)


def container_files(utoc):
    base = utoc[:-5]
    return [base + e for e in EXTS if os.path.isfile(base + e)]


def _complete(bk, utoc, folder):
    rel = os.path.relpath(utoc, folder)
    return all(os.path.isfile(os.path.join(bk, rel[:-5] + e)) for e in (".utoc", ".ucas"))


def _copy_in(files, folder, dst, log, source):
    stage = dst + ".partial"
    shutil.rmtree(stage, ignore_errors=True)
    for f in files:
        out = os.path.join(stage, os.path.relpath(f, folder))
        os.makedirs(os.path.dirname(out), exist_ok=True)
        shutil.copy2(f, out)
    with open(os.path.join(stage, MARK), "w", encoding="utf-8") as fh:
        json.dump(dict(files=[os.path.relpath(f, folder) for f in files], source=source,
                       time=time.strftime("%Y-%m-%d %H:%M")), fh, indent=1)
    if os.path.isdir(dst): shutil.rmtree(dst)
    os.replace(stage, dst)
    log(f"Original files kept in {dst}")


def exists(utoc, folder, backups):
    bk = path_for(utoc, backups)
    return os.path.isfile(os.path.join(bk, MARK)) and _complete(bk, utoc, folder)


def ensure(utoc, folder, backups, legacy=(), log=print):
    """The costume's original-files backup, made the first time a change is about to be made."""
    bk = path_for(utoc, backups)
    if exists(utoc, folder, backups): return bk
    rel = os.path.relpath(utoc, folder)
    for old in legacy:
        if old and os.path.isdir(old) and _complete(old, utoc, folder):
            files = [os.path.join(old, rel[:-5] + e) for e in EXTS if os.path.isfile(os.path.join(old, rel[:-5] + e))]
            _copy_in(files, old, bk, log, source=old)
            return bk
    files = container_files(utoc)
    if len(files) < 2: raise RuntimeError(f"{utoc}: the .utoc or .ucas is missing; nothing was changed")
    _copy_in(files, folder, bk, log, source="current files")
    return bk


def files_in(bk):
    try:
        with open(os.path.join(bk, MARK), encoding="utf-8") as fh: return json.load(fh)["files"]
    except (OSError, ValueError, KeyError):
        return [os.path.relpath(os.path.join(r, f), bk) for r, _, fs in os.walk(bk) for f in fs
                if f.lower().endswith(EXTS)]


def restore(utoc, folder, backups, replace_all, log=print):
    """Put the costume's original files back. replace_all([(src, dst)]) does the atomic swap."""
    bk = path_for(utoc, backups)
    if not exists(utoc, folder, backups):
        raise RuntimeError(f"no original files are kept for {os.path.basename(utoc)[:-5]}; nothing was changed")
    pairs = [(os.path.join(bk, rel), os.path.join(folder, rel)) for rel in files_in(bk)]
    replace_all(pairs)
    log(f"Put back the original files of {os.path.basename(folder.rstrip(chr(92) + '/')) or folder}")
    return len(pairs)


def matches(utoc, folder, backups):
    """True when the costume's files are the same as its kept original (same sizes and .utoc bytes)."""
    bk = path_for(utoc, backups)
    if not exists(utoc, folder, backups): return False
    for rel in files_in(bk):
        a, b = os.path.join(bk, rel), os.path.join(folder, rel)
        if not os.path.isfile(b) or os.path.getsize(a) != os.path.getsize(b): return False
        if rel.lower().endswith(".utoc"):
            with open(a, "rb") as x, open(b, "rb") as y:
                if x.read() != y.read(): return False
    return True


def forget_if_stale(utoc, folder, backups, log=print):
    """For a costume Wardrobe VII has no change recorded on: when its files differ from the kept
    original (the mod was updated or reinstalled), the kept copy is out of date, so drop it; the
    next change backs up the current files instead."""
    bk = path_for(utoc, backups)
    if os.path.isdir(bk) and not matches(utoc, folder, backups):
        shutil.rmtree(bk, ignore_errors=True)
        log(f"Dropped the old original-files backup of {os.path.basename(utoc)[:-5]} (the costume has changed since)")
        return True
    return False
